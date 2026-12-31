"""Find the best fixed placement using measurements and conservative receiver bounds.
The model ONLY orders runs. Exclusion depends solely on measurements and simple_bound.
"""
import argparse
import json
from pathlib import Path
import shutil
from statistics import mean
from run_timing import (OUT, HERE, REG, scenario, MAIN, PLACEMENTS, ORDERS, RING, check,
                        read, write_csv, runner, plan, run_one, simple_bound, check_run)
from audit_timing_v2 import AUDIT, SHA
from audit_pacing import csvread
from timing_study import gain, grid_read, jobs, DATA
from timing_policy import ZERO

DEST = HERE/'timing_fixed_v2'
FROZEN = DATA/'fixed_order.json'


def design():
    check(read(REG)==plan() and runner.digest(REG)==runner.digest(OUT/'registered.json')==SHA,
          'Changed v2 schedule or code')
    check(read(AUDIT/'audit.json')['status']=='PASS','Run audit_timing_v2.py before checking fixed placement')
    grid = grid_read(DATA,'model_grid',jobs()['model_grid'])
    ranked = {}
    for p in PLACEMENTS:
        if p in RING:
            continue
        group = []
        for o in ORDERS:
            lb = simple_bound(scenario(o,MAIN),p)
            pred = grid[o,MAIN,ZERO,p]
            check(pred>=lb,'Wrong lower bound')
            group.append(dict(order=o,lower=lb,model=pred))
        ranked[p] = sorted(group,key=lambda r:(r['lower']-r['model'],r['order']))
    return dict(stage='prioritize only; unmeasured values never count as measurements',
                v2_plan=SHA,driver=runner.digest(Path(__file__)),base=runner.digest(OUT/'order.csv'),
                binary=read(REG)['binary'],cases=ranked)


def load_previous():
    source = csvread(OUT/'order.csv')
    table = {}
    for r in source:
        o,p = r['order'],r['placement']
        folder = OUT/'runs'/r['scenario']/p
        v = read(folder/'scheduled_summary.json')['foreground_batch_cycles']
        check(v==int(r['gem5_cycles']) and read(folder/'scenario.json')==scenario(o,MAIN) and
              runner.digest(folder/'trace.log')==r['trace_sha256'],'Baseline changed')
        table[o,p] = v
    check(len(source)==len(table)==32 and set(table)=={(o,p) for p in RING for o in ORDERS},'Missing base cases')
    return table


def select(d,base,measure,full=False):
    table = dict(base)
    check(all(table[o,p]>=simple_bound(scenario(o,MAIN),p) for o,p in base),'Invalid observed lower bound')
    best = min(sum(base[o,p] for o in ORDERS) for p in RING)
    for p,cases in d['cases'].items():
        total = sum(c['lower'] for c in cases)
        for r in cases:
            if not full and total>best:
                break
            o = r['order']
            t = measure(o,p,r)
            check(t>=r['lower'],'Measured case violates the bound')
            table[o,p] = t
            total += t-r['lower']
        if all((o,p) in table for o in ORDERS):
            best = min(best,total)
    summary = []
    for p in PLACEMENTS:
        n = sum((o,p) in table for o in ORDERS)
        z = sum(table.get((o,p),simple_bound(scenario(o,MAIN),p)) for o in ORDERS)
        check(z>=best and (n==8 or z>best),'Unresolved fixed baseline')
        summary.append(dict(placement=p,measured=n,mean_lower_bound=z/8,
                            mean_measured=z/8 if n==8 else '',optimal=int(z==best and n==8)))
    return table,summary


