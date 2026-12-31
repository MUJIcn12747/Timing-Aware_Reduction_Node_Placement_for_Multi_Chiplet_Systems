"""Separate prospective experiment on phase prediction errors. No training data required."""
from pathlib import Path
import sys,json,hashlib,argparse,random,statistics
from concurrent.futures import ProcessPoolExecutor
HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parent))
from guarded import decide
from recover import save,check,read,flows,lower,volume,identify_experiment,hashfile
from design import ORDERS,setup,static,dist
from matched import center
from queue_model import predict,Stalled
SEEDS=(17,41,73,107,137,173,199)
def shift(o,d):
    return o[0]+str((int(o[1])+d)%4)
def releases(n,o):
    # The same chip-level offsets are known under each possible order.
    rng=random.Random(96017+n)
    delta=[rng.randint(0,128) for _ in range(n)]
    R=[[a+delta[c] for c,a in enumerate(row)] for row in setup(n,o,'base')]
    z=min(map(min,R))
    return [[a-z for a in r] for r in R]
def estimate(arg):
    n,o=arg;R=releases(n,o)
    V=static(n,'table');M=center(n,o)
    check(set(M)==set(V) and all(R[b][c]==max(R[b][a] for a in V) for b,c in enumerate(M)),'not central')
    samples=[]
    for p in [V,M]:
        results=[]
        for seed in SEEDS:
            try:results.append(predict(n,R,p,'table',seed))
            except Stalled:results.append(None)
        samples.append(results)
    a,b=samples
    choices=dict(volume=list(V),matched=list(M))
    t=dict(n=n,order=o,route='table',phase='start_offsets')
    v1=decide(dict(task=t,ready=R,choices=choices,
            estimates=[dict(owners=V,cycles=a[:3]),dict(owners=M,cycles=b[:3])]))
    # Decide by uncensored completion first, then use paired median improvement.
    gain=[1-y/x for x,y in zip(a,b) if x is not None and y is not None]
    md=statistics.median(gain) if gain else None
    if a.count(None)!=b.count(None):
        pick='matched' if b.count(None)<a.count(None) else 'volume'
        reason='fewer_model_stalls'
    else:
        pick='matched' if md is not None and md>=0.01 else 'volume'
        reason='paired_median'
    return dict(n=n,order=o,ready=R,owners=choices,prior=v1['decision'],improved=pick,
        volume_samples=a,matched_samples=b,v1_votes=v1['votes'],v1_pairs=v1['pairs'],
        reason=reason,median_gain=md,seeds=SEEDS)
def configs(docs):
    mapping={(r['n'],r['order']):r for r in docs}
    tests=[]
    for n in (8,16):
        for actual in ORDERS:
            cases={}
            R=releases(n,actual)
            for d in (0,-1,1):
                expected=shift(actual,-d)
                decision=mapping[n,expected]
                for k in ('volume','matched','prior','improved'):
                    p=tuple(decision['owners'][decision.get(k,k)])
                    cases.setdefault(p,[]).append(f'{k}/{d}')
            check(len(cases)<=4,'too many simulated placements')
            for p,names in sorted(cases.items()):
                tests.append(dict(n=n,route='table',order=actual,phase='start_offsets',owners=list(p),
                    ready=R,policies=names,lower=lower(n,R),owner_lower=lower(n,R,p),
                    volume=list(volume(n,p,'table')),stop=max(map(max,R))+280*(n-1)*3+1024,flows=flows(n,R,p)))
    return tests
def folder():
    files=[Path(__file__),HERE.parent/'queue_model.py',HERE.parent/'guarded.py',HERE.parent/'recover.py']
    files+=[HERE.parent.parent/f for f in ('design.py','run_scale.py','scale_config.py','matched.py','summarize.py')]
    return HERE/'runs'/hashlib.sha256(''.join(map(hashfile,files)).encode()).hexdigest()[:14]
def main(jobs):
    dest=folder();dest.mkdir(exist_ok=True,parents=True);pre=dest/'frozen.json'
    with ProcessPoolExecutor(jobs) as pool:
        if pre.exists():docs=read(pre)
        else:
            docs=list(pool.map(estimate,[(n,o) for n in (8,16) for o in ORDERS]))
            save(pre,json.dumps(docs,indent=1,sort_keys=True))
        tests=configs(docs)
        save(dest/'tests.json',json.dumps(tests,indent=1,sort_keys=True))
        print('frozen',dest,'groups',len(docs),'cases',len(tests),flush=True)
        results=list(pool.map(identify_experiment,[(dest,s) for s in tests]))
        save(dest/'measured.json',json.dumps(results,sort_keys=True,indent=1))
        print('audited',len(results),'stalled',sum(v['status']=='incomplete' for v in results))
if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--jobs',type=int,default=5,choices=range(1,7))
    main(p.parse_args().jobs)
