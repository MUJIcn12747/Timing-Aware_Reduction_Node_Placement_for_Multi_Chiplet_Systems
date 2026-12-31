"""Frozen, resumable v2 Garnet validation. Model results are never used as measurements."""
import argparse
import contextlib
import io
import json
from pathlib import Path
import shutil
from statistics import mean
import tempfile
import sys
from uuid import uuid4

from timing_policy import (MAIN, ZERO, FALLBACK, ORDERS, PLACEMENTS, VOL_TIES, scenario,
                           choose_timing, delay_masks, predict, foreground_ready_times)
from timing_study import DATA, HERE, RING, gain, grid_read, jobs, order_error
from audit_extension import check_run, check, read, runner, write_csv
from pacing_check import digest_map, make_cases
from evaluate import link_counts

REG = DATA/'validation_plan.json'
OUT = HERE/'timing_gem5_v2'
SIZES = {'pilot':4,'ideal':20,'order':32,'all':46,'masks':116}
DELAYS = delay_masks(650)


@contextlib.contextmanager
def workspace(parent=None):
    # Use Linux private temporary space for the high-volume Ruby log and
    # inherited workspace permissions for Windows-side dry runs.
    if sys.platform!='win32':
        with tempfile.TemporaryDirectory(dir=parent,prefix='splitk_') as temp:
            yield Path(temp)
        return
    parent = parent or DATA
    name = 'timing_tmp_'+uuid4().hex
    folder = parent/name
    folder.mkdir()
    try:
        yield folder
    finally:
        if folder.resolve().parent==parent.resolve() and folder.name==name:
            shutil.rmtree(folder)


def plan():
    tables = jobs()
    ref = grid_read(DATA,'model_grid',tables['model_grid'])
    skew = grid_read(DATA,'skew_grid',tables['skew_grid'])
    cases, attempts, seen = {}, [], set()
    def add(stage,o,delay,ps):
        spec = scenario(o,MAIN,delay)
        name = spec['name']
        cases[name] = spec
        for p in ps:
            if (name,p) in seen:
                continue
            seen.add((name,p))
            value = (ref if delay==ZERO else skew)[o,MAIN,delay,p]
            check(link_counts(p,spec)==link_counts(p,scenario('F0',1)), 'Changed link totals')
            attempts.append(dict(scenario=name,order=o,stage=stage,delays=list(delay),
                                 placement=p,predicted=value))
    pick = {o:choose_timing(scenario(o,MAIN)) for o in ORDERS}
    check(set(pick.values())==set(RING) and set(RING)<=set(VOL_TIES),'Changed policy or volume ties')
    for o in ('F0','R0'):
        add('pilot',o,ZERO,[FALLBACK,pick[o]])
    for o in ORDERS:
        add('ideal',o,ZERO,[FALLBACK,'0123',pick[o]])
    for o in ORDERS:
        add('order',o,ZERO,RING)
    for i,d in enumerate(DELAYS):
        for o in ORDERS:
            add('all' if i==0 else 'masks',o,d,[FALLBACK,pick[o]])
    for key,n in SIZES.items():
        check(len(attempts)==n or attempts[n]['stage']!=key,'Unexpected stage boundary')
        check(attempts[n-1]['stage']==key,'Unexpected run count')
    scripts = digest_map()
    for fn in ('timing_policy.py','timing_study.py','run_timing.py','audit_extension.py',
               'generate.py','audit_pacing.py','extend_pacing.py'):
        scripts['real_workload/'+fn] = runner.digest(HERE/fn)
    return dict(status='PREDICTION_ONLY',binary=read(HERE/'extension_plan/design.json')['binary'],
                scripts=scripts,policy=pick,cases=cases,predictions=attempts)


def simple_bound(spec,p):
    """Earliest possible batch with zero transit delay and one received flit/cycle."""
    ready = foreground_ready_times(spec)
    limit = max(map(max,ready))
    for b,c in enumerate(p):
        rem = sorted(x for s,x in enumerate(ready[b]) if s!=int(c))
        n = spec['foreground_blocks'][b]['count']*5
        limit = max(limit,max(t+(3-i)*n-1 for i,t in enumerate(rem)))
    return limit-min(map(min,ready))


