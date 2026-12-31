"""Replay the registered 12 Garnet extensions without updating the archived runs."""
import configparser
import json
from statistics import mean
from audit_pacing import csvread, verify_from_copy, frame
from check_flit_model import compare
from extend_pacing import (STAGES, REG, DEST, HERE, BOTH, FWD, REV, build, collect,
                           render, check, read, runner, write_csv, input_case, link_counts)
from pacing_check import OUT

DESIGN_SHA = 'fe24d4d9e08bd8429980eb40a807bf6dd7c19e686ac57817152fe3f4d7a4cb3d'


def check_run(out, spec, p, binary):
    fp = read(out/'input_fingerprint.json')
    v = fp['versions']
    check(fp['spec']==spec and fp['placement']==p and read(out/'scenario.json')==spec, 'Wrong inputs')
    check(v['binary_sha256']==binary and v['real_workload_runner_sha256']==runner.digest(HERE/'run.py')
          and all(runner.digest(HERE.parent/key)==val for key,val in v['scripts'].items()), 'Versions differ')
    metrics = read(out/'run_metrics.json')
    log = (out/'simulation.log').read_text(encoding='utf-8')
    check(metrics['gem5_return_code']==0 and 'gem5 version 25.1.0.1' in log and
          'Ruby main protocol = Garnet_standalone' in log and
          f"Simulation stop tick: {spec['sim_cycles']*1000} Network Tester completed simCycles" in log, 'Exit')
    cfg = configparser.ConfigParser(interpolation=None,strict=False)
    cfg.read(out/'config.ini',encoding='utf-8')
    nw = cfg['system.ruby.network']
    check(int(nw['vcs_per_vnet'])==4 and int(nw['buffers_per_data_vc'])==4 and
          all(cfg[x]['latency']=='1' for x in nw['routers'].split()), 'Router or VC mismatch')
    r = verify_from_copy(out)
    scale = 16 // spec['workload']['packet_count_scale']
    check(r['placement']==p and r['scenario']==spec['name'] and r['background_packets']==0 and
          [r[k] for k in ('foreground_packets','flits_received','flit_hops','cross_chiplet_flit_hops')]
          == [i*scale for i in (588,2940,7840,3920)], 'Unexpected traffic')
    observed = {(int(x['source']),int(x['destination'])):int(x['observed_flits']) for x in csvread(out/'link_flits.csv')}
    check(observed == link_counts(p,spec) ==
          {e:n*scale for e,n in link_counts(p,input_case(FWD,1)).items()}, 'Per-link traffic changed')
    replay = compare(out,spec,p,'F')
    check(r['foreground_batch_cycles']==replay['gem5_cycles'], 'Batch summary drift')
    return dict(**replay, **metrics, trace_bytes=(out/'trace.log').stat().st_size,
                trace_sha256=runner.digest(out/'trace.log'), source_dir=out.relative_to(HERE).as_posix())


def main():
    design = read(REG/'design.json')
    check(runner.digest(REG/'design.json')==DESIGN_SHA and design==build(), 'Registration mismatch')
    rows, points, endpoints = [], {}, []
    for st in STAGES:
        plan, folder = design['stages'][st], DEST/st
        saved = csvread(folder/'measured.csv')
        from_trace = collect(folder, st, plan)
        check(saved==[{k:'' if v is None else str(v) for k,v in r.items()} for r in from_trace], 'CSV drift')
        check(render(st,from_trace)==(folder/'findings.md').read_text(encoding='utf-8'), 'Report drift')
        check([r['spec'] for r in read(folder/'verified_runs/plan.json')['cases']]==plan['cases'], 'Cases')
        for r in from_trace:
            name,p,t,ph = r['scenario'],r['placement'],r['period'],r['phase']
            spec = next(s for s in plan['cases'] if s['name']==name)
            out = folder/'verified_runs/runs'/name/p
            result = check_run(out,spec,p,design['binary'])
            check(result['model_cycles']==r['predicted_batch'] and result['gem5_cycles']==r['gem5_batch'],name)
            rows.append(dict(stage=st,**result))
            endpoints.extend(dict(group=st,**x) for x in frame(out,spec,p,ph,t)[1])
            if st=='matrix':
                points[ph,t,p] = result['gem5_cycles']
            print('PASS',st,name,p,result['gem5_cycles'],flush=True)
    # Verify the eight reused controls with their own original inputs.
    for ph in (FWD,REV):
        for t in (1,2,5):
            for p in BOTH:
                if (ph,t,p) in points:
                    continue
                spec = input_case(ph,t)
                base = HERE/'results_s16_v1' if t==1 else OUT/'verified_runs'
                out = base/'runs'/spec['name']/p
                result = check_run(out,spec,p,design['binary'])
                points[ph,t,p] = result['gem5_cycles']
                endpoints.extend(dict(group='reused',**x) for x in frame(out,spec,p,ph,t)[1])
                print('PASS reused',ph,t,p,result['gem5_cycles'],flush=True)
    check(len(points)==12 and len(rows)==12 and len(endpoints)==80, 'Incomplete')
    # Fixed comparison is restricted to the same two candidates and the same P.
    contrasts = []
    for t in (1,2,5):
        a,b = [[points[ph,t,p] for p in BOTH] for ph in (FWD,REV)]
        fixed = min(mean(x) for x in zip(a,b))
        adapted = mean((min(a),min(b)))
        contrasts.append(dict(period=t,forward_0132=a[0],forward_1302=a[1],reverse_0132=b[0],
                              reverse_1302=b[1],best_fixed_of_two=fixed,per_phase_best_of_two=adapted,
                              gain_percent=100*(fixed-adapted)/fixed))
    write_csv(DEST/'paired_contrast.csv',contrasts)
    write_csv(DEST/'endpoints.csv',endpoints)
    write_csv(DEST/'replay.csv',rows)
    summary = dict(status='PASS',registered_sha256=DESIGN_SHA,registered_runs=12,
                   reused_controls=8,simulations_started=0,exact_batch=sum(r['absolute_error']==0 for r in rows),
                   seconds=sum(r['gem5_elapsed_seconds'] for r in rows),
                   trace_mib=sum(r['trace_bytes'] for r in rows)/2**20,
                   peak_rss_mib=max(r['gem5_peak_rss_kib'] for r in rows)/1024,
                   **{k:sum(r[k] for r in rows) for k in ('source_head_slots','mismatched_source_head_slots',
                      'receive_slots','mismatched_receive_slots','flow_count','mismatched_flow_finishes')})
    (DEST/'audit.json').write_text(json.dumps(summary,indent=2)+'\n',encoding='utf-8')
    print(json.dumps(summary,indent=2))


if __name__=='__main__':
    main()