def main():
    arg = argparse.ArgumentParser()
    arg.add_argument('mode',choices=['prepare','check','rank','full'])
    arg.add_argument('--gem5',type=Path,default=Path.home()/'gem5')
    args = arg.parse_args()
    d = design()
    if args.mode=='prepare':
        check(not FROZEN.exists() and not DEST.exists(),'Already prepared')
        FROZEN.write_text(json.dumps(d,indent=2)+'\n',encoding='utf-8')
    check(read(FROZEN)==d,'Input, code or registration changed')
    base = load_previous()
    if args.mode in ('prepare','check'):
        # Test control flow using predictions in memory only.
        fast,short = select(d,base,lambda o,p,r:r['model'])
        full,exact = select(d,base,lambda o,p,r:r['model'],True)
        check(len(full)==192 and [r['optimal'] for r in short]==[r['optimal'] for r in exact],'Dry check')
        # Verify a potentially faster position always gets measured in full.
        for alt in d['cases']:
            val = lambda o,p,r:r['lower'] if p==alt else r['model']
            _,a = select(d,base,val)
            _,b = select(d,base,val,True)
            check([r['optimal'] for r in a]==[r['optimal'] for r in b],'New winner was missed')
        print('PASS dry run. Predicted extra runs',len(fast)-32,'maximum',len(full)-32,
              'plan',runner.digest(FROZEN))
        return
    gem5 = args.gem5.expanduser().resolve()
    binpath = gem5/'build/NULL/gem5.opt'
    check(binpath.is_file() and runner.digest(binpath)==d['binary'],'Use the same calibrated gem5')
    DEST.mkdir(exist_ok=True)
    saved = DEST/'registration.json'
    if not saved.exists():
        saved.write_bytes(FROZEN.read_bytes())
    check(saved.read_bytes()==FROZEN.read_bytes(),'Changed registration')
    records = []
    def measure(o,p,r):
        spec = scenario(o,MAIN)
        target = DEST/'runs'/spec['name']/p
        print(f'[{len(records)+1}] {o} {p}', 'recheck' if target.exists() else 'run',flush=True)
        if not target.exists():
            check(shutil.disk_usage(DEST).free>160*2**20,'Not enough free disk space')
            run_one(gem5,spec,p,target)
        result = check_run(target,spec,p,d['binary'])
        check(result['model_cycles']==r['model'],'Frozen model has drifted')
        records.append(dict(order=o,lower=r['lower'],**result))
        return result['gem5_cycles']
    table,stats = select(d,base,measure,args.mode=='full')
    chosen = read(REG)['policy']
    adapt = mean(base[o,chosen[o]] for o in ORDERS)
    winners = [r['placement'] for r in stats if r['optimal']]
    fixed = min(r['mean_lower_bound'] for r in stats)
    report = ['# 8 种调度下的最佳固定放置','',
              f"复用 32 次实测，本次核验其余组合中的 {len(records)} 次，共 {len(table)} 项。8 种调度等权。每个固定放置在所有调度中使用同一个编号。",
              f"最佳固定放置为 {'、'.join(winners)}，平均 {fixed:.3f} 周期。按时序选择平均 {adapt:.3f} 周期，缩短 {gain(fixed,adapt):.2f}%。",'',
              '完整测量的方案按实测均值排名。未完整测量的方案按已测值与未测场景的接收端理论下界求平均，仅当该平均值严格大于已完整测量的最佳时间时才排除。模型仅用于安排测量次序。']
    if len(table)==192:
        best = mean(min(table[o,p] for p in PLACEMENTS) for o in ORDERS)
        hits = sum(table[o,chosen[o]]==min(table[o,p] for p in PLACEMENTS) for o in ORDERS)
        report += ['',f'每个场景都测了 24 个候选。逐场景最优平均 {best:.3f} 周期，时序策略达到最优 {hits}/8。']
    write_csv(DEST/(args.mode+'_measurements.csv'),records)
    write_csv(DEST/(args.mode+'_bounds.csv'),stats)
    (DEST/(args.mode+'.md')).write_text('\n'.join(report)+'\n',encoding='utf-8')
    print('\n'.join(report))
    print('PASS',args.mode,DEST/(args.mode+'.md'))


if __name__=='__main__':
    main()
