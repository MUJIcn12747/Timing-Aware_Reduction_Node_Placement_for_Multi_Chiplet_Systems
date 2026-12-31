"""Two central placements, same physical owner set and hop budget.
The late-release test uses only prepared readiness. Otherwise require
a majority of paired predictions to beat baseline by at least 1 percent.
"""
from pathlib import Path
import sys,json,hashlib
HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parent))
from design import COUNT,select,flows,dist
from summarize import read,save,check
from run_scale import hashfile
from freeze import root

def decide(record):
    t=record['task']; R=record['ready'];n=t['n']; owners=record['choices']
    v,m=owners['volume'],owners['matched']
    check(set(v)==set(m),'mismatched owners')
    def hops(p):
        return sum(f['count']*dist(n,f['src'],f['dst']) for f in flows(n,R,p))
    check(hops(v)==hops(m),'mismatched hop count')
    samples={tuple(e['owners']):e['cycles'] for e in record['estimates']}
    base=samples[tuple(v)];other=samples[tuple(m)]
    pairs=[(a,b) for a,b in zip(base,other) if a is not None and b is not None]
    wins=sum(b<=a*.99 for a,b in pairs)
    # Only explicitly prefer latest when a distinct straggler at every large
    # block can be kept local and the total span exceeds the service of N-2 streams.
    stress=all(R[j][m[j]]==max(R[j]) and R[j].count(max(R[j]))==1
        and max(R[j])-min(R[j])>(n-2)*COUNT[j]*5 for j in (2,3))
    switch=stress or wins>len(base)//2
    reason='release_gap' if stress else ('majority' if switch else 'stay')
    return dict(task=t,decision='matched' if switch else 'volume',chosen=m if switch else v,
                reason=reason,votes=wins,pairs=len(pairs),trials=len(base),flit_hops=5*hops(m))
def plan():
    source=root()[0]/'decisions.json'
    result=dict(inputs=hashfile(source),algorithm=hashfile(Path(__file__)),picks=[decide(x) for x in read(source)])
    target=source.parent/('guarded_'+result['algorithm'][:10]+'.json')
    save(target,json.dumps(result,indent=1,sort_keys=True)+'\n')
    return target,result
if __name__=='__main__':
    target,result=plan()
    from collections import Counter
    print(target,Counter(x['reason'] for x in result['picks']))
