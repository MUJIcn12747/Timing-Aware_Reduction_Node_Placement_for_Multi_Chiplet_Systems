"""Validate frozen rankings on existing cases and 16 unseen release-time schedules."""
from pathlib import Path
import sys,json,hashlib
from concurrent.futures import ProcessPoolExecutor
HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parent))
from run_scale import execute,hashfile,check
from summarize import save,read,audit
from design import flows,lower,volume
from freeze import root

def work(item):
    out,row,previous=item
    t=row['task'];n=t['n'];R=row['ready'];mode=t['route'];order=t['order']
    choices={**row['choices'],'queue':row['chosen']}
    stats=[]
    for p in sorted({tuple(p) for p in choices.values()}):
        labels=[k for k,v in choices.items() if tuple(v)==p]
        key=n,t['phase'],mode,order,p
        if t['cohort']=='existing':
            check(key in previous,key)
            d=HERE.parent/previous[key]
            spec=read(d/'case.json');v=read(d/'result.json')
            check(spec['ready']==R,'release mismatch')
            audit(d,spec,v)
        else:
            spec=dict(n=n,route=mode,order=order,phase=t['phase'],owners=list(p),ready=R,policies=labels,
                 lower=lower(n,R),owner_lower=lower(n,R,p),volume=volume(n,p,mode),
                 stop=max(map(max,R))+280*(n-1)*3+1024,flows=flows(n,R,p))
            tag,cycles,status=execute((out,spec))
            check(cycles is not None,status)
            dirs=[p for p in out.glob(tag+'*') if (p/'result.json').exists()]
            check(len(dirs)==1,'missing or duplicate case')
            d=dirs[0];v=read(d/'result.json');audit(d,spec,v)
        stats.append(dict(owners=list(p),policies=labels,cycles=v['cycles'],
            source=str(d.relative_to(HERE.parent).as_posix()),lower=spec['lower'],
            trace_sha256=v['raw_trace_sha256'],packets=v['packets']))
    return dict(task=t,choices=choices,estimates=row['estimates'],actual=stats)

def run_eval():
    folder,meta=root()
    frozen=folder/'decisions.json'
    check(frozen.exists(),'Run freeze.py to completion first')
    check(read(folder/'manifest.json')==meta,'different code')
    records=read(frozen)
    signature=dict(frozen=hashfile(frozen),driver=hashfile(Path(__file__)),
                   analyzer_source=hashfile(HERE.parent/'summarize.py'))
    out=HERE/'runs'/hashlib.sha256(json.dumps(signature,sort_keys=True).encode()).hexdigest()[:14]
    out.mkdir(exist_ok=True,parents=True)
    save(out/'experiment.json',json.dumps(signature,indent=1,sort_keys=True))
    prev={}
    for group in ('0b37ee7c314b37','712683bdb1d09c'):
        for f in (HERE.parent/'runs'/group).glob('*/case.json'):
            if not (f.parent/'result.json').exists():continue
            s=read(f);prev[s['n'],s['phase'],s['route'],s['order'],tuple(s['owners'])]=str(f.parent.relative_to(HERE.parent))
    # A worker sees the already frozen decisions. No feedback into the selector.
    with ProcessPoolExecutor(4) as pool:
        rows=[]
        for i,r in enumerate(pool.map(work,[(out,v,prev) for v in records]),1):
            save(out/('eval_'+'_'.join(str(r['task'][k]) for k in ('n','phase','route','order'))+'.json'),
                 json.dumps(r,indent=1,sort_keys=True)+'\n')
            rows.append(r)
            if i%10==0:print('Evaluated',i,'/',len(records),flush=True)
    save(out/'evaluation.json',json.dumps(rows,indent=1,sort_keys=True)+'\n')
    print('COMPLETE',out,flush=True)
    return out
if __name__=='__main__':run_eval()
