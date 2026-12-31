from policy import plan_one, REPO
from concurrent.futures import ProcessPoolExecutor
from collections import Counter
import argparse, tempfile, json, time, sys
if __name__=="__main__":
    ap=argparse.ArgumentParser(description="Predict 80 XY placements without reading measured results.")
    ap.add_argument('--jobs',type=int,default=2,choices=range(1,7))
    args=ap.parse_args()
    target=REPO/'outputs'
    target.mkdir(exist_ok=True)
    out=tempfile.mkdtemp(dir=target,prefix='xy-plan-')
    print(out,flush=True)
    print("Plan:",out,file=sys.stderr,flush=True)
    with ProcessPoolExecutor(args.jobs) as pool:
        for m in ['direct','base','tail']:
            for n in (8,16):
                t=time.perf_counter()
                trials=[(n,d+str(i),m) for d in 'FR' for i in range(n if m=='direct' else 4)]
                plans=list(pool.map(plan_one,trials))
                with open(f'{out}/{m}{n}.json','x') as f:
                    json.dump(plans,f,indent=1)
                print(m,n,Counter(p['choice'] for p in plans),round(time.perf_counter()-t,2),file=sys.stderr,flush=True)
