"""Three independent four-run extensions. Never write to archived run directories."""
import argparse
import json
from pathlib import Path
from statistics import mean
from audit_pacing import csvread, PLAN_SHA
from audit_calibration import check, read, runner, HERE
from endpoint_diagnostics import write_csv, receive_events, destination_rows
from screen_pacing import input_case
from generate import build_spec
from flit_model import simulate
from evaluate import link_counts
from traffic import scheduled_flows, foreground_ready_times
from pacing_check import make_cases, digest_map, PLAN, OUT

BOTH = ('0132','1302')
FWD,REV = 'cyclic','cyclic_reverse'
STAGES = ('isolate','matrix','scale')
REG = HERE/'extension_plan'
DEST = HERE/'extension_v1'


def designs(stage):
    if stage in ('isolate','scale'):
        return [(FWD,t,BOTH) for t in (1,5)]
    if stage=='matrix':
        return [(FWD,2,('1302',)),(REV,2,('1302',)),(REV,5,BOTH)]
    raise ValueError(stage)


def case_spec(stage,phase,t):
    spec=build_spec(phase=phase,stride=8 if stage=='scale' else 16)
    spec['name']=f'{stage}_{phase}_p{t}'
    for b in spec['foreground_blocks']:
        b['period']=t
    spec['workload']['pacing_period_cycles']=t
    if stage=='isolate':
        b=spec['foreground_blocks'][2]
        b['start_by_chiplet']=[x+1200 for x in b['start_by_chiplet']]
        b['start']=min(b['start_by_chiplet'])
        spec['workload']['intervention']='Only block 2 readiness shifted by 1200 cycles. Measure block 3.'
        spec['sim_cycles']+=1200
    return spec


def prediction(spec,p):
    flows=scheduled_flows(p,spec)
    rx=simulate(flows)['received']
    ready=foreground_ready_times(spec)
    tails=[max(ready[i][int(owner)],max(rx['F',f['src'],f['dst']][-1]
            for f in flows if f['block']==i)) for i,owner in enumerate(p)]
    return max(tails)-min(map(min,ready)),tails[3]


def build():
    plans={}
    for stage in STAGES:
        cases,records=[],[]
        for phase,t,placements in designs(stage):
            spec=case_spec(stage,phase,t)
            cases.append(spec)
            for p in placements:
                base=link_counts(p,input_case(phase,1))
                factor=2 if stage=='scale' else 1
                check(link_counts(p,spec)=={e:factor*v for e,v in base.items()},'Unexpected traffic change')
                batch,c3=prediction(spec,p)
                check(batch<spec['sim_cycles'],'Simulation budget too small')
                if stage=='isolate':
                    check(c3<min(spec['foreground_blocks'][2]['start_by_chiplet']),'Predicted overlap')
                records.append(dict(stage=stage,scenario=spec['name'],phase=phase,period=t,placement=p,
                                    metric='C3' if stage=='isolate' else 'batch',
                                    predicted_batch=batch,predicted_c3=c3))
        plans[stage]=dict(cases=cases,predictions=records)
    scripts=digest_map()
    for f in ('extend_pacing.py','generate.py','audit_pacing.py'):
        scripts[f]=runner.digest(HERE/f)
    return dict(label='MODEL_PREDICTIONS_ONLY',binary=read(PLAN)['binary_sha256'],scripts=scripts,stages=plans)


def baseline(phase,t,p):
    spec=input_case(phase,t)
    folder=HERE/'results_s16_v1' if t==1 else OUT/'verified_runs'
    out=folder/'runs'/spec['name']/p
    check(read(out/'scenario.json')==spec,'Baseline has changed')
    check(read(out/'input_fingerprint.json')['versions']['binary_sha256']==read(PLAN)['binary_sha256'],'Binary mismatch')
    r=read(out/'scheduled_summary.json')
    return r['foreground_batch_cycles'],int(r['foreground_block_last_tail_cycles']['3'])


def check_isolation(spec,r):
    start=min(spec['foreground_blocks'][2]['start_by_chiplet'])
    last=r['foreground_block_last_tail_cycles']['3']
    check(last<start,'C2 overlaps C3. Reject this isolation measurement.')
    return start-last


def collect(folder,stage,plan):
    raw=folder/'verified_runs'
    check(read(raw/'complete.json')==dict(status='COMPLETE',result_rows=4,unique_gem5_runs=4),'Incomplete')
    rows=[]
    for pred in plan['predictions']:
        name,p,t=pred['scenario'],pred['placement'],pred['period']
        spec=next(c for c in plan['cases'] if c['name']==name)
        out=raw/'runs'/name/p
        r=read(out/'scheduled_summary.json')
        check(read(out/'run_metrics.json')['gem5_return_code']==0 and read(out/'scenario.json')==spec,'Run failed')
        check(r['foreground_packets']==(1176 if stage=='scale' else 588),'Packet count changed')
        check(r['foreground_start_cycle']==0,'Unexpected time origin')
        flows=scheduled_flows(p,spec)
        c3=next(f['dst'] for f in flows if f['block']==3)
        data=destination_rows(receive_events(out/'trace.log',{(f['src'],f['dst']) for f in flows}))
        chosen=next(d for d in data if d['destination']==c3) if stage=='isolate' else max(data,key=lambda d:d['last_receive_cycle'])
        check(chosen['max_received_flits_per_cycle']==1,'Unexpected receive width')
        batch=r['foreground_batch_cycles']
        finish=int(r['foreground_block_last_tail_cycles']['3'])
        margin=check_isolation(spec,r) if stage=='isolate' else None
        actual,est=(finish,pred['predicted_c3']) if stage=='isolate' else (batch,pred['predicted_batch'])
        check(chosen['last_receive_cycle']==actual,'Local bound requires separate analysis')
        rows.append(dict(**pred,gem5_batch=batch,gem5_c3=finish,actual=actual,estimate=est,
                         error=est-actual,isolated_margin=margin,dst=chosen['destination'],
                         first=chosen['first_receive_cycle'],flits=chosen['received_flits'],
                         idle=chosen['receive_span_cycles']-chosen['active_receive_cycles']))
    return rows


