"""Offline XY placement selector. No measured completion times are used."""
import sys
from pathlib import Path
from itertools import combinations
from functools import lru_cache
from collections import defaultdict

HERE = Path(__file__).resolve().parent
REPO = HERE.parent
SCALE = REPO / 'chiplet_scale_v1'
sys.path[:0] = [str(SCALE/'direct'), str(SCALE/'improved_v1'), str(SCALE)]
from model import counts, ready, choose, node, edge_load
from design import dist, setup, select, COUNT
from queue_model import simulate, Stalled

def rx_finish(n,b,o,row,q):
    """Independent receiver estimate, ideal path and one flit per cycle."""
    arrivals = []
    for src,t in enumerate(row):
        if src == o:
            continue
        h=dist(n,node(n,src,b%4),node(n,o,b%4))
        # Same offset within each chip. Every two router hops cross one chip boundary.
        arrivals.append(t+7+2*h+3*(h//2))
    end=0
    for start in sorted(arrivals):
        end=max(end,start)+5*q
    return max(row[o],end-1)

def shortlist(n,R,Q,baseline,latest):
    m=len(Q)
    # edge_load uses the N-block counts, rescale for the four-block controls.
    direct_q=counts(n)
    end=[[rx_finish(n,b,o,r,Q[b]) for o in range(n)] for b,r in enumerate(R)]
    @lru_cache(None)
    def score(p):
        times=[end[b][o] for b,o in enumerate(p)]
        loads=defaultdict(int)
        for b,o in enumerate(p):
            for e,x in edge_load(n,b,o,'xy').items():
                loads[e]+=x*Q[b]/direct_q[b]
        return (max(times),max(loads.values()),sum(times),sum(x*x for x in loads.values()),p)
    # Two rounds from each starting point. Keep the membership fixed inside each search.
    def descend(p):
        for _ in range(2):
            best=p
            for i,j in combinations(range(m),2):
                a=list(p)
                a[i],a[j]=a[j],a[i]
                if score(tuple(a))<score(best):
                    best=tuple(a)
            if best==p:
                break
            p=best
        return p
    candidates={'volume':baseline,'latest':latest}
    for key,p in [('swap_volume',baseline),('swap_latest',latest)]:
        trial=descend(p)
        if trial not in candidates.values():
            candidates[key]=trial
    return candidates,end

def predict(n,R,Q,p):
    jobs=[dict(src=node(n,c,b%4),dst=node(n,o,b%4),count=Q[b],start=R[b][c],period=1)
          for b,o in enumerate(p) for c in range(n) if c!=o]
    try:
        rec=simulate(jobs,n,'xy',seed=17)['received']
    except Stalled:
        return None
    assert sum(map(len,rec.values()))==sum(Q)*(n-1)*5
    return max(max(max(a) for a in rec.values()),max(R[b][o] for b,o in enumerate(p)))

def plan_one(arg):
    n,order,mode=arg
    if mode=='direct':
        Q=counts(n)
        R=ready(n,order)
        old=choose(n,order,'xy')[0]
    else:
        Q=COUNT
        R=setup(n,order,mode)
        old=select(n,R,'xy')
    cand,end=shortlist(n,R,Q,old['volume'],old['latest'])
    pred={k:predict(n,R,Q,p) for k,p in cand.items()}
    base=pred['volume']
    def best(pool):
        eligible=[k for k in pool if pred[k] is not None and (base is None or pred[k]<=0.99*base)]
        return min(eligible,key=pred.get) if eligible else 'volume'
    return dict(n=n,order=order,mode=mode,candidates=cand,predictions=pred,
                receiver={k:max(end[b][o] for b,o in enumerate(p)) for k,p in cand.items()},
                pair_choice=best(['volume','latest']),choice=best(cand),
                original='volume' if old['gated']==old['volume'] else 'latest')
