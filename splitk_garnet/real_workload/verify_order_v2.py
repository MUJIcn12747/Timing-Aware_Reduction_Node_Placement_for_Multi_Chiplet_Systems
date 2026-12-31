"""Resolve per-schedule optima using a strict receiver bound and up to 14 additional runs."""
import argparse
import json
import shutil
from pathlib import Path
from statistics import mean
from audit_final import SHA, FIXED_SHA, verify_bound_table
from audit_extension import check, check_run, read, runner
from audit_pacing import csvread
from run_timing import (OUT, HERE, REG, plan, write_csv, ORDERS, PLACEMENTS, MAIN,
                        scenario, run_one, simple_bound)
from verify_fixed_v2 import FROZEN, DEST, design

BASE = OUT/'audit_final'
EXTRA = HERE/'timing_order_v2'


def select_cases(detail):
    selection, report = [], []
    for order in ORDERS:
        group = [r for r in detail if r['order']==order]
        known = [r for r in group if r['source']=='gem5']
        best = min(int(r['measured']) for r in known)
        winners = [r['placement'] for r in known if int(r['measured'])==best]
        candidates = [r for r in group if r['source']=='lower_bound' and int(r['lower'])<=best]
        report.append(dict(order=order,measured=len(known),best_measured=best,
                           best_placements=' '.join(winners),unresolved=len(candidates),
                           excluded=len(group)-len(known)-len(candidates)))
        for r in candidates:
            selection.append(dict(order=order,placement=r['placement'],lower=int(r['lower']),
                                  best_measured=best))
    return selection, report


def complete(detail, extra, policy):
    result = []
    for order in ORDERS:
        obs, lower = {}, {}
        for row in detail:
            if row['order'] != order:
                continue
            p = row['placement']
            if row['source']=='gem5':
                obs[p] = int(row['measured'])
            elif (order,p) in extra:
                obs[p] = extra[order,p]
                check(obs[p]>=int(row['lower']), 'New run violates the receiver bound')
            else:
                lower[p] = int(row['lower'])
        check(set(obs) | set(lower)==set(PLACEMENTS) and not set(obs).intersection(lower), 'Coverage')
        best = min(obs.values())
        check(all(v>best for v in lower.values()), 'Unresolved placement')
        winners = sorted(p for p,v in obs.items() if v==best)
        t = obs[policy[order]]
        result.append(dict(order=order,chosen=policy[order],policy_cycles=t,minimum_cycles=best,
                           gap_cycles=t-best,optimal_placements=' '.join(winners),
                           optima=len(winners),measured=len(obs),excluded=len(lower)))
    return result


