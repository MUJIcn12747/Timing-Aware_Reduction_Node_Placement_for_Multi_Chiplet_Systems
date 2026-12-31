"""Prospective reruns, separate from the initial simulator random stream. No rebuild required."""
from pathlib import Path
import csv, json, sys, hashlib, argparse, gzip, contextlib, io, resource
from statistics import mean
from concurrent.futures import ProcessPoolExecutor, as_completed
HERE=Path(__file__).resolve().parent
BASE=HERE.parent
sys.path.insert(0,str(BASE))
from run import folder,ORDERS,read,save,check,hashfile,configs,shift
from opposite import tests
import run_scale, recover
from summarize import audit,export
SEEDS=(307,401,503)
WRAPPER=HERE/'seeded_config.py'
MODEL=run_scale.CFG
def build():
    frozen=read(folder()/'frozen.json')
    specs=configs(frozen)+tests()
    check(len(specs)==80,'incomplete initial matrix')
    with (BASE/'analysis_v1'/'measured.csv').open() as f:
        train={(int(r['n']),r['actual'],tuple(map(int,r['owners'].split()))):
               int(r['cycles']) if r['cycles'] else None for r in csv.DictReader(f)}
    check(len(train)==80,'training set')
    plans=[]
    for row in frozen:
        n,o=row['n'],row['order']
        candidates=sorted(p for k,j,p in train if k==n and j==o)
        valid=[j for j in ORDERS if all(train[n,j,p] for p in candidates)]
        check(len(candidates)==5 and len(valid)==7,'wrong candidates')
        fixed=min(candidates,key=lambda p:(mean(train[n,j,p] for j in valid),p))
        good=[p for p in candidates if train[n,o,p]]
        best=min(good,key=lambda p: (train[n,o,p],p))
        # Offline table. Stay fixed unless a measured candidate saves at least 1%.
        lookup=best if not train[n,o,fixed] or train[n,o,best]<=.99*train[n,o,fixed] else fixed
        choices={k:row['owners'][row.get(k,k)] for k in ('volume','matched','prior','improved')}
        plans.append(dict(n=n,order=o,**choices,fixed=list(fixed),lookup=list(lookup)))
    sources=[WRAPPER,Path(__file__),MODEL,Path(run_scale.__file__),Path(recover.__file__),
             folder()/'frozen.json',BASE/'analysis_v1'/'measured.csv',BASE/'opposite.py',
             run_scale.GEM/'src/mem/ruby/network/garnet/RoutingUnit.cc']
    meta=dict(seeds=list(SEEDS),plans=plans,source_hashes={p.name:hashfile(p) for p in sources},cases=specs)
    content=json.dumps(meta,sort_keys=True,indent=1)
    dest=HERE/'runs'/hashlib.sha256(content.encode()).hexdigest()[:14]
    return dest,meta,content
def run_one(job):
    root,s=job
    # These module attributes exist only in the worker process. No project files are edited.
    run_scale.CFG=WRAPPER
    recover.CFG=WRAPPER
    with contextlib.redirect_stdout(io.StringIO()):
        v=recover.identify_experiment((root,s))
    d=run_scale.HERE/v['directory']
    with gzip.open(d/'simulation.log.gz','rt',errors='replace') as stream:log=stream.read()
    check(('TABLE C rand seed = '+str(s['table_seed'])+'\n') in log,'seed check')
    return v
def main(jobs):
    resource.setrlimit(resource.RLIMIT_CORE,(0,0))
    root,m,content=build()
    root.mkdir(parents=True,exist_ok=True)
    save(root/'frozen.json',content)
    todo=[]
    for seed in SEEDS:
        target=root/str(seed);target.mkdir(exist_ok=True)
        for s in m['cases']:
            todo.append((target,dict(s,table_seed=seed)))
    # Interleave seeds for a given order, put the counterexample first.
    todo.sort(key=lambda x:(x[1]['order']!='F0',x[1]['order'],-x[1]['n'],x[1]['owners'],x[1]['table_seed']))
    print(root,len(todo),'jobs',jobs,flush=True)
    collected=[None]*len(todo)
    with ProcessPoolExecutor(jobs) as pool:
        futures={pool.submit(run_one,job):i for i,job in enumerate(todo)}
        for k,future in enumerate(as_completed(futures),1):
            i=futures[future]
            v=future.result()
            collected[i]=dict(v,order=todo[i][1]['order'],seed=todo[i][1]['table_seed'],n=todo[i][1]['n'])
            if k%20==0 or v['cycles'] is None:print(k,'/',len(todo),collected[i]['seed'],v['status'],flush=True)
    save(root/'measured.json',json.dumps(collected,sort_keys=True,indent=1))
    print('Verified',len(collected),'incomplete',sum(x['cycles'] is None for x in collected),flush=True)
if __name__=='__main__':
    p=argparse.ArgumentParser()
    p.add_argument('--jobs',type=int,default=5,choices=range(1,7))
    main(p.parse_args().jobs)
