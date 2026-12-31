"""Precommit decisions for the remaining four perturbed TABLE orders.
Use the exact same guard, samples, inputs and routing configuration."""
import json
import hashlib
import argparse
from concurrent.futures import ProcessPoolExecutor
from random import Random
from recover import HERE,plan,hashfile,identify_experiment,root,save,check,flows,lower,volume,read
from guarded import decide
from policy import readiness,candidates,SEEDS,GUARD,Stalled,predict
def predict_pair(t):
    n=t['n'];R=readiness(t)
    options=candidates(n,R,'table',t['order'])
    options={k:list(options[k]) for k in ('volume','matched')}
    estimates=[];stalls=[]
    for p in options.values():
        v=[]
        for seed in SEEDS:
            try:v.append(predict(n,R,p,'table',seed))
            except Stalled as e:
                v.append(None);stalls.append(dict(owners=p,seed=seed,reason=str(e)))
        estimates.append(dict(owners=p,cycles=v))
    x=dict(task=t,ready=R,choices=options,estimates=estimates,stalls=stalls)
    return dict(record=x,decision=decide(x))
def directory():
    code=hashfile(HERE/'confirm.py')+hashfile(HERE/'guarded.py')+hashfile(HERE/'recover.py')+root()[0].name
    return HERE/'confirm'/hashlib.sha256(code.encode()).hexdigest()[:14]
def freeze(jobs):
    tasks=[dict(n=n,order=o,route='table',phase='jitter'+str(j),cohort='holdout')
          for n in (8,16) for j,o in enumerate(('F1','F3','R1','R2'),4)]
    out=directory();out.mkdir(parents=True,exist_ok=True)
    with ProcessPoolExecutor(jobs) as pool:
        rows=list(pool.map(predict_pair,tasks))
    save(out/'frozen.json',json.dumps(rows,indent=1,sort_keys=True)+'\n')
    print('frozen before additional measurements',out,len(rows),flush=True)
def cases():
    rows=read(directory()/'frozen.json')
    tests=[]
    for row in rows:
        x=row['record'];t=x['task'];n=t['n'];R=x['ready']
        check(row['decision']==decide(x),'altered selector')
        for k,p in x['choices'].items():
            tests.append(dict(n=n,route='table',order=t['order'],phase=t['phase'],owners=p,ready=R,policies=[k],
                 lower=lower(n,R),owner_lower=lower(n,R,p),volume=list(volume(n,tuple(p),'table')),
                 stop=max(map(max,R))+280*(n-1)*3+1024,flows=flows(n,R,p)))
    return tests
def measure(jobs):
    d=directory()
    with ProcessPoolExecutor(jobs) as pool:rows=list(pool.map(identify_experiment,[(d,s) for s in cases()]))
    save(d/'results.json',json.dumps(rows,indent=1,sort_keys=True)+'\n')
    print('additional audit',len(rows),sum(r['status']=='incomplete' for r in rows),'incomplete')
if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('--jobs',type=int,default=4,choices=range(1,7))
    a=parser.parse_args()
    freeze(a.jobs)
    measure(a.jobs)