def prepare():
    audit = read(BASE/'audit.json')
    check(audit['status']=='PASS' and audit['total_distinct_traces']==184, 'Run audit_final.py first')
    reg = read(REG)
    check(runner.digest(REG)==runner.digest(OUT/'registered.json')==SHA and plan()==reg,
          'Plan changed')
    check(runner.digest(FROZEN)==runner.digest(DEST/'registration.json')==FIXED_SHA
          and design()==read(FROZEN), 'Fixed plan changed')
    ts, fx = csvread(OUT/'masks.csv'),csvread(DEST/'rank_measurements.csv')
    for r in ts:
        r['delays'] = json.loads(r['delays'])
    for row in fx+[r for r in ts if not any(r['delays'])]:
        folder = HERE/row['source_dir']
        check(runner.digest(folder/'trace.log')==row['trace_sha256'] and
              read(folder/'scenario.json')==scenario(row['order'],MAIN), 'Archived trace or spec changed')
        summary = read(folder/'scheduled_summary.json')
        check(summary['placement']==row['placement'] and
              summary['foreground_batch_cycles']==int(row['gem5_cycles']), 'Archived result changed')
    detail = verify_bound_table(ts,fx,{r['placement']:r for r in csvread(DEST/'rank_bounds.csv')})
    check([{k:str(v) for k,v in r.items()} for r in detail]==csvread(BASE/'bounds_by_order.csv'),
          'Bound table changed')
    candidates, counts = select_cases(detail)
    check(len(candidates)==14 and sum(r['excluded'] for r in counts)==78, 'Unexpected case count')
    manifest = dict(stage='post-hoc per-order optima',binary=reg['binary'],policy=reg['policy'],
                    fixed_plan_sha256=FIXED_SHA,timing_plan_sha256=SHA,
                    source_sha256=runner.digest(BASE/'bounds_by_order.csv'),cases=candidates)
    EXTRA.mkdir(exist_ok=True)
    dest = EXTRA/'plan.json'
    if not dest.exists():
        dest.write_text(json.dumps(manifest,indent=2)+'\n',encoding='utf-8')
    check(read(dest)==manifest, 'Prior plan changed')
    write_csv(EXTRA/'pending.csv', candidates)
    write_csv(EXTRA/'coverage_before.csv',counts)
    return manifest, detail


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('mode', choices=['check','run'])
    parser.add_argument('--gem5',type=Path,default=Path.home()/'gem5')
    args=parser.parse_args()
    manifest,detail=prepare()
    cases=manifest['cases']
    if args.mode=='check':
        # Exercise both a new winner and a tie. These values are never saved.
        for key in ('lower','best_measured'):
            table={(r['order'],r['placement']):r[key] for r in cases}
            complete(detail,table,manifest['policy'])
        print('PASS check. 100 measured, 78 strictly excluded, 14 to verify. No new simulation.')
        return
    gem5=args.gem5.expanduser().resolve()
    binary=gem5/'build/NULL/gem5.opt'
    check(binary.is_file() and runner.digest(binary)==manifest['binary'], 'Use original NULL gem5.opt')
    observations,rows={},[]
    for i,r in enumerate(cases,1):
        o,p=r['order'],r['placement']
        spec=scenario(o,MAIN)
        check(simple_bound(spec,p)==r['lower'], 'Changed bound')
        dest=EXTRA/'runs'/spec['name']/p
        earlier=DEST/'runs'/spec['name']/p
        if not dest.exists() and earlier.exists():
            dest=earlier
        print(f"[{i}/{len(cases)}] {o} {p}",'recheck' if dest.exists() else 'run',flush=True)
        if not dest.exists():
            check(shutil.disk_usage(EXTRA).free>160*2**20, 'Insufficient disk space')
            run_one(gem5,spec,p,dest)
        result=check_run(dest,spec,p,manifest['binary'])
        observations[o,p]=result['gem5_cycles']
        rows.append({**r,**result})
    check(len({r['trace_sha256'] for r in rows})==len(cases),'Duplicate traces')
    per_order=complete(detail,observations,manifest['policy'])
    write_csv(EXTRA/'measurements.csv',rows)
    write_csv(EXTRA/'optima.csv',per_order)
    hits=sum(r['gap_cycles']==0 for r in per_order)
    best=mean(r['minimum_cycles'] for r in per_order)
    policy=mean(r['policy_cycles'] for r in per_order)
    lines=['# 逐调度最优放置复核','',
           f'按时序选择在 {hits}/8 种调度下达到最优，平均 {policy:.3f} 周期。逐调度最优平均 {best:.3f} 周期。',
           '合计 114 项实测。其余 78 项的接收端下界严格大于对应调度的实测最小值。','',
           '| 调度 | 时序选择 | 策略周期 | 最小周期 | 差距 | 所有最优放置 |',
           '| --- | --- | ---: | ---: | ---: | --- |']
    lines.extend('| {order} | {chosen} | {policy_cycles} | {minimum_cycles} | {gap_cycles} | {optimal_placements} |'.format(**r)
                 for r in per_order)
    (EXTRA/'findings.md').write_text('\n'.join(lines)+'\n',encoding='utf-8')
    print('\n'.join(lines))
    print('PASS',EXTRA/'findings.md')


if __name__=='__main__':
    main()
