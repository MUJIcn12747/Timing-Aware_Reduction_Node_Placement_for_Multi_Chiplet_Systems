"""Publish immutable predictions before new gem5 measurements."""
from pathlib import Path
import sys, json, argparse,hashlib,time
from concurrent.futures import ProcessPoolExecutor
HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parent))
from summarize import save,check
from run_scale import hashfile
from policy import settings,predict_task

def root():
    refs={s:hashfile(HERE/s) for s in ('policy.py','queue_model.py','freeze.py')}
    refs.update({'parent/'+s:hashfile(HERE.parent/s) for s in ('design.py','matched.py','run_scale.py','scale_config.py')})
    manifest=dict(files=refs,tasks=settings(),version='queue_shortlist_v1')
    key=hashlib.sha256(json.dumps(manifest,sort_keys=True).encode()).hexdigest()[:14]
    return HERE/'plans'/key,manifest
if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--jobs',default=6,type=int,choices=range(1,9));args=p.parse_args()
    folder,meta=root();folder.mkdir(exist_ok=True,parents=True)
    save(folder/'manifest.json',json.dumps(meta,sort_keys=True,indent=1))
    tests=settings();rows=[]
    with ProcessPoolExecutor(args.jobs) as pool:
        for i,(t,res) in enumerate(zip(tests,pool.map(predict_task,tests)),1):
            # Timings are performance diagnostics, excluded for reproducible content.
            elapsed=res.pop('elapsed_seconds')
            save(folder/('_'.join(str(t[k]) for k in ('n','phase','route','order'))+'.json'),
                    json.dumps(res,indent=1,sort_keys=True)+'\n')
            rows.append(res)
            if i%10==0:print(i,'/',len(tests),'seconds',round(elapsed,1),flush=True)
    save(folder/'decisions.json',json.dumps(rows,indent=1,sort_keys=True)+'\n')
    print('FROZEN',folder,len(rows),flush=True)