def render(stage,rows):
    check(len(rows)==4 and len({(r['phase'],r['period'],r['placement']) for r in rows})==4,'Incomplete stage')
    lookup={(r['phase'],r['period'],r['placement']):r['actual'] for r in rows}
    lines=['# '+dict(isolate='推迟 C2 后的 C3 收齐时间',matrix='两种放置的完整对照',scale='包数加倍后的放置排名')[stage],
           '','本阶段 4 次新增 gem5 仿真。所有时间单位均为周期。误差按预测减实测计算。','',
           '| 调度 | 放置 | P | 指标 | 预测 | 实测 | 误差 | 目的节点 | 首收 | 空闲 |',
           '| --- | --- | ---: | --- | ---: | ---: | ---: | ---: | ---: | ---: |']
    for r in rows:
        ph='正向' if r['phase']==FWD else '反向'
        lines.append(f"| {ph} | {r['placement']} | {r['period']} | {r['metric']} | {r['estimate']} | "
                     f"{r['actual']} | {r['error']:+} | {r['dst']} | {r['first']} | {r['idle']} |")
    lines+=['',f"平均绝对误差为 {mean(abs(r['error']) for r in rows):.2f} 周期。",'']
    if stage=='isolate':
        lines+=['每个来源的 C2 推迟 1200 周期。C3 已在 C2 首个请求之前收齐。只比较 C3，整批时间不适用于此对照。','',
                '| P | 放置 | 原 C3 | 推迟后 C3 | 推迟后减原值 |','| ---: | --- | ---: | ---: | ---: |']
        for t in (1,5):
            for p in BOTH:
                old=baseline(FWD,t,p)[1]
                new=lookup[FWD,t,p]
                lines.append(f'| {t} | {p} | {old} | {new} | {new-old:+} |')
        lines.extend(['','正值表示原 C2 同时存在时 C3 更快。若移除重叠后两放置差异消失，说明 C2 的时间重叠会影响 C3。此实验未分离单条链路或单个仲裁器的作用。'])
    else:
        lines+=['下表差值为 0132 减 1302，负值表示 0132 更快。matrix 阶段复用 8 次旧实测，scale 阶段仅比较 1176 包内部的 4 次新实测。','',
                '| 调度 | P | 0132 | 1302 | 差值 |','| --- | ---: | ---: | ---: | ---: |']
        for phase in ((FWD,REV) if stage=='matrix' else (FWD,)):
            differences=[]
            for t in ((1,2,5) if stage=='matrix' else (1,5)):
                a,b=[lookup[phase,t,p] if (phase,t,p) in lookup else baseline(phase,t,p)[0] for p in BOTH]
                differences.append(a-b)
                ph='正向' if phase==FWD else '反向'
                lines.append(f'| {ph} | {t} | {a} | {b} | {a-b:+} |')
            lines.append(f"| {ph} P=1 到 P=5 | | | | "+('排名反转' if differences[0]*differences[-1]<0 else '未严格反转')+' |')
        lines+=['','仅检验指定放置的相对顺序，不推断全局最优。']
    return '\n'.join(lines)+'\n'


def main():
    ap=argparse.ArgumentParser()
    ap.add_argument('stage',choices=['prepare','check','all',*STAGES])
    ap.add_argument('--gem5',type=Path,default=Path.home()/'gem5')
    args=ap.parse_args()
    check(runner.digest(PLAN)==PLAN_SHA and read(OUT/'audit.json')['status']=='PASS','Check the eight runs first')
    package=build()
    reg=REG/'design.json'
    if args.stage=='prepare':
        check(not reg.exists() and not DEST.exists(),'Use check instead. Preserving registration.')
        REG.mkdir(exist_ok=True)
        reg.write_text(json.dumps(package,indent=2)+'\n',encoding='utf-8')
        write_csv(REG/'predictions.csv',[r for st in STAGES for r in package['stages'][st]['predictions']])
    check(package==read(reg),'Registered inputs, model or scripts changed')
    dry=args.stage in ('check','prepare')
    gem5=args.gem5.expanduser().resolve()
    if not dry:
        binary=gem5/'build/NULL/gem5.opt'
        check(binary.is_file() and runner.digest(binary)==package['binary'],'Use the calibrated gem5 binary')
    for st in (STAGES if dry or args.stage=='all' else [args.stage]):
        plan=package['stages'][st]
        folder=(REG/'dry_run' if dry else DEST)/st
        cases=make_cases(plan,folder/'profiles')
        print('Stage',st,flush=True)
        runner.execute(folder/'profiles',folder/'verified_runs',gem5,cases,dry)
        if not dry:
            rows=collect(folder,st,plan)
            report=render(st,rows)
            write_csv(folder/'measured.csv',rows)
            (folder/'findings.md').write_text(report,encoding='utf-8')
            print(report)
            print('Results:',folder/'findings.md',flush=True)
    print('PASS',args.stage,runner.digest(reg))


if __name__=='__main__':
    main()
