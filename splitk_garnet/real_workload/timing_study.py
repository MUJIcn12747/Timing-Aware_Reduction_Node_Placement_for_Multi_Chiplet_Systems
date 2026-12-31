"""Reproducible offline screen. Model outputs stay separate from measured runs."""
import argparse
import csv
import json
from pathlib import Path
from statistics import mean

from timing_policy import (FACTORS, ORDERS, MAIN, EXTRA, COLUMNS, SPREADS, FALLBACK, ZERO,
                           PLACEMENTS, VOLUME, VOL_TIES, scenario, delay_masks, mapped,
                           choose_last, choose_timing, choose_endpoint, foreground_ready_times)
from evaluate import link_counts
from endpoint_diagnostics import write_csv

HERE = Path(__file__).resolve().parent
DATA = HERE/'timing_v2'
RING = ('0123','1230','2301','3012')


def jobs():
    return {'model_grid': [(o,k,ZERO,PLACEMENTS) for k in FACTORS for o in ORDERS],
            'extra_grid': [(o,MAIN,ZERO,PLACEMENTS) for o in EXTRA],
            'skew_grid': [(o,MAIN,mask,tuple(sorted({FALLBACK,'0123',choose_timing(scenario(o,MAIN))})))
                          for j in SPREADS for mask in delay_masks(j) for o in ORDERS]}


def gain(fixed, new):
    return 100*(fixed-new)/fixed


def grid_read(folder, name, items):
    with (folder/(name+'.csv')).open(encoding='utf-8',newline='') as f:
        rows = list(csv.DictReader(f))
    d = {(r['order'],int(r['k']),tuple(map(int,r['delays'].split())),r['placement']):int(r['model_cycles'])
         for r in rows}
    required = {(o,k,delay,p) for o,k,delay,ps in items for p in ps}
    if len(rows)!=len(required) or set(d)!=required:
        raise ValueError('Missing or repeated combinations in '+name)
    return d


def order_error(table):
    # A request was planned with order o. Its actual order is rotated by d.
    # At any d the actual orders are still uniformly distributed.
    if set(table)!={(o,p) for o in ORDERS for p in RING}:
        raise ValueError('Complete 8x4 table required')
    picks = {o:choose_timing(scenario(o,MAIN)) for o in ORDERS}
    ready = {o:foreground_ready_times(scenario(o,MAIN)) for o in ORDERS}
    values, maes = [], []
    for d in range(4):
        actual = {o:o[0]+str((int(o[1])+d)%4) for o in ORDERS}
        values.append(mean(table[actual[o],picks[o]] for o in ORDERS))
        maes.append(mean(abs(i-j) for o in ORDERS for x,y in zip(ready[o],ready[actual[o]])
                         for i,j in zip(x,y)))
    good, bad = values[0], mean(values[1:])
    fixed = {p:mean(table[o,p] for o in ORDERS) for p in RING}
    def cross(base):
        return (base-good)/(bad-good) if good<base<=bad else None
    return dict(correct=good,wrong=bad,by_rotation=values,readiness_mae_by_rotation=maes,
                wrong_mae=mean(maes[1:]),fixed=fixed,threshold_2301=cross(fixed[FALLBACK]),
                threshold_0123=cross(fixed['0123']),threshold_best_of_four=cross(min(fixed.values())))


def summarize_group(d, orders, k, group):
    lookup = {(o,p):d[o,k,ZERO,p] for o in orders for p in PLACEMENTS}
    per_fixed = {p:mean(lookup[o,p] for o in orders) for p in PLACEMENTS}
    fixed = min(per_fixed,key=lambda p:(per_fixed[p],p))
    picks = []
    for o in orders:
        spec = scenario(o,k)
        best = min(lookup[o,p] for p in PLACEMENTS)
        winners = [p for p in PLACEMENTS if lookup[o,p]==best]
        t, e, l = choose_timing(spec), choose_endpoint(spec), choose_last(spec)
        picks.append(dict(group=group,order=o,k=k,chosen=t,cycles=lookup[o,t],fixed=fixed,
                          fixed_cycles=lookup[o,fixed],baseline_cycles=lookup[o,FALLBACK],
                          round_cycles=lookup[o,'0123'],optimal_cycles=best,optimal=' '.join(winners),
                          raw_last=l,raw_last_cycles=lookup[o,l],endpoint=e,endpoint_cycles=lookup[o,e],
                          volume_tied=t in VOL_TIES))
    avg = lambda col: mean(r[col] for r in picks)
    a, b = avg('cycles'), per_fixed[fixed]
    return dict(group=group,k=k,schedules=len(orders),span=102*k,big_block_span=93*k,
                volume_round=per_fixed['0123'],volume_tie_mean=mean(per_fixed[p] for p in VOL_TIES),
                reference2301=per_fixed[FALLBACK],best_fixed=fixed,best_fixed_mean=b,
                endpoint_only=avg('endpoint_cycles'),last_only=avg('raw_last_cycles'),
                timing=a,model_best=avg('optimal_cycles'),wins=sum(r['cycles']<r['fixed_cycles'] for r in picks),
                draws=sum(r['cycles']==r['fixed_cycles'] for r in picks),
                model_best_hits=sum(r['cycles']==r['optimal_cycles'] for r in picks),
                gain_pct=gain(b,a),upper_pct=gain(b,avg('optimal_cycles'))),picks


