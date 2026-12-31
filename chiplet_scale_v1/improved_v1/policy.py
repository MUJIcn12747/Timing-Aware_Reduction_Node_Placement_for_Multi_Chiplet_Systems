"""Frozen shortlist and conservative queue-model selection, without measurement inputs."""
from pathlib import Path
import sys
from statistics import mean
from random import Random
sys.path.insert(0,str(Path(__file__).resolve().parent.parent))
from design import select,setup,volume
from matched import center
from queue_model import predict,Stalled
SEEDS=(17,41,73)
GUARD=.01

def settings():
    tasks=[dict(n=n,order=o,phase=ph,route=rt,cohort='existing')
      for n in (8,16) for ph in ('base','tail')
      for o in ('F0','F1','F2','F3','R0','R1','R2','R3') for rt in ('xy','table')]
    tasks += [dict(n=n,order=o,phase='jitter'+str(j),route=rt,cohort='holdout')
       for n in (8,16) for j,o in enumerate(('F0','F2','R0','R3')) for rt in ('xy','table')]
    return tasks
def readiness(t):
    R=setup(t['n'],t['order'],'tail' if t['phase']=='tail' else 'base')
    if t['cohort']=='holdout':
        rng=Random(20261216+100*t['n']+int(t['phase'][-1]))
        R=[[r+rng.randrange(161) for r in row] for row in R]
        origin=min(map(min,R))
        R=[[r-origin for r in row] for row in R]
    return R
def candidates(n,R,mode,order):
    old=select(n,R,mode)
    choices={'volume':old['volume'],'latest':old['latest']}
    choices['matched']=center(n,order) if all(R[b][c]==max(R[b]) for b,c in enumerate(center(n,order))) \
                     else tuple(max([a for a in old['volume']],key=lambda c:R[b][c]) for b in range(4))
    if len(set(choices['matched']))!=4:raise RuntimeError('Non-unique central owners')
    return choices
def predict_task(task):
    import time
    n,mode=task['n'],task['route'];R=readiness(task);choices=candidates(n,R,mode,task['order'])
    values={};start=time.time();stalls=[]
    for p in sorted(set(choices.values())):
        values[p]=[]
        for seed in (SEEDS if mode=='table' else SEEDS[:1]):
            try:
                values[p].append(predict(n,R,p,mode,seed))
            except Stalled as e:
                if mode=='xy':raise
                values[p].append(None)
                stalls.append(dict(owners=list(p),seed=seed,reason=str(e)))
    baseline=values[choices['volume']]
    admissible=[p for p,v in values.items() if p==choices['volume'] or
            all(t is not None and b is not None and t<=(1-GUARD)*b for t,b in zip(v,baseline))]
    winner=min(admissible,key=lambda p:(sum(values[p]) if None not in values[p] else float('inf'),p!=choices['volume'],p))
    return dict(task=task,ready=R,choices={k:list(p) for k,p in choices.items()},
         estimates=[dict(owners=list(p),cycles=v,mean=mean(v) if None not in v else None) for p,v in values.items()],
         stalls=stalls,
         chosen=list(winner),guard=GUARD,seeds=SEEDS if mode=='table' else SEEDS[:1],
         elapsed_seconds=time.time()-start)
