"""Independent arithmetic checks and equal-order sensitivity from compact policy tables."""
import csv
from collections import defaultdict
from analyze import HERE,SEEDS,ORDERS,POLICIES,mean,check,export,gain
D=HERE/'analysis_v1'
def rows(file):
    with (D/(file+'.csv')).open() as f:return list(csv.DictReader(f))
summary={(int(r['n']),r['policy']):r for r in rows('summary') if r['seed']=='all'}
actual={(int(r['n']),int(r['seed']),r['order'],r['owners']):r['cycles'] for r in rows('measurements')}
lookup={};counts=defaultdict(set)
for r in rows('policies'):
    n=int(r['n']);s=int(r['seed']);o=r['order'];d=int(r['shift']);p=r['policy']
    check(r['cycles']==actual[n,s,o,r['owners']],'cycle mismatch')
    check(d==(int(o[1])-int(r['planned'][1]))%4 and r['planned'][0]==o[0],'wrong shift')
    lookup[n,s,o,p,d]=int(r['cycles']) if r['cycles'] else None
for (n,s,o,p),t in actual.items():
    if t:counts[n,s,o].add(p)
check(len(actual)==240 and len(lookup)==2*3*8*6*4,'missing rows')
out=[]
for n in (8,16):
    ok=[(s,o) for s in SEEDS for o in ORDERS if len(counts[n,s,o])==5]
    full=[o for o in ORDERS if all((s,o) in ok for s in SEEDS)]
    for weight in ('common','equal_order','complete_orders'):
        groups=([ok] if weight=='common' else [[(s,j) for s,j in ok if j==o]
                         for o in (full if weight=='complete_orders' else ORDERS) if any(j==o for _,j in ok)])
        if not groups:continue
        def time(p,ds=(0,)):
            return mean(mean(lookup[n,s,o,p,d] for s,o in g for d in ds) for g in groups)
        for p in POLICIES:
            f=time('fixed');v=time('volume');t=time(p);blind=time(p,range(4))
            if weight=='common':
                row=summary[n,p]
                for field,x in [('accurate',t),('gain_vs_blind',gain(blind,t)),('gain_vs_fixed',gain(f,t)),('gain_vs_volume',gain(v,t))]:
                    check(abs(float(row[field])-x)<1e-8,'wrong aggregate')
            out.append(dict(n=n,weight=weight,orders=' '.join(sorted({o for g in groups for s,o in g})),
                            n_pairs=sum(map(len,groups)),policy=p,mean=t,vs_vol=gain(v,t),
                            vs_fixed=gain(f,t),vs_random=gain(blind,t)))
export(D,'balance',out)
print('PASS',len(actual),'measurements',len(lookup),'policy queries',len(out),'aggregates')
