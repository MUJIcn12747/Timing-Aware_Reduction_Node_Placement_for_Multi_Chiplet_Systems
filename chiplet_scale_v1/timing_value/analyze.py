"""Recompute the timing headroom on previously captured Garnet runs. No writes to inputs."""
from pathlib import Path
import csv, io, json, sys
from statistics import mean
from collections import defaultdict
HERE=Path(__file__).resolve().parent
S=HERE.parent
sys.path.insert(0,str(S))
from design import setup, lower, ORDERS
P=S/'improved_v1/phase_check'
D=P/'route_seeds/analysis_v1'
def read(folder,name):
    with (folder/(name+'.csv')).open() as f:return list(csv.DictReader(f))
def save(name,rows):
    output=io.StringIO(newline='')
    w=csv.DictWriter(output,list(rows[0]),lineterminator='\n')
    w.writeheader();w.writerows(rows)
    data=output.getvalue().encode()
    path=HERE/(name+'.csv')
    if path.exists():
        assert path.read_bytes()==data,path
    else:
        with path.open('xb') as f:f.write(data)
def gain(b,t):return 100*(1-t/b)
def load(path):return json.loads(path.read_text())
def fmt(x):return round(x,5)
def summarize():
    obs=read(D,'measurements')
    bycase=read(D,'by_case')
    checks=load(D/'checks.json')
    assert len(obs)==checks['total']==240
    m={(int(r['n']),int(r['seed']),r['order'],r['owners']):int(r['cycles']) if r['cycles'] else None for r in obs}
    assert len(m)==240 and sum(t is None for t in m.values())==7
    train={(int(r['n']),r['actual'],r['owners']):int(r['cycles']) if r['cycles'] else None for r in read(P/'analysis_v1','measured')}
    assert len(train)==80
    details=[];out=[];cross=[];receivers=[];sim=[]
    for n in (8,16):
        pl=sorted({p for k,s,o,p in m if k==n})
        assert len(pl)==5
        seeds=[307,401,503]
        v={(s,o,p):x for (k,s,o,p),x in m.items() if k==n}
        valid=[(s,o) for s in seeds for o in ORDERS if all(v[s,o,p] is not None for p in pl)]
        assert set(valid)=={(int(r['seed']),r['order']) for r in bycase if int(r['n'])==n and r['common']=='1'}
        first=[o for o in ORDERS if all(train[n,o,p] for p in pl)]
        frozen=min(pl,key=lambda p:mean(train[n,o,p] for o in first))
        assert all(int(r['fixed'])==v[int(r['seed']),r['order'],frozen] for r in bycase if int(r['n'])==n and r['common']=='1')
        average=lambda p:mean(v[s,o,p] for s,o in valid)
        post=min(pl,key=average)
        for o in ORDERS:
            block=[s for s,z in valid if z==o]
            assert block
            key=lambda p:mean(v[s,o,p] for s in block)
            p=min(pl,key=key)
            fastest={s:min(pl,key=lambda q:v[s,o,q]) for s in block}
            details.append(dict(n=n,order=o,observations=len(block),fixed=frozen,fixed_time=average_for_order(v,block,o,frozen),
                hindsight_by_order=p,by_order_time=key(p),knowing_seed=mean(v[s,o,q] for s,q in fastest.items()),
                winners=' | '.join(f'{s}={q}' for s,q in fastest.items())))
        for s,o in valid:
            # Hold out the route sequence. Use only training completions for the same order.
            # Require a challenger to win by >=1% over the frozen reference in EACH training sequence.
            trials=[j for j in seeds if j!=s]
            def eligible(p):
                return all(v[j,o,p] and v[j,o,frozen] and v[j,o,p]<=0.99*v[j,o,frozen] for j in trials)
            safe=[p for p in pl if eligible(p)]
            policy=min(safe,key=lambda p:mean(v[j,o,p] for j in trials)) if safe else frozen
            cross.append(dict(n=n,seed=s,order=o,reference=frozen,choice=policy,switched=int(policy!=frozen),
                              fixed=v[s,o,frozen],observed=v[s,o,policy],saved=v[s,o,frozen]-v[s,o,policy]))
        for r in obs:
            if int(r['n'])!=n or (int(r['seed']),r['order']) not in valid or r['owners']!=frozen:continue
            path=D.parent/r['folder']
            q=load(path/'result.json')
            case=load(path/'case.json')
            assert case['lower']==lower(n,case['ready'])==int(r['lower'])
            for b in (2,3):
                ep=q['endpoints'][b]
                work=(n-1)*280
                interval=ep['last']-ep['first']+1
                assert work+ep['idle']==interval
                receivers.append(dict(n=n,order=r['order'],seed=r['seed'],block=b,first=ep['first'],last=ep['last'],
                    idle=ep['idle'],service=work,busy=work/interval,lower=case['lower']))
        for label,subset in [('common',valid),('all_three',[(s,o) for s,o in valid if all((j,o) in valid for j in seeds)])]:
            mean_time=lambda p:mean(v[s,o,p] for s,o in subset)
            f=mean_time(frozen)
            static=min(map(mean_time,pl))
            by_order=mean(min(mean(v[j,o,p] for j,z in subset if z==o) for p in pl) for s,o in subset)
            oracle=mean(min(v[s,o,p] for p in pl) for s,o in subset)
            assert oracle<=by_order<=static+1e-7 and static<=f+1e-7
            subset_receivers=[r for r in receivers if r['n']==n and (int(r['seed']),r['order']) in subset]
            lo=mean(r['lower'] for r in subset_receivers)
            busy=mean(r['busy'] for r in subset_receivers)
            cf=[r for r in cross if r['n']==n and (r['seed'],r['order']) in subset]
            cv=mean(r['observed'] for r in cf)
            out.append(dict(n=n,cohort=label,pairs=len(subset),fixed=f,posthoc_static=static,posthoc_order=by_order,
                oracle=oracle,physical_lower=lo,busy_pct=busy*100,vs_frozen_order_pct=gain(f,by_order),
                vs_posthoc_static_order_pct=gain(static,by_order),vs_frozen_oracle_pct=gain(f,oracle),
                vs_frozen_physical_pct=gain(f,lo),cv_cycles=cv,cv_net_saved=sum(r['saved'] for r in cf),
                cv_switches=sum(r['switched'] for r in cf),cv_gain_pct=gain(f,cv)))
        print(n,'first',frozen,'post hoc',post)
        for i in out[-2:]:print({k:(fmt(x) if type(x)==float else x) for k,x in i.items()})
    for n in (4,8,16):
        R=setup(n,'F0','base')
        for b in [2,3]:
            a=sorted(R[b])
            assert a[-1]==816 and a[0]==72
            # Isolated, continuously available source streams with zero network flight.
            # Removing each possible owner's release leaves N-1 remote streams.
            def finish(o):
                t=-1
                for r in sorted(x for j,x in enumerate(R[b]) if j!=o):
                    t=max(t+1,r)+280-1
                return max(t,R[b][o])
            times=[finish(j) for j in range(n)]
            sim.append(dict(n=n,block=b,release=' '.join(map(str,a)),remaining_latest=a.count(a[-1])-1,
                service=280*(n-1),threshold=(n-2)*280,span=a[-1]-a[0],endpoint_best=min(times),
                endpoint_worst=max(times),spread=max(times)-min(times),
                last_owner=finish(R[b].index(max(a))),first_owner=finish(R[b].index(min(a)))))
    print(*sim[::2],sep='\n')
    for name,rows in [('summary',out),('by_order',details),('heldout',cross),('receivers',receivers),('endpoint_only',sim)]:save(name,rows)
def average_for_order(v,block,o,p):
    return mean(v[s,o,p] for s in block)
if __name__=='__main__':summarize()
