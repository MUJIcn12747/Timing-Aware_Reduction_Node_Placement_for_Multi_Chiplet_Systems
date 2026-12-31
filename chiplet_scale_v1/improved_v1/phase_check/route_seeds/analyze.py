"""Audit all independent route realizations, keep failures visible and compare with fixed placement."""
from repeat import (build, HERE, BASE, SEEDS, ORDERS, read, save, export, check, audit,
    run_scale, mean, shift, gzip, json, csv)
from collections import defaultdict
from pathlib import Path
from hashlib import sha256
POLICIES=('volume','matched','prior','improved','fixed','lookup')
def gain(b,t):return 100*(1-t/b)
def load_data():
    root,m,frozen=build()
    check((root/'frozen.json').read_text()==frozen,'freeze conflict')
    bank={}
    specs={(s['n'],s['order'],tuple(s['owners'])):s for s in m['cases']}
    plans={(r['n'],r['order']):r for r in m['plans']}
    rows=[];failed=[];samples=defaultdict(set)
    for v in read(root/'measured.json'):
        seed,n,o,p=v['seed'],v['n'],v['order'],tuple(v['owners'])
        check(seed in SEEDS and (n,o,p) in specs,'bad index')
        key=(n,seed,o,p)
        d=run_scale.HERE/v['directory']
        check(key not in bank and d.resolve().is_relative_to((root/str(seed)).resolve()),'duplicate/path')
        sp=read(d/'case.json')
        expected=dict(specs[n,o,p],table_seed=seed)
        if d.parent.name=='probe4x':expected['stop']*=4
        check(sp==expected,'case changed')
        with gzip.open(d/'simulation.log.gz','rt',errors='replace') as z:log=z.read()
        check('TABLE C rand seed = '+str(seed)+'\n' in log and 'gem5 version 25.1.0.1' in log,'wrong seed/version')
        bank[key]=v['cycles']
        info=dict(n=n,seed=seed,order=o,owners=' '.join(map(str,p)),cycles=v['cycles'],
                  lower=sp['lower'],status=v['status'],folder=d.relative_to(HERE).as_posix())
        if v['status']=='complete':
            r=read(d/'result.json')
            audit(d,sp,r)
            check(r['cycles']==v['cycles'] and r['hops']=={8:23520,16:62720}[n],'hop mismatch')
            samples[n,o,p].add(sha256(json.dumps(r['flit_load'],sort_keys=True).encode()).hexdigest())
            info.update(peak=r['peak'],last_block=max(range(4),key=lambda i:r['endpoints'][i]['last']))
        else:
            st=read(d/'status.json')
            check(st['status']=='incomplete' and v['cycles'] is None and st['received_trace']<980*(n-1),'incomplete')
            failed.append(dict(**info,received=st['received_trace'],expected=980*(n-1),
                last_received=st['last_receive'],limit=st['extended_limit'],
                diagnosis=' '.join(st['failure']) or 'did not drain within extended limit'))
            info.update(peak=None,last_block=None)
        rows.append(info)
    check(len(bank)==len(SEEDS)*80,'missing measurements')
    check(sum(map(len,samples.values()))==len(bank)-len(failed),'repeated loads with different seeds')
    return root,plans,bank,rows,failed
