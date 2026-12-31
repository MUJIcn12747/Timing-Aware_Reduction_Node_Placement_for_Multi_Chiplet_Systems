"""Re-run validation on archived data, without running gem5 or changing the originals."""
import configparser
import contextlib
import csv
import io
import json
import shutil
from collections import Counter
from pathlib import Path
from uuid import uuid4

from pacing_check import PLAN, OUT, HERE, read, check, prepare, runner, score
from check_flit_model import compare
from screen_pacing import input_case
from endpoint_diagnostics import receive_events, destination_rows, write_csv
from evaluate import link_counts
from traffic import scheduled_flows, route

PLAN_SHA = '1b97ceb2b7208566b398f373182e915b41957ec50bdf6eaeb2312612fc307be8'


def csvread(path):
    with path.open(newline='',encoding='utf-8') as f:
        return list(csv.DictReader(f))


def verify_from_copy(out):
    tmp = HERE/('tmp_audit_'+uuid4().hex)
    tmp.mkdir()
    try:
        for name in ['scenario.txt','scenario.json','placement.txt','trace.log']:
            shutil.copyfile(out/name,tmp/name)
        with contextlib.redirect_stdout(io.StringIO()):
            result = runner.verify(tmp)
        check(read(out/'scheduled_summary.json')==result,'Trace summary mismatch')
        for f in ['link_flits.csv','link_activity.csv']:
            check(csvread(tmp/f)==csvread(out/f),'Router activity mismatch '+str(out))
    finally:
        if tmp.resolve().parent == HERE and tmp.name.startswith('tmp_audit_'):
            shutil.rmtree(tmp)
    runner.validate_stats(out,result)
    return result


def frame(out,spec,p,phase,t):
    flows = scheduled_flows(p,spec)
    events = receive_events(out/'trace.log',{(f['src'],f['dst']) for f in flows})
    meta = dict(phase=phase,placement=p,period=t,source_dir=out.relative_to(HERE).as_posix())
    flows_out, endpoints = [], []
    for f in flows:
        s,d = f['src'],f['dst']
        rx = sorted(a for a,_,_ in events[s,d])
        check(len(rx)==5*f['count'],'Missing flits')
        flows_out.append(dict(**meta,block=f['block'],src=s,dst=d,request_first=f['start'],
                            request_last=f['start']+(f['count']-1)*t,received_flits=len(rx),
                            first=rx[0],last=rx[-1],route='>'.join(map(str,route(s,d)))))
    for r in destination_rows(events):
        check(r['max_received_flits_per_cycle']==1,'Unexpected destination service rate')
        dest = r['destination']
        block = next(f['block'] for f in flows if f['dst']==dest)
        idle = r['receive_span_cycles']-r['active_receive_cycles']
        check(r['last_receive_cycle']==r['first_receive_cycle']+r['received_flits']-1+idle,
              'Destination accounting mismatch')
        endpoints.append(dict(**meta,block=block,dst=dest,flits=r['received_flits'],
                              first=r['first_receive_cycle'],idle=idle,last=r['last_receive_cycle']))
    return flows_out,endpoints