def summarize(folder):
    tasks = jobs()
    grids = {name:grid_read(folder,name,items) for name,items in tasks.items()}
    all_data = {}
    ref = {p:link_counts(p,scenario('F0',1)) for p in PLACEMENTS}
    for name,items in tasks.items():
        for o,k,delay,ps in items:
            spec = scenario(o,k,delay)
            for p in ps:
                if link_counts(p,spec)!=ref[p]:
                    raise ValueError('Per-edge volume changed')
        for key,v in grids[name].items():
            if v!=all_data.setdefault(key,v):
                raise ValueError('Non-reproducible model value')
    summary, chosen = [], []
    groups = [('rotation',ORDERS,k) for k in FACTORS]+[('additional',EXTRA,MAIN),('all',COLUMNS,MAIN)]
    for name,orders,k in groups:
        row, picked = summarize_group(all_data,orders,k,name)
        summary.append(row)
        if name!='all':
            chosen.extend(picked)
    jitter = []
    for j in SPREADS:
        pairs = [(o,delay) for delay in delay_masks(j) for o in ORDERS]
        # Choose with the nominal profile even when the actual start times differ.
        a = [all_data[o,MAIN,delay,choose_timing(scenario(o,MAIN))] for o,delay in pairs]
        b = [all_data[o,MAIN,delay,FALLBACK] for o,delay in pairs]
        c = [all_data[o,MAIN,delay,'0123'] for o,delay in pairs]
        jitter.append(dict(spread=j,mae=j/2,scenarios=len(pairs),timing=mean(a),fixed2301=mean(b),
                           round0123=mean(c),gain_pct=gain(mean(b),mean(a)),
                           wins=sum(x<y for x,y in zip(a,b)),draws=sum(x==y for x,y in zip(a,b)),
                           losses=sum(x>y for x,y in zip(a,b))))
    error = order_error({(o,p):all_data[o,MAIN,ZERO,p] for o in ORDERS for p in RING})
    curve = []
    for percent in range(0,101,5):
        q = percent/100
        value = (1-q)*error['correct']+q*error['wrong']
        curve.append(dict(wrong_order_pct=percent,mean_abs_error=q*error['wrong_mae'],
                          expected_cycles=value,gain_vs_2301_pct=gain(error['fixed'][FALLBACK],value),
                          gain_vs_0123_pct=gain(error['fixed']['0123'],value)))
    for name,rows in [('summary',summary),('choices',chosen),('start_delay',jitter),('order_error',curve)]:
        write_csv(folder/(name+'.csv'),rows)
    report = dict(status='MODEL_ONLY',unique_combinations=len(all_data),
                  rows_including_overlap=sum(len(x) for x in grids.values()),order_error=error)
    (folder/'model_summary.json').write_text(json.dumps(report,indent=2)+'\n',encoding='utf-8')
    print(json.dumps(report,indent=2))


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--workers',type=int,default=1)
    parser.add_argument('--output',type=Path,default=DATA)
    parser.add_argument('--summarize-only',action='store_true')
    args = parser.parse_args()
    if not 1<=args.workers<=8:
        parser.error('Use between 1 and 8 workers for model jobs')
    args.output.mkdir(exist_ok=True,parents=True)
    if not args.summarize_only:
        for name,items in jobs().items():
            rows = [r for block in mapped(items,args.workers) for r in block]
            path = args.output/(name+'.csv')
            if path.exists():
                with path.open(encoding='utf-8',newline='') as f:
                    if list(csv.DictReader(f))!=[{k:str(v) for k,v in r.items()} for r in rows]:
                        raise ValueError('Prediction drift. Use a new --output directory')
            else:
                write_csv(path,rows)
            print('MODEL',name,len(rows),flush=True)
    summarize(args.output)


if __name__=='__main__':
    main()
