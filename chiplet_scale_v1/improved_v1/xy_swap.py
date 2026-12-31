"""Small XY-only local neighborhood. Predictions are saved before running any winner."""
from confirm import HERE,readiness,SEEDS,GUARD,read,save,hashfile,check,flows,lower,volume,root,identify_experiment
from policy import settings,candidates
from queue_model import predict
from itertools import combinations
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
import hashlib,json,argparse,csv,sys
from recover import target,getjobs
from summarize import audit
def tasks():
    return [t for t in settings() if t['route']=='xy']+[
        dict(n=n,order=o,route='xy',phase='jitter'+str(j),cohort='holdout')
        for n in (8,16) for j,o in enumerate(('F1','F3','R1','R2'),4)]
def folder():
    h=hashlib.sha256((hashfile(Path(__file__))+hashfile(HERE/'recover.py')+root()[0].name).encode()).hexdigest()
    return HERE/'xy'/h[:14]
def rank(t):
    n=t['n'];R=readiness(t);c=candidates(n,R,'xy',t['order'])
    baseline=c['volume'];m=c['matched']
    options={baseline,m}
    for a,b in combinations(range(4),2):
        tmp=list(baseline);tmp[a],tmp[b]=tmp[b],tmp[a];options.add(tuple(tmp))
    samples={p:predict(n,R,p,'xy') for p in sorted(options)}
    best=min(samples,key=lambda p:(samples[p],p))
    if samples[best]>(1-GUARD)*samples[baseline]:best=baseline
    return dict(task=t,ready=R,volume=baseline,matched=m,chosen=best,
                estimates=[dict(owners=p,cycles=val) for p,val in samples.items()])
def specs(doc):
    t=doc['task'];n=t['n'];R=doc['ready']
    for p in sorted({tuple(doc[k]) for k in ('volume','matched','chosen')}):
        labels=[k for k in ('volume','matched','chosen') if p==tuple(doc[k])]
        yield dict(n=n,route='xy',order=t['order'],phase=t['phase'],owners=list(p),ready=R,policies=labels,
                   lower=lower(n,R),owner_lower=lower(n,R,p),volume=list(volume(n,p,'xy')),
                   stop=max(map(max,R))+280*(n-1)*3+1024,flows=flows(n,R,p))
def key(s):
    return s['n'],s['phase'],s['order'],tuple(s['owners'])
def run_case(arg):
    s,existing=arg
    if existing is None:return identify_experiment((folder(),s))
    d=existing;old=read(d/'case.json');v=read(d/'result.json')
    check(all(s[k]==old[k] for k in ('ready','route','flows','owners','n')),'mismatch')
    audit(d,old,v)
    return dict(status='complete',directory=d.relative_to(HERE.parent).as_posix(),owners=s['owners'],
                lower=s['lower'],cycles=v['cycles'],hops=v['hops'],policies=s['policies'])
def main(jobs):
    d=folder();d.mkdir(parents=True,exist_ok=True)
    with ProcessPoolExecutor(jobs) as pool:
        docs=list(pool.map(rank,tasks()))
        save(d/'frozen.json',json.dumps(docs,sort_keys=True,indent=1))
        original={}
        for r in [HERE.parent/'runs'/'0b37ee7c314b37',HERE.parent/'runs'/'712683bdb1d09c',target()]:
            for p in r.glob('*/result.json'):
                case=read(p.parent/'case.json')
                if case['n']>4 and case['route']=='xy':
                    original[key(case)]=p.parent
        batch=[(s,original.get(key(s))) for doc in docs for s in specs(doc)]
        print('XY choices precommitted',d,len(docs),'fresh',sum(k is None for s,k in batch),flush=True)
        results=list(pool.map(run_case,batch))
        check(len(results)==len(batch),'incomplete')
        save(d/'results.json',json.dumps(results,sort_keys=True,indent=1))
        print('audited',len(results),'cases')
if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('--jobs',type=int,default=5,choices=range(1,8))
    main(parser.parse_args().jobs)
