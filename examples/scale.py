"""Run one N-block, N-chiplet assignment without archived performance data."""
import argparse
import json
import os
from pathlib import Path
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT/'chiplet_scale_v1/direct'))
from model import counts, choose, case, cols

def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('mode',choices=('plan','gem5'),nargs='?',default='plan')
    ap.add_argument('--chips',type=int,choices=(4,8,16),default=8)
    ap.add_argument('--route',choices=('xy','table'),default='xy')
    ap.add_argument('--seed',type=int,default=307)
    ap.add_argument('--order',default='F0')
    ap.add_argument('--policy',choices=('volume','latest','gated'),default='gated')
    ap.add_argument('--output',type=Path,default=ROOT/'outputs')
    ap.add_argument('--gem5',type=Path,default=Path(os.getenv('GEM5_ROOT','~/gem5')))
    a = ap.parse_args()
    n = a.chips
    if a.order not in {d+str(k) for d in 'FR' for k in range(n)}:
        ap.error(f'--order must be F0..F{n-1} or R0..R{n-1}')
    if not 0 < a.seed < 2**32:
        ap.error('TABLE seed must be in [1, 2^32-1]')
    seed = a.seed if a.route=='table' else 0
    choices,span,threshold = choose(n,a.order,a.route)
    p = choices[a.policy]
    spec = case(n,a.order,a.route,seed,p)
    spec.update(span=span,threshold=threshold,policies=[k for k,v in choices.items() if v==p])
    report = dict(chips=n,blocks=n,mesh=[4*n//cols(n),cols(n)],order=a.order,route=a.route,
                  seed=seed,policy=a.policy,owners=p,span=span,threshold=threshold,
                  gated_selects='latest' if span>threshold else 'volume' if n!=4 else '2301',
                  packets_per_block=counts(n),flows=len(spec['flows']),packets=196*(n-1))
    print(json.dumps(report,indent=2),flush=True)
    if a.mode=='gem5':
        os.environ['GEM5_ROOT'] = str(a.gem5.expanduser().resolve())
        from study import measure,save
        parent = a.output.expanduser().resolve()
        parent.mkdir(exist_ok=True,parents=True)
        root = Path(tempfile.mkdtemp(prefix='one-direct-',dir=parent))
        print('Output:',root,flush=True)
        result = measure((root,spec))
        save(root/'measurements.csv',[result])
        if result['status']!='ok':
            raise SystemExit('No verified completion. See error.txt in the case folder.')
        print('Batch cycles:',result['cycles'])

if __name__=='__main__':
    main()