def audit():
    plan=read(PLAN)
    check(plan==prepare() and runner.digest(PLAN)==runner.digest(OUT/'registered_plan.json')==PLAN_SHA,
          'Registration mismatch')
    summary=read(OUT/'comparison.json')
    raw=OUT/'verified_runs'
    check(read(raw/'complete.json')==dict(status='COMPLETE',result_rows=8,unique_gem5_runs=8),'Incomplete')
    check([x['spec'] for x in read(raw/'plan.json')['cases']]==plan['cases'],'Plan mismatch')
    previous, reported = csvread(OUT/'comparison.csv'),csvread(raw/'results.csv')
    check(len(previous)==len(reported)==len(summary['rows'])==8,'Incorrect row count')
    measured, flows, endpoints, details, seen = [],[],[],[],set()
    for rec,original,prev in zip(plan['predictions'], summary['rows'],previous):
        p,t,phase,name=rec['placement'],rec['period'],rec['phase'],rec['scenario']
        spec=input_case(phase,t)
        old=input_case(phase,1)
        out=raw/'runs'/name/p
        baseline=HERE/'results_s16_v1/runs'/old['name']/p
        check(spec['name']==name and spec==read(OUT/'profiles'/(name+'.json'))==read(out/'scenario.json'),'Wrong input')
        fp=read(out/'input_fingerprint.json')
        v=fp['versions']
        check(fp['spec']==spec and fp['placement']==p and v==read(baseline/'input_fingerprint.json')['versions']
              and v['binary_sha256']==plan['binary_sha256'],'Wrong versions')
        check(v['real_workload_runner_sha256']==runner.digest(HERE/'run.py') and
              all(runner.digest(HERE.parent/key)==value for key,value in v['scripts'].items()),'Script mismatch')
        metrics=read(out/'run_metrics.json')
        log=(out/'simulation.log').read_text(encoding='utf-8')
        check(metrics['gem5_return_code']==0 and 'gem5 version 25.1.0.1' in log and
              'Ruby main protocol = Garnet_standalone' in log and
              f"Simulation stop tick: {spec['sim_cycles']*1000} Network Tester completed simCycles" in log,'Exit')
        cfg=configparser.ConfigParser(interpolation=None,strict=False)
        cfg.read(out/'config.ini',encoding='utf-8')
        nw=cfg['system.ruby.network']
        check(int(nw['vcs_per_vnet'])==4 and int(nw['buffers_per_data_vc'])==4 and
              all(cfg[router]['latency']=='1' for router in nw['routers'].split()),'Buffer or router config')
        result=verify_from_copy(out)
        check([result[k] for k in ('foreground_packets','background_packets','flits_received',
              'flit_hops','cross_chiplet_flit_hops')]==[588,0,2940,7840,3920], 'Traffic mismatch')
        loads={(int(r['source']),int(r['destination'])):int(r['observed_flits']) for r in csvread(out/'link_flits.csv')}
        check(loads==link_counts(p,spec)==link_counts(p,old)
              and csvread(out/'link_flits.csv')==csvread(baseline/'link_flits.csv'),'Changed link volumes')
        if (phase,p) not in seen:
            seen.add((phase,p))
            check(read(baseline/'scheduled_summary.json')['foreground_batch_cycles']==rec['measured_p1'],'Baseline')
            a,b=frame(baseline,old,p,phase,1)
            flows.extend(a)
            endpoints.extend(b)
        a,b=frame(out,spec,p,phase,t)
        flows.extend(a)
        endpoints.extend(b)
        critical=max(b,key=lambda d:d['last'])
        row=compare(out,spec,p,'F')
        check(row['model_cycles']==rec['model_cycles'],'Changed predictions')
        new={**rec,**row,'measured_change':row['gem5_cycles']-rec['measured_p1'],
             'critical_dst':critical['dst'],'critical_first':critical['first'],
             'critical_flits':critical['flits'],'critical_idle':critical['idle']}
        check(new==original and {k:str(x) for k,x in new.items()}==prev,'Published comparison mismatch')
        check(sum(r['scenario']==name and r['placement']==p and int(r['batch_cycles'])==new['gem5_cycles']
                  for r in reported)==1,'Runner CSV mismatch')
        details.append(dict(scenario=name,placement=p,trace_sha256=runner.digest(out/'trace.log'),
                            trace_bytes=(out/'trace.log').stat().st_size,**metrics))
        measured.append(new)
        print('PASS',phase,p,t,new['gem5_cycles'],flush=True)
    check(dict(score(measured),rows=measured)==summary,'Aggregate scores changed')
    report=dict(status='PASS',new_simulations=0,verified_runs=8,registered_sha256=PLAN_SHA,
                binary_sha256_recorded=plan['binary_sha256'],binary_rehashed=False,
                gem5_seconds=sum(r['gem5_elapsed_seconds'] for r in details),
                trace_mib=sum(r['trace_bytes'] for r in details)/2**20,
                peak_rss_mib=max(r['gem5_peak_rss_kib'] for r in details)/1024,
                counted={k:sum(r[k] for r in measured) for k in ['flow_count','source_head_slots','receive_slots']},
                details=details)
    write_csv(OUT/'paired_flows.csv',flows)
    write_csv(OUT/'paired_endpoints.csv',endpoints)
    (OUT/'audit.json').write_text(json.dumps(report,indent=2)+'\n',encoding='utf-8')
    return report


if __name__=='__main__':
    print(json.dumps({k:v for k,v in audit().items() if k!='details'},indent=2))
