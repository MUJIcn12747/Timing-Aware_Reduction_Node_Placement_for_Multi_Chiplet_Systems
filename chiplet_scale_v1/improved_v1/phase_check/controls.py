"""Reuse existing measurements. Compare matched hint quality with phase-blind placement."""
from audit_phase import OUT,ORDERS,export,mean,gain,check
import csv
def rows(name):
    with (OUT/(name+'.csv')).open() as f:return list(csv.DictReader(f))
fixed=rows('measured')
dec=rows('policies')
T={(int(x['n']),x['actual'],x['owners']):int(x['cycles']) if x['cycles'] else None for x in fixed}
H={(int(x['n']),x['actual'],x['policy'],int(x['shift'])):int(x['cycles']) if x['cycles'] else None for x in dec}
orderwise=[];summary=[];comp=[]
for n in (8,16):
    O=[o for o in ORDERS if all(t is not None for (k,j,p),t in T.items() if n==k and o==j)]
    P=sorted(set(p for (k,j,p) in T if k==n))
    assert len(P)==5 and len(O)==7
    for p in P:
        comp.append(dict(n=n,owners=p,mean7=mean(T[n,o,p] for o in O),
            completed8=sum(T[n,o,p] is not None for o in ORDERS)))
    best=min(P,key=lambda p:mean(T[n,o,p] for o in O))
    for o in O:
        chosen=min(P,key=lambda p:(mean(T[n,j,p] for j in O if j!=o),p))
        orderwise.append(dict(n=n,order=o,train6_choice=chosen,train6_cycles=T[n,o,chosen],
            best_fixed_7=best,best_fixed_cycles=T[n,o,best],
            prior=H[n,o,'prior',0],prior_blind=mean(H[n,o,'prior',d] for d in range(4)),
            improved=H[n,o,'improved',0],improved_blind=mean(H[n,o,'improved',d] for d in range(4))))
    for k in ('prior','improved'):
        m=lambda key:mean(x[key] for x in orderwise if x['n']==n)
        t=m(k);u=m(k+'_blind');b=m('best_fixed_cycles');z=m('train6_cycles')
        summary.append(dict(n=n,policy=k,accurate=t,blind=u,better_than_random_pct=gain(u,t),
            best_fixed_7=b,better_than_best_fixed_pct=gain(b,t),
            train6=z,better_than_heldout_fixed_pct=gain(z,t)))
        print(summary[-1])
export(OUT,'control_by_order',orderwise);export(OUT,'control_summary',summary);export(OUT,'five_fixed',comp)
