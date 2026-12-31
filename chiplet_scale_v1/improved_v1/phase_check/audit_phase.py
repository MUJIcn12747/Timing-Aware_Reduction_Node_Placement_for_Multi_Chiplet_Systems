"""Audit gem5 captures, replay frozen choices under four phase shifts, report two denominators."""
from opposite import dest,tests
from run import HERE,ORDERS,read,save,check,folder,shift,configs,releases,decide,statistics,SEEDS
from summarize import audit,export
from statistics import mean
import json
POLICIES=('volume','matched','prior','improved')
OUT=HERE/'analysis_v1'
def gain(b,t):return 100*(b-t)/b
def validate():
    frozen=read(folder()/'frozen.json')
    plans={(r['n'],r['order']):r for r in frozen}
    check(len(plans)==16,'plans')
    for (n,o),f in plans.items():
        check(f['ready']==releases(n,o) and tuple(f['seeds'])==SEEDS,'bad release')
        a,b=f['volume_samples'],f['matched_samples']
        old=decide(dict(task=dict(n=n,order=o,route='table',phase='start_offsets'),ready=f['ready'],
            choices=f['owners'],estimates=[dict(owners=f['owners'][k],cycles=v[:3]) for k,v in [('volume',a),('matched',b)]]))
        check(old['decision']==f['prior'],'prior')
        g=[1-y/x for x,y in zip(a,b) if x and y]
        pick=(b.count(None)<a.count(None) if b.count(None)!=a.count(None) else bool(g) and statistics.median(g)>=.01)
        check(pick==(f['improved']=='matched'),'new')
    records=[];bank={};warn=[]
    for base,proposed in [(folder(),configs(frozen)),(dest(),tests())]:
        specs=read(base/'tests.json');observed=read(base/'measured.json')
        check(specs==proposed and len(specs)==len(observed),'manifest')
        for s,v in zip(specs,observed):
            n=s['n'];o=s['order'];p=tuple(s['owners'])
            directory=HERE.parent.parent/v['directory']
            check(directory.resolve().is_relative_to(base.resolve()),str(directory))
            real=read(directory/'case.json')
            check(all(s[k]==real[k] for k in s if k!='stop') and v['owners']==list(p),'spec')
            record=dict(n=n,actual=o,owners=' '.join(map(str,p)),cycles=v['cycles'],
                        state=v['status'],source=directory.relative_to(HERE).as_posix())
            if v['status']=='complete':
                measured=read(directory/'result.json')
                audit(directory,real,measured)
                check(v['cycles']==measured['cycles'] and measured['hops']=={8:23520,16:62720}[n],'mismatch')
            else:
                st=read(directory/'status.json')
                check(st['status']=='incomplete' and st['received_trace']<980*(n-1) and v['cycles'] is None,'failure')
                warn.append(dict(**record,original_stop=st['original_limit'],extended_stop=st['extended_limit'],
                     received=st['received_trace'],expected=980*(n-1),last_rx=st['last_receive'],
                     note=' '.join(st.get('failure',[])) or 'did not drain within extended limit'))
            records.append(record)
            check((n,o,p) not in bank,'duplicate')
            bank[n,o,p]=record
    check(len(bank)==80,'missing run')
    return plans,bank,records,warn

def report():
    plans,bank,records,warn=validate()
    OUT.mkdir(exist_ok=True)
    lookup={};detail=[];correct=[];scans=[];bounds=[];ab=[];loo=[]
    for n in [8,16]:
        for o in ORDERS:
            for d in range(4):
                plan=plans[n,shift(o,-d)]
                for strategy in POLICIES:
                    owner=tuple(plan['owners'][plan.get(strategy,strategy)])
                    v=bank[n,o,owner]
                    lookup[n,o,d,strategy]=v['cycles']
                    detail.append(dict(n=n,actual=o,planned=plan['order'],shift=d,policy=strategy,
                             owners=v['owners'],cycles=v['cycles'],source=v['source']))
        def paired(group):
            return [o for o in ORDERS if all(lookup[n,o,d,k]!=None for d in group for k in POLICIES)]
        for o in ORDERS:
            a=plans[n,o];r={k:lookup[n,o,0,k] for k in POLICIES}
            correct.append(dict(n=n,order=o,**r,prior_pick=a['prior'],new_pick=a['improved'],reason=a['reason'],
                   vol_stalls=a['volume_samples'].count(None),matched_stalls=a['matched_samples'].count(None),
                   predicted_median_pct=a['median_gain']*100 if a['median_gain'] is not None else None,
                   saved_vs_prior=r['prior']-r['improved']))
        for k in POLICIES:
            sub=paired([0])
            x=mean(lookup[n,o,0,k] for o in sub)
            B=mean(lookup[n,o,0,'volume'] for o in sub)
            ab.append(dict(n=n,policy=k,pairs=len(sub),baseline=B,cycles=x,gain_pct=gain(B,x),
                completed=sum(lookup[n,o,0,k]!=None for o in ORDERS)))
            valid=paired(range(4))
            cnt=len(valid)
            B=mean(lookup[n,o,0,'volume'] for o in valid)
            times=[mean(lookup[n,o,d,k] for o in valid) for d in range(4)]
            wrong=mean(times[1:]);theta=None
            if times[0]!=wrong:
                q=(B-times[0])/(wrong-times[0])
                if 0<=q<=1:theta=100*q
            bounds.append(dict(n=n,policy=k,orders=' '.join(valid),pairs=cnt,baseline=B,t0=times[0],
                t1=times[1],t2=times[2],t3=times[3],wrong=wrong,start_pct=gain(B,times[0]),
                end_pct=gain(B,wrong),cross_pct=theta))
            for q in range(101):
                t=times[0]+q/100*(wrong-times[0])
                comp=sum((1-q/100 if d==0 else q/300) for o in ORDERS
                         for d in range(4) if lookup[n,o,d,k]!=None)/8
                scans.append(dict(n=n,policy=k,error_pct=q,common_cycles=t,common_gain_pct=gain(B,t),
                            all8_completion_pct=round(comp*100,7)))
            for drop in valid:
                subs=[o for o in valid if o!=drop]
                b=mean(lookup[n,o,0,'volume'] for o in subs)
                c=mean(lookup[n,o,0,k] for o in subs)
                w=mean(lookup[n,o,d,k] for o in subs for d in (1,2,3))
                loo.append(dict(n=n,policy=k,omitted=drop,gain0_pct=gain(b,c),gain100_pct=gain(b,w),
                    cross_pct=100*(b-c)/(w-c) if w!=c and 0<=(b-c)/(w-c)<=1 else None))
    for name,rows in [('measured',records),('incomplete',warn),('policies',detail),('correct',correct),
                      ('perfect',ab),('break_even',bounds),('sweep',scans),('sensitivity',loo)]:
        export(OUT,name,rows)
    summary=dict(combinations=len(records),finished=len(records)-len(warn),incomplete=len(warn),
                 total_policy_lookups=len(detail),frozen_sha=__import__('hashlib').sha256((folder()/'frozen.json').read_bytes()).hexdigest())
    save(OUT/'checks.json',json.dumps(summary,indent=2))
    print(summary)
    for row in bounds:print(row)
if __name__=='__main__':report()
