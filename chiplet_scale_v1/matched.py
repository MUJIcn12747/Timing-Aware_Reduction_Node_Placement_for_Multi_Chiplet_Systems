"""Matched-hop control. Only simulate a central timing choice if missing."""
import argparse,json,hashlib
from concurrent.futures import ProcessPoolExecutor
from design import setup,select,flows,lower,volume,cols,ORDERS
from run_scale import HERE,hashfile,CFG,check,execute,plan,write

def center(n,order):
    w=cols(n)//2
    center_set=[y*w+x for y in (n//w//2-1,n//w//2) for x in (w//2-1,w//2)]
    R=setup(n,order,'base')
    p=tuple(max(center_set,key=lambda c:row[c]) for row in R)
    check(len(set(p))==4 and all(row[c]==max(row) for row,c in zip(R,p)),'center')
    return p
def additional(tests):
    out=[]
    for n in (8,16):
        for o in ORDERS:
            for route in ('xy','table'):
                p=center(n,o)
                R=setup(n,o,'base')
                check(set(p)==set(select(n,R,route)['volume']),'owner set')
                check(tuple(select(n,setup(n,o,'tail'),route)['latest'])==p,'tail')
                group=[s for s in tests if (s['n'],s['phase'],s['route'],s['order'])==(n,'base',route,o)]
                if not any(tuple(s['owners'])==p for s in group):
                    out.append(dict(group[0],owners=list(p),policies=['central_latest'],
                                    owner_lower=lower(n,R,p),volume=volume(n,p,route),flows=flows(n,R,p)))
    return out
def identify(extra=False):
    tests=plan()
    names=['design.py','run_scale.py','scale_config.py']
    if extra:
        tests=additional(tests)
        names.append('matched.py')
    meta=dict(tests=tests,source={k:hashfile(HERE/k) for k in names})
    return HERE/'runs'/hashlib.sha256(json.dumps(meta,sort_keys=True).encode()).hexdigest()[:14],meta
if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('--jobs',type=int,choices=range(1,7),default=2)
    args=parser.parse_args()
    root,meta=identify(True)
    root.mkdir(parents=True,exist_ok=True)
    if not (root/'plan.json').exists():write(root/'plan.json',meta)
    check(json.loads((root/'plan.json').read_text())==json.loads(json.dumps(meta)),'plan mismatch')
    print(root,len(meta['tests']),flush=True)
    with ProcessPoolExecutor(args.jobs) as pool:
        for tag,cycles,status in pool.map(execute,[(root,s) for s in meta['tests']]):
            print(tag,cycles,status,flush=True);check(cycles is not None,tag)
