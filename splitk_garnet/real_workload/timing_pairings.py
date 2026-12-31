"""Enumerate all assignments with each of four placements used twice across eight schedules.
These are exact rearrangements of the same 32 measurements, not independent runs.
"""
from collections import Counter
from itertools import permutations
from math import factorial
from statistics import mean,median
import json
from audit_timing_v2 import AUDIT, OUT, SHA, REG, ORDERS, RING, ZERO, DELAYS, MAIN, scenario, shifted
from audit_pacing import read, csvread, check, write_csv, runner
from timing_study import gain


def main():
    a = read(AUDIT/'audit.json')
    check(a['status']=='PASS' and a['registration_sha256']==runner.digest(REG)==SHA,'Audit first')
    policy = read(REG)['policy']
    values = {(r['order'],r['placement']):int(r['gem5_cycles']) for r in csvread(OUT/'order.csv')}
    check(len(values)==32,'Incomplete timing table')
    target = tuple(policy[o] for o in ORDERS)
    schedules = sorted(set(permutations(RING*2)))
    check(len(schedules)==factorial(8)//2**4 and target in schedules,'Bad enumeration')
    data = sorted((sum(values[o,p] for o,p in zip(ORDERS,seq))/8,seq) for seq in schedules)
    counts = Counter(x for x,_ in data)
    matched = next(x for x,seq in data if seq==target)
    check(matched==a['matched'] and mean(x for x,_ in data)==a['blind'],'Averages disagree')
    details = [dict(**dict(zip(ORDERS,seq)),mean_cycles=x,policy=int(seq==target)) for x,seq in data]
    write_csv(AUDIT/'pairings.csv',details)
    write_csv(AUDIT/'histogram.csv',[dict(cycles=x,weight=n) for x,n in sorted(counts.items())])
    endpoints = csvread(AUDIT/'endpoints.csv')
    mechanism = []
    for mode in ('ideal','delay01','offset1','offset2','offset3'):
        for group in ('timing','fixed2301'):
            for o in ORDERS:
                d = int(mode[-1]) if mode.startswith('offset') else 0
                actual = shifted(o,d)
                name = scenario(actual,MAIN,DELAYS[0] if mode=='delay01' else ZERO)['name']
                p = policy[o] if group=='timing' else '2301'
                r = [x for x in endpoints if x['scenario']==name and x['placement']==p]
                check(len(r)==4,'Missing blocks')
                last = max(int(x['last_ready']) for x in r)
                mechanism.append(dict(condition=mode,group=group,planned=o,actual=actual,placement=p,
                    batch=max(int(x['complete']) for x in r),origin=int(r[0]['origin']),
                    last_ready=last,last_remote_ready=max(int(x['remote_ready']) for x in r),
                    latest_local_blocks=sum(int(x['local_ready'])==last for x in r),
                    latest_remote_blocks=sum(int(x['remote_ready'])==last for x in r)))
    write_csv(AUDIT/'last_release.csv',mechanism)
    stats = dict(label='Measured reweighting of 32 runs; same link counts in each set of eight',
                 assignments=len(data),flit_hops_per_assignment=8*7840,cross_chiplet_hops_per_assignment=8*3920,
                 policy=matched,faster=sum(n for t,n in counts.items() if t<matched),ties_including_policy=counts[matched],
                 second_distinct=sorted(counts)[1],minimum=data[0][0],maximum=data[-1][0],
                 median=median(x for x,_ in data),average=mean(x for x,_ in data),
                 gain_vs_mean_pct=gain(a['blind'],matched))
    (AUDIT/'pairings.json').write_text(json.dumps(stats,indent=2)+'\n',encoding='utf-8')
    print(json.dumps(stats,indent=2))


if __name__=='__main__':
    main()