def summarize(plans,bank,rows):
    policies=[];overall=[];sweep=[];details=[];bounds=[];pairs=[];controls=[]
    for n in (8,16):
        units=[(s,o) for s in SEEDS for o in ORDERS]
        choices=sorted({p for k,_,_,p in bank if k==n})
        check(len(choices)==5,'placement set')
        def val(u,k,d=0):
            s,o=u
            return bank[n,s,o,tuple(plans[n,shift(o,-d)][k])]
        valid=[u for u in units if all(bank[(n,)+u+(p,)] is not None for p in choices)]
        for u in units:
            s,o=u
            details.append(dict(n=n,seed=s,order=o,common=int(u in valid),
                **{k:val(u,k) for k in POLICIES}))
            for k in POLICIES:
                for d in range(4):
                    plan=shift(o,-d)
                    policies.append(dict(n=n,seed=s,order=o,planned=plan,shift=d,policy=k,
                        owners=' '.join(map(str,plans[n,plan][k])),cycles=val(u,k,d)))
        for k in POLICIES:
            for b in ('volume','fixed'):
                complete=[u for u in units if val(u,k) and val(u,b)]
                a=[val(u,b) for u in complete];t=[val(u,k) for u in complete]
                pairs.append(dict(n=n,policy=k,compare=b,pairs=len(t),base=mean(a),cycles=mean(t),
                            gain=gain(mean(a),mean(t)),wins=sum(x<y for x,y in zip(t,a)),
                            losses=sum(x>y for x,y in zip(t,a)),ties=sum(x==y for x,y in zip(t,a))))
        for seed in ('all',*SEEDS):
            G=[u for u in units if seed=='all' or seed==u[0]]
            C=[u for u in valid if u in G]
            if not C:continue
            vt=mean(val(u,'volume') for u in C)
            ft=mean(val(u,'fixed') for u in C)
            opt=mean(min(bank[(n,)+u+(p,)] for p in choices) for u in C)
            lo=mean(next(r['lower'] for r in rows if (r['n'],r['seed'],r['order'])==(n,*u)) for u in C)
            check(lo<=opt<=vt,'inconsistent bound')
            bounds.append(dict(n=n,seed=seed,common=len(C),volume=vt,fixed=ft,best_of_five=opt,
                   physical_floor=lo,best_of_five_gain=gain(vt,opt),max_possible_gain=gain(vt,lo)))
            for k in POLICIES:
                t=[mean(val(u,k,d) for u in C) for d in range(4)]
                blind=mean(t);wrong=mean(t[1:])
                rate=lambda d:mean(int(val(u,k,d)!=None) for u in G)
                co=rate(0);cw=mean(rate(d) for d in (1,2,3))
                def crossing(ref):
                    if wrong==t[0]:return None
                    q=(ref-t[0])/(wrong-t[0])
                    return 100*q if 0<=q<=1 else None
                overall.append(dict(n=n,seed=seed,policy=k,common=len(C),eligible=len(G),
                    completed=sum(val(u,k)!=None for u in G),accurate=t[0],blind=blind,wrong=wrong,
                    gain_vs_volume=gain(vt,t[0]),gain_vs_fixed=gain(ft,t[0]),gain_vs_blind=gain(blind,t[0]),
                    cross_vs_volume=crossing(vt),cross_vs_fixed=crossing(ft),
                    gain_blind_vs_volume=gain(vt,blind),gain_wrong_vs_volume=gain(vt,wrong)))
                if seed!='all':continue
                for pct in range(101):
                    q=pct/100; x=t[0]*(1-q)+wrong*q
                    sweep.append(dict(n=n,policy=k,error_pct=pct,cycles=x,
                        vs_volume=gain(vt,x),vs_fixed=gain(ft,x),vs_blind=gain(blind,x),
                        all_completion_pct=100*(co*(1-q)+cw*q)))
                for omit in ORDERS:
                    subset=[u for u in C if u[1]!=omit]
                    if not subset:continue
                    x=mean(val(u,k) for u in subset)
                    controls.append(dict(n=n,policy=k,omit=omit,left=len(subset),
                        gain_vs_volume=gain(mean(val(u,'volume') for u in subset),x),
                        gain_vs_fixed=gain(mean(val(u,'fixed') for u in subset),x),
                        gain_vs_blind=gain(mean(val(u,k,d) for u in subset for d in range(4)),x)))
    return dict(policies=policies,summary=overall,sweep=sweep,by_case=details,bounds=bounds,
                pairwise=pairs,omit_order=controls)
if __name__=='__main__':
    root,plans,bank,rows,failed=load_data()
    output=summarize(plans,bank,rows)
    out=HERE/'analysis_v1'
    out.mkdir(exist_ok=True)
    for key,data in dict(measurements=rows,incomplete=failed,**output).items():
        if data:export(out,key,data)
    stats=dict(total=len(rows),completed=len(rows)-len(failed),incomplete=len(failed),
        policies=len(output['policies']),folder=root.name,distinct_loads_checked=True)
    save(out/'checks.json',json.dumps(stats,indent=1))
    print(stats)
    for r in output['summary']:
        if r['seed']=='all': print(r['n'],r['policy'],r['common'],r['completed'],*[round(r[k],3)
            for k in ('accurate','gain_vs_volume','gain_vs_fixed','gain_vs_blind')])