def score(rows, policy):
    observed = {(r['order'],tuple(r['delays']),r['placement']):r['gem5_cycles'] for r in rows}
    check(len(rows)==len(observed),'Repeated measurement')
    def value(o,p,d=ZERO):
        return observed[o,d,p]
    def comparison(orders,ds,base):
        pairs = [(value(o,policy[o],d),value(o,base,d)) for d in ds for o in orders]
        a,b = (mean(x) for x in zip(*pairs))
        return dict(timing=a,fixed=b,gain_pct=gain(b,a),wins=sum(x<y for x,y in pairs),
                    ties=sum(x==y for x,y in pairs),losses=sum(x>y for x,y in pairs))
    res = dict(runs=len(rows),batch_exact=sum(r['absolute_error']==0 for r in rows),
               mean_abs_error=mean(r['absolute_error'] for r in rows))
    if len(rows)==4:
        res['pilot2301'] = comparison(('F0','R0'),[ZERO],FALLBACK)
    if len(rows)>=20:
        res['ideal2301'] = comparison(ORDERS,[ZERO],FALLBACK)
        res['ideal0123'] = comparison(ORDERS,[ZERO],'0123')
        lower = {}
        for p in PLACEMENTS:
            vals = []
            for o in ORDERS:
                bound = simple_bound(scenario(o,MAIN),p)
                v = observed.get((o,ZERO,p),bound)
                check(v>=bound,'Violation of one-flit receiver bound')
                vals.append(v)
            lower[p] = mean(vals)
        lo = min(lower.values())
        res['fixed_mean_lower_bound'] = lo
        res['gain_lower_bound_pct'] = gain(lo,res['ideal2301']['timing'])
    if len(rows)>=32:
        err = order_error({(o,p):value(o,p) for o in ORDERS for p in RING})
        err['uncorrelated'] = mean(err['by_rotation'])
        err['mae_uncorrelated'] = mean(err['readiness_mae_by_rotation'])
        err['uncorrelated_gain_pct'] = gain(err['fixed'][FALLBACK],err['uncorrelated'])
        res['order_error'] = err
    if len(rows)>=46:
        res['delay01'] = comparison(ORDERS,DELAYS[:1],FALLBACK)
    if len(rows)==116:
        res['all_delays'] = comparison(ORDERS,DELAYS,FALLBACK)
    return res


def report(res):
    text = ['# 就绪时间与归约放置的 Garnet 验证','',
            f"已核验 {res['runs']} 次独立实测。整批收齐时间与冻结预测一致的有 {res['batch_exact']} 次，平均绝对误差 {res['mean_abs_error']:.2f} 周期。",'',
            '| 条件 | 对照 | 对照周期 | 时序策略周期 | 缩短比例 | 胜 / 平 / 负 |',
            '| --- | --- | ---: | ---: | ---: | ---: |']
    for key,label,p in [('pilot2301','原两种顺序，计算耗时放大 8 倍','2301'),('ideal2301','预测准确，8 种顺序','2301'),
                        ('ideal0123','预测准确，8 种顺序','0123'),('delay01','片 0 和 1 晚启动 650 周期','2301'),
                        ('all_delays','两片晚启动，全部 6 种组合','2301')]:
        if key in res:
            r = res[key]
            text.append(f"| {label} | {p} | {r['fixed']:.2f} | {r['timing']:.2f} | {r['gain_pct']:+.2f}% | {r['wins']} / {r['ties']} / {r['losses']} |")
    text += ['','所有场景均为受控的 ResNet-50 单卷积层通信，每批 588 包。固定放置下逐链路总量相同。时间从实际最早就绪到全部远端包和本地部分和就绪。']
    if 'ideal2301' in res:
        text += ['',f"对未测组合给出零传输延迟、接收端每周期 1 个 flit 的乐观下界，已测组合用实测值。24 种固定放置的最优平均时间不会低于 {res['fixed_mean_lower_bound']:.2f} 周期。时序策略相对最佳固定放置的收益下界为 {res['gain_lower_bound_pct']:+.2f}%。此项是界限，未实测全部 192 种组合。"]
    if 'order_error' in res:
        r = res['order_error']
        text += ['','## 任务顺序误判','',
                 f"从 8 种顺序与 4 种放置的实测表配对计算。保持方向不变，轮转起点预测错误时，另外三个起点等概率。选对时平均 {r['correct']:.2f} 周期，选错时平均 {r['wrong']:.2f} 周期。"]
        if r['threshold_2301'] is not None:
            text.append(f"相对固定 2301 的期望收益在误判率 {100*r['threshold_2301']:.2f}% 处降为零。")
        else:
            text.append('在这组样本中没有从正收益到非正收益的交点。')
        text += ['',f"独立均匀猜测起点时，误判率为 75%，16 个就绪时刻的平均绝对误差为 {r['mae_uncorrelated']:.2f} 周期，平均耗时 {r['uncorrelated']:.2f} 周期，相对 2301 的收益为 {r['uncorrelated_gain_pct']:+.2f}%。两片晚启动 650 周期时平均绝对误差也为 325 周期。"]
    return '\n'.join(text)+'\n'


