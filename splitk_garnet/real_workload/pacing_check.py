"""Freeze a small prospective test, then run gem5 serially against the frozen inputs."""
import argparse
import csv
import json
from pathlib import Path
from statistics import mean

from audit_calibration import HERE, ROOT, check, read, runner
from check_flit_model import compare
from endpoint_diagnostics import write_csv
from evaluate import link_counts
from flit_model import predict
from screen_pacing import input_case

PLAN = HERE/'model_v1'/'prospective_plan.json'
OUT = HERE/'pacing_v1'
# Six symmetric controls at period 2, plus a same-period reversal test.
DESIGN = (
    ('cyclic',2,('0123','0132','0312')),
    ('cyclic_reverse',2,('0123','0132','0312')),
    ('cyclic',5,('0132','1302')),
)


def digest_map():
    paths = [HERE/f for f in ('flit_model.py','pacing_check.py','screen_pacing.py',
                               'check_flit_model.py','run.py','endpoint_diagnostics.py',
                               'audit_calibration.py','calibrate.py','evaluate.py')]
    paths += [ROOT/f for f in ('strategy.py','traffic.py','verify.py','verify_schedule.py',
                                'splitk.py','run_scheduled.py')]
    return {f.relative_to(ROOT).as_posix():runner.digest(f) for f in paths}


def prepare():
    records = []
    with (HERE/'model_v1/pacing_predictions.csv').open(encoding='utf-8',newline='') as stream:
        table = {(r['phase'],int(r['period']),r['placement']):int(r['model_cycles'])
                 for r in csv.DictReader(stream)}
    with (HERE/'results_s16_v1/results.csv').open(encoding='utf-8',newline='') as stream:
        baseline = {(r['scenario'],r['placement']):int(r['batch_cycles'])
                    for r in csv.DictReader(stream) if r['role']=='oracle'}
    for phase,period,placements in DESIGN:
        spec,base = input_case(phase,period),input_case(phase,1)
        for p in placements:
            check(link_counts(p,spec)==link_counts(p,base),'Traffic totals changed')
            pred = predict(p,spec)
            check(pred==table[phase,period,p],'Offline screen differs')
            cycles = baseline[base['name'],p]
            records.append(dict(phase=phase,period=period,placement=p,scenario=spec['name'],
                                model_cycles=pred, measured_p1=cycles, predicted_change=pred-cycles))
    return dict(label='FROZEN_PREDICTIONS_ONLY',scripts=digest_map(),
                binary_sha256=read(HERE/'calibration_v1/audit.json')['binary_sha256_recorded'][0],
                cases=[input_case(phase,t) for phase,t,_ in DESIGN], predictions=records)


def make_cases(plan,folder):
    folder.mkdir(parents=True,exist_ok=True)
    cases = []
    for spec in plan['cases']:
        name = spec['name']
        requests = [dict(policy='manual',role='manual',tie_count=1,placement=r['placement'])
                    for r in plan['predictions'] if r['scenario']==name]
        path = folder/(name+'.json')
        if path.exists():
            check(read(path)==spec, 'Changed input '+name)
        else:
            path.write_text(json.dumps(spec,indent=2)+'\n',encoding='utf-8')
        cases.append(dict(name=name,spec=spec,path=str(path.resolve()),requests=requests))
    return cases


def score(rows):
    lookup = {(r['phase'],r['period'],r['placement']):r['gem5_cycles'] for r in rows}
    expected = {(s,t,p) for s,t,ps in DESIGN for p in ps}
    check(set(lookup)==expected and len(rows)==len(expected),'Missing or duplicate prospective run')
    fwd,rev = 'cyclic','cyclic_reverse'
    gain = lambda ref,value:100*(ref-value)/ref
    fixed = mean((lookup[fwd,2,'0312'],lookup[rev,2,'0312']))
    adapt2 = mean((lookup[fwd,2,'0132'],lookup[rev,2,'0123']))
    joint = mean((lookup[fwd,5,'0132'],lookup[rev,2,'0123']))
    return dict(status='COMPLETE',runs=len(rows),
                exact_completion_matches=sum(r['absolute_error']==0 for r in rows),
                mae=mean(r['absolute_error'] for r in rows),
                max_error=max(r['absolute_error'] for r in rows),
                wrong_receive_slots=sum(r['mismatched_receive_slots'] for r in rows),
                wrong_source_head_slots=sum(r['mismatched_source_head_slots'] for r in rows),
                p2_order_reversal=(lookup[fwd,2,'0132']<lookup[fwd,2,'0123'] and
                                   lookup[rev,2,'0132']>lookup[rev,2,'0123']),
                p5_reversal_vs_p1=(lookup[fwd,5,'0132']<lookup[fwd,5,'1302']),
                mean_fixed_0312_p2=fixed,mean_adapt_p2=adapt2,mean_joint=joint,
                joint_gain_vs_fixed_0312_p2_pct=gain(fixed,joint),
                joint_gain_vs_adapt_p2_pct=gain(adapt2,joint),
                note='Selected configurations only. No claim of a measured global optimum.')


