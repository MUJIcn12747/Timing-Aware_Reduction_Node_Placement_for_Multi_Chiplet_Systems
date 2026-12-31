"""Run the direct study. No archived placements, profiles or timing lookups."""
import argparse
import csv
import json
import tempfile
import subprocess
from pathlib import Path
from concurrent.futures import ProcessPoolExecutor
from model import choose, case
from run_scale import GEM, CFG, verify, check, write

ROOT = Path(__file__).resolve().parents[2]
SEEDS = (307,401,503)

def plan(small=False):
    for n in ((4,8,16) if small else (8,16)):
        for route,seed in [('xy',0)]+[('table',s) for s in ((307,) if small else SEEDS)]:
            for d in ('F' if small else 'FR'):
                for k in range(1 if small else n):
                    order = d+str(k)
                    policies,span,threshold = choose(n,order,route)
                    for p in dict.fromkeys(policies.values()):
                        s = case(n,order,route,seed,p)
                        s.update(policies=[name for name,v in policies.items() if v==p],
                                 span=span,threshold=threshold)
                        yield s

def measure(args):
    root,s = args
    tag = '{}_{}_{}_{}_{}'.format(s['n'],s['route'],s['table_seed'],s['order'],s['policies'][0])
    out = root/tag
    out.mkdir()
    write(out/'case.json',s)
    row = dict(n=s['n'],route=s['route'],seed=s['table_seed'],order=s['order'],
               policies='+'.join(s['policies']),owners='-'.join(map(str,s['owners'])),
               span=s['span'],threshold=s['threshold'],status='ok',cycles='',tail='',local='',
               packets='',flits='',hops='',cross='',peak='',multi='',critical='',first='',idle='')
    try:
        with tempfile.TemporaryDirectory(prefix='direct-') as tmp:
            t = Path(tmp)
            cmd = ['build/NULL/gem5.opt','-d',tmp,'--debug-flags=RubyNetwork,GarnetSyntheticTraffic',
                   '--debug-file=trace.log',str(CFG),'--case-file',str(out/'case.json')]
            with (t/'simulation.log').open('xb') as log:
                r = subprocess.run(cmd,cwd=GEM,stdout=log,stderr=subprocess.STDOUT,timeout=240)
            log = (t/'simulation.log').read_text(errors='replace')
            check(r.returncode==0 and 'gem5 version 25.1.0.1' in log and
                  'Network Tester completed simCycles' in log,log[-1100:])
            result = verify(t,s,out)
            for k in ('cycles','tail','local','packets','flits','hops','cross','peak','multi'):
                row[k] = result[k]
            b = max(range(s['n']),key=lambda j:result['endpoints'][j]['last'])
            end = result['endpoints'][b]
            row.update(critical=b,first=end['first'],idle=end['idle'])
    except Exception as exc:
        row['status'] = 'incomplete' if str(exc)=='not drained' else 'error'
        (out/'error.txt').write_text(str(exc))
        print(tag,row['status'],str(exc)[-320:],flush=True)
    return row

def save(path,rows):
    with path.open('x',newline='') as f:
        wr = csv.DictWriter(f,fieldnames=list(rows[0]),lineterminator='\n')
        wr.writeheader()
        wr.writerows(rows)

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--plan',action='store_true')
    ap.add_argument('--smoke',action='store_true')
    ap.add_argument('--jobs',type=int,default=2,choices=range(1,7))
    args = ap.parse_args()
    tests = list(plan(args.smoke))
    print(len(tests),'unique gem5 simulations',flush=True)
    if args.plan:
        for s in tests[:3]:
            print({k:v for k,v in s.items() if k not in ('ready','flows')})
        return
    base = ROOT/'outputs'
    base.mkdir(exist_ok=True)
    root = Path(tempfile.mkdtemp(dir=base,prefix='direct-'))
    print(root,flush=True)
    rows = []
    with ProcessPoolExecutor(args.jobs) as pool:
        for i,row in enumerate(pool.map(measure,((root,s) for s in tests)),1):
            rows.append(row)
            if i<=12 or i%16==0:
                print(i,row['n'],row['route'],row['order'],row['policies'],row['cycles'],flush=True)
            if sum(x['status']=='error' for x in rows)>=4:
                raise RuntimeError('Multiple failed simulations. See error.txt.')
    save(root/'measurements.csv',rows)
    if any(r['status']=='error' for r in rows):
        raise RuntimeError('Check error.txt for failed cases')
    if not args.smoke:
        from analyze import summarize
        save(root/'summary.csv',summarize(rows))
    print(root,flush=True)

if __name__=='__main__':
    main()
