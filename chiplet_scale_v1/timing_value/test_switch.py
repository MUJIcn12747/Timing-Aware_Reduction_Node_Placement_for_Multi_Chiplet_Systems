"""Freeze a rule on the three old route streams, then measure only new switches."""
from analyze import HERE,S,P,D,read,save,load,ORDERS,mean,gain
from pathlib import Path
import sys, json,resource
from concurrent.futures import ProcessPoolExecutor
sys.path.insert(0,str(D.parent))
from repeat import run_one,build,SEEDS,run_scale,hashfile,WRAPPER
from summarize import save as safe
NEW=(809,977)
def prepare():
    data=read(D,'measurements')
    _,meta,_=build()
    specs={(s['n'],s['order'],tuple(s['owners'])):s for s in meta['cases']}
    jobs=[];decisions=[]
    for n in (8,16):
        grid={(int(r['seed']),r['order'],tuple(map(int,r['owners'].split()))):
              int(r['cycles']) if r['cycles'] else None for r in data if int(r['n'])==n}
        options=sorted({p for _,_,p in grid})
        fixed=tuple(next(s['fixed'] for s in meta['plans'] if s['n']==n))
        for o in ORDERS:
            eligible=[p for p in options if all(grid[j,o,p] and grid[j,o,fixed] and
                grid[j,o,p]<=0.99*grid[j,o,fixed] for j in SEEDS)]
            pick=min(eligible,key=lambda p:mean(grid[j,o,p] for j in SEEDS)) if eligible else fixed
            decisions.append(dict(n=n,order=o,fixed=fixed,pick=pick,action='stay' if pick==fixed else 'switch'))
            if pick==fixed:continue
            for seed in NEW:
                for p in (fixed,pick):
                    jobs.append(dict(specs[n,o,p],table_seed=seed))
    assert len(jobs)==12
    return decisions,jobs
def main():
    resource.setrlimit(resource.RLIMIT_CORE,(0,0))
    decisions,jobs=prepare()
    print('Frozen:',[s for s in decisions if s['action']=='switch'],flush=True)
    dest=HERE/'validation'
    dest.mkdir(exist_ok=True)
    safe(dest/'plan.json',json.dumps(dict(jobs=jobs,decisions=decisions,driver=hashfile(Path(__file__)),
         wrapper=hashfile(WRAPPER),training=hashfile(D/'measurements.csv')),sort_keys=True,indent=1))
    for s in NEW:(dest/str(s)).mkdir(exist_ok=True)
    todo=[(dest/str(j['table_seed']),j) for j in jobs]
    with ProcessPoolExecutor(4) as pool:records=list(pool.map(run_one,todo))
    report=[]
    for i in range(0,len(jobs),2):
        s=jobs[i]
        b,t=records[i:i+2]
        x,y=b['cycles'],t['cycles']
        report.append(dict(n=s['n'],order=s['order'],seed=s['table_seed'],
             fixed=x,switch=y,saved=x-y if x and y else None,gain_pct=gain(x,y) if x and y else None,
             fixed_path=b['directory'],switch_path=t['directory']))
        print(s['n'],s['order'],s['table_seed'],x,y)
    save('new_seeds',report)
    for n in (8,16):
        valid=[r for r in report if r['n']==n and r['fixed'] and r['switch']]
        if valid:
            x,y=[mean(r[k] for r in valid) for k in ('fixed','switch')]
            print(n,len(valid),x,y,gain(x,y))
if __name__=='__main__':main()