def analyze(plan,cases,output):
    raw=output/'verified_runs'
    check(read(raw/'complete.json')==dict(status='COMPLETE',result_rows=8,unique_gem5_runs=8),
          'Incomplete gem5 results')
    specs={c['name']:c['spec'] for c in cases}
    rows=[]
    for r in plan['predictions']:
        p,name = r['placement'],r['scenario']
        out=raw/'runs'/name/p
        check(read(out/'input_fingerprint.json')['versions']['binary_sha256']==plan['binary_sha256'],
              'Binary fingerprint mismatch')
        check(read(out/'run_metrics.json')['gem5_return_code']==0, 'gem5 returned a failure')
        row=compare(out,specs[name],p,'F')
        check(row['model_cycles']==r['model_cycles'],'Model changed after registration')
        check(read(out/'scheduled_summary.json')['foreground_packets']==588,'Changed traffic count')
        from endpoint_diagnostics import receive_events, destination_rows
        from traffic import scheduled_flows
        pairs={(f['src'],f['dst']) for f in scheduled_flows(p,specs[name])}
        endpoints=destination_rows(receive_events(out/'trace.log',pairs))
        critical=max(endpoints,key=lambda d:d['last_receive_cycle'])
        check(critical['last_receive_cycle']==row['gem5_cycles'], 'Check origin and local bound')
        rows.append({**r,**row,'measured_change':row['gem5_cycles']-r['measured_p1'],
                     'critical_dst':critical['destination'],'critical_first':critical['first_receive_cycle'],
                     'critical_flits':critical['received_flits'],
                     'critical_idle':critical['receive_span_cycles']-critical['active_receive_cycles']})
    report=score(rows)
    write_csv(output/'comparison.csv',rows)
    (output/'comparison.json').write_text(json.dumps(dict(report,rows=rows),indent=2)+'\n',encoding='utf-8')
    lines=['# 发包间隔与归约放置的独立验证','',
           'P 为每个来源两次请求之间的周期数。变化量按新实测减去同放置的 P=1 实测计算，负值表示更快。','',
           '| 调度 | 放置 | P | 原实测 | 冻结预测 | 新实测 | 变化 |',
           '| --- | --- | ---: | ---: | ---: | ---: | ---: |']
    for r in rows:
        phase='正向' if r['phase']=='cyclic' else '反向'
        lines.append(f"| {phase} | {r['placement']} | {r['period']} | {r['measured_p1']} | "
                     f"{r['model_cycles']} | {r['gem5_cycles']} | {r['measured_change']:+d} |")
    lines+=['',f"整批完成周期完全一致的有 {report['exact_completion_matches']}/8，"
            f"平均绝对误差为 {report['mae']:.2f} 周期，最大误差为 {report['max_error']} 周期。",
            f"两场景等权，固定 0312 且 P=2 平均 {report['mean_fixed_0312_p2']:g} 周期，"
            f"固定 P=2 并调整放置平均 {report['mean_adapt_p2']:g} 周期，"
            f"联合选择平均 {report['mean_joint']:g} 周期。",
            '本次只检验预先选定的 8 个组合，未实测完整搜索空间。'
            '通用运行器中 predicted_finish_cycle 为旧模型的估计，新模型预测只以本表和冻结计划为准。','']
    (output/'comparison.md').write_text('\n'.join(lines),encoding='utf-8')
    return report


def main():
    ap=argparse.ArgumentParser()
    mode=ap.add_mutually_exclusive_group()
    mode.add_argument('--freeze',action='store_true')
    mode.add_argument('--dry-run',action='store_true')
    ap.add_argument('--gem5',type=Path,default=Path.home()/'gem5')
    args=ap.parse_args()
    if args.freeze:
        check(not PLAN.exists() and not OUT.exists(),'Registration already exists. Do not overwrite it.')
        plan=prepare()
        PLAN.write_text(json.dumps(plan,indent=2)+'\n',encoding='utf-8')
        write_csv(PLAN.with_suffix('.csv'),plan['predictions'])
        print('Frozen 8 predictions',runner.digest(PLAN))
        return
    plan=read(PLAN)
    check(plan==prepare(),'Plan, inputs, screen or script changed since registration')
    output=HERE/'model_v1'/'dry_run' if args.dry_run else OUT
    gem5=args.gem5.expanduser().resolve()
    if not args.dry_run:
        binary=gem5/'build/NULL/gem5.opt'
        check(binary.is_file() and runner.digest(binary)==plan['binary_sha256'],
              'Use the same gem5 binary as in calibration_v1')
    cases=make_cases(plan,output/'profiles')
    copy=output/'registered_plan.json'
    if not copy.exists():
        copy.write_bytes(PLAN.read_bytes())
    check(copy.read_bytes()==PLAN.read_bytes(),'Registration differs from earlier attempt')
    runner.execute(output/'profiles',output/'verified_runs',gem5,cases,args.dry_run)
    if not args.dry_run:
        results=analyze(plan,cases,output)
        print(json.dumps(results,indent=2))
        print('Results:',output/'comparison.md')


if __name__=='__main__':
    main()