def run_one(gem5,spec,p,target):
    """Write verbose logging to the local Linux filesystem; archive only verified runs."""
    target.parent.mkdir(parents=True,exist_ok=True)
    with workspace() as folder:
        scratch = Path(folder)
        cases = make_cases(dict(cases=[spec],predictions=[dict(scenario=spec['name'],placement=p)]),scratch/'input')
        src = scratch/'raw/runs'/spec['name']/p
        try:
            with contextlib.redirect_stdout(io.StringIO()):
                runner.execute(scratch/'input',scratch/'raw',gem5,cases,False)
        except Exception as exc:
            error = OUT/'errors'/spec['name']/p
            error.mkdir(parents=True,exist_ok=True)
            for fn in ('driver.log','simulation.log','scenario.json'):
                if (src/fn).is_file():
                    shutil.copyfile(src/fn,error/fn)
            raise RuntimeError(f'Simulation failed. See {error}') from exc
        # Same-filesystem rename exposes a case only after the entire copy succeeds.
        with workspace(target.parent) as temp:
            dest = Path(temp)/'run'
            # The generated pseudo-filesystem is disposable; it may contain symlinks.
            shutil.copytree(src,dest,copy_function=shutil.copyfile,ignore=shutil.ignore_patterns('fs'))
            check(runner.digest(src/'trace.log')==runner.digest(dest/'trace.log'),'Log copy failed')
            dest.rename(target)


def publish(stage,rows,policy):
    results = dict(status='MEASURED',**score(rows,policy))
    write_csv(OUT/(stage+'.csv'),rows)
    (OUT/(stage+'.json')).write_text(json.dumps(results,indent=2)+'\n',encoding='utf-8')
    message = report(results)
    (OUT/(stage+'.md')).write_text(message,encoding='utf-8')
    print(message,flush=True)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('mode',choices=['freeze','check',*SIZES])
    ap.add_argument('--gem5',type=Path,default=Path.home()/'gem5')
    args = ap.parse_args()
    design = plan()
    if args.mode=='freeze':
        check(not REG.exists() and not OUT.exists(),'Preserving registration')
        REG.write_text(json.dumps(design,indent=2)+'\n',encoding='utf-8')
    check(read(REG)==design,'Frozen inputs, code or model changed')
    gem5 = args.gem5.expanduser().resolve()
    if args.mode in ('freeze','check'):
        with workspace(DATA) as tmp:
            dry = dict(cases=list(design['cases'].values()),predictions=design['predictions'])
            cases = make_cases(dry,Path(tmp)/'inputs')
            runner.execute(Path(tmp)/'inputs',Path(tmp)/'dry',gem5,cases,True)
        for r in design['predictions']:
            spec = design['cases'][r['scenario']]
            check(predict(r['placement'],spec)==r['predicted']<spec['sim_cycles'],'Prediction or time limit')
        print('PASS check. Default 46 runs, optional 116 total. Plan SHA256',runner.digest(REG))
        return
    binary = gem5/'build/NULL/gem5.opt'
    check(binary.is_file() and runner.digest(binary)==design['binary'],'Use the calibrated NULL gem5.opt')
    OUT.mkdir(exist_ok=True)
    saved = OUT/'registered.json'
    if not saved.exists():
        saved.write_bytes(REG.read_bytes())
    check(saved.read_bytes()==REG.read_bytes(),'Different previous registration')
    n = SIZES[args.mode]
    stages = {size:stage for stage,size in SIZES.items()}
    rows = []
    missing = sum(not (OUT/'runs'/r['scenario']/r['placement']).exists()
                  for r in design['predictions'][:n])
    check(shutil.disk_usage(OUT).free>(128+missing*32)*2**20,'Insufficient free space for archived traces')
    check(shutil.disk_usage(tempfile.gettempdir()).free>128*2**20,'Need at least 128 MiB temporary space')
    print('Remaining simulations:',missing,'temporary directory:',tempfile.gettempdir(),flush=True)
    for i,r in enumerate(design['predictions'][:n],1):
        spec = design['cases'][r['scenario']]
        p = r['placement']
        target = OUT/'runs'/r['scenario']/p
        print(f"[{i}/{n}] {r['scenario']} {p}",'recheck' if target.exists() else 'run',flush=True)
        if not target.exists():
            run_one(gem5,spec,p,target)
        result = check_run(target,spec,p,design['binary'])
        check(result['model_cycles']==r['predicted'],'Frozen prediction differs')
        rows.append({**r,**result})
        print('  gem5',result['gem5_cycles'],'prediction',r['predicted'],flush=True)
        if i in stages:
            publish(stages[i],rows,design['policy'])
    print('PASS',args.mode,OUT/(args.mode+'.md'))


if __name__=='__main__':
    main()
