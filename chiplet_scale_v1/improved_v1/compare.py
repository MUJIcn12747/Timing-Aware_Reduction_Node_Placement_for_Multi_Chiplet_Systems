"""Reconstruct the final fixed-hop comparison from frozen decisions and gem5 records."""
from pathlib import Path
import csv,json
from statistics import mean
from collections import Counter,defaultdict
from recover import target,root,read,save,check,hashfile,HERE,plan,export
from confirm import directory
from xy_swap import folder
from guarded import decide
from design import ORDERS,setup
from policy import readiness
from summarize import audit
def key(t):
    return t['n'],t['phase'],t['order'],t['route']
def tally():
    primary=target()
    plans=read(root()[0]/'decisions.json')
    guarded=plan()[1]['picks']
    extra=read(directory()/'frozen.json')
    switches=read(folder()/'frozen.json')
    held=read(primary/'holdout_audit.json')+read(directory()/'results.json')+read(folder()/'results.json')
    selected=[];samples=[];bad=[];bank={}
    def ingest(path):
        d=HERE.parent/path
        s=read(d/'case.json')
        k=(*key(s),tuple(s['owners']))
        if k in bank:
            check(bank[k][0]==path,'Conflicting measurements');return
        if (d/'result.json').is_file():
            v=read(d/'result.json')
            audit(d,s,v)
            check(v['hops']==2*v['cross'],d)
        else:
            status=read(d/'status.json')
            check(status['status']=='incomplete' and any('Possible network deadlock' in a for a in status['failure']),path)
            bad.append(dict(n=s['n'],route=s['route'],phase=s['phase'],order=s['order'],
                scheduled=status['scheduled'],received_flits=status['received_trace'],last_arrival=status['last_receive'],
                simulator_warning=' '.join(status['failure']),directory=path))
            v=dict(cycles=None,hops=None)
        bank[k]=path,s,v
    for x in held:ingest(x['directory'])
    for x in plans:
        t=x['task']
        if t['cohort']=='existing' and t['route']=='table':
            old=read(primary/('eval_'+'_'.join(str(t[k]) for k in ['n','phase','route','order'])+'.json'))
            for z in old['actual']:ingest(z['source'])
    def add(x,winning,reason,yes=None,valid=None):
        t=x['task'];n,phase,order,route=key(t)
        R=readiness(t)
        check(R==x['ready'],'release table')
        c=x.get('choices',x)
        choices=dict(volume=c['volume'],matched=c['matched'],improved=winning)
        check(len({tuple(sorted(o)) for o in choices.values()})==1,'not central')
        opts={tuple(e['owners']):e['cycles'] for e in x['estimates']}
        row=dict(n=n,route=route,phase=phase,group='jitter' if phase.startswith('jitter') else phase,order=order,
          reason=reason,yes_votes=yes,valid_pairs=valid,candidate_count=len(opts))
        hs=set()
        for name,owners in choices.items():
            path,s,v=bank[(*key(t),tuple(owners))]
            check(s['ready']==R,'ready mismatch')
            row[name]=v['cycles'];row[name+'_owners']=' '.join(map(str,owners))
            row[name+'_source']=path
            if v['hops'] is not None:hs.add(v['hops'])
            row['lower']=s['lower']
        check(len(hs)==1 and row['improved'] is not None and row['matched'] is not None,'invalid')
        row['flit_hops']=next(iter(hs))
        row['paired']=int(row['volume'] is not None)
        row['saved_cycles']=row['volume']-row['improved'] if row['paired'] else None
        row['improved_vs_matched']=row['matched']-row['improved']
        selected.append(row)
        for p,v in opts.items():
            for i,cycles in enumerate(v if isinstance(v,list) else [v]):
                samples.append(dict(n=n,phase=phase,order=order,route=route,owners=' '.join(map(str,p)),sample=i,
                    cycles=cycles,status='stalled' if cycles is None else 'complete',chosen=int(p==tuple(winning))))
    for x in switches:
        estimates={tuple(e['owners']):e['cycles'] for e in x['estimates']}
        b=tuple(x['volume']);win=min(estimates,key=lambda p:(estimates[p],p))
        if estimates[win]>.99*estimates[b]:win=b
        check(win==tuple(x['chosen']),'XY choice mismatch')
        add(x,x['chosen'],'stay' if win==b else 'xy_switch')
    for x,p in [(x,p) for x,p in zip(plans,guarded) if x['task']['route']=='table']+[(u['record'],u['decision']) for u in extra]:
        check(p==decide(x),'TABLE choice mismatch')
        add(x,p['chosen'],p['reason'],p['votes'],p['pairs'])
    check(len(selected)==96,'incomplete groups')
    result=[];allmeas=[]
    def change(base,value):return 100*(1-value/base)
    for group in ['base','tail','jitter']:
        for n in [8,16]:
            for route in ['xy','table']:
                a=[z for z in selected if z['n']==n and z['route']==route and z['group']==group]
                check(sorted(z['order'] for z in a)==list(ORDERS),'incomplete')
                rows=[z for z in a if z['paired']]
                avg=lambda k:mean(r[k] for r in rows)
                def score(k):
                    return '/'.join(str(i) for i in (sum(r[k]<r['volume'] for r in rows),
                       sum(r[k]==r['volume'] for r in rows),sum(r[k]>r['volume'] for r in rows)))
                result.append(dict(group=group,n=n,route=route,paired=len(rows),baseline=avg('volume'),matched=avg('matched'),
                    improved=avg('improved'),matched_pct=change(avg('volume'),avg('matched')),
                    improved_pct=change(avg('volume'),avg('improved')),gain_over_matched_pct=change(avg('matched'),avg('improved')),
                    switch=sum(r['volume_owners']!=r['improved_owners'] for r in rows),
                    matched_wtl=score('matched'),improved_wtl=score('improved'),upper_pct=change(avg('volume'),avg('lower'))))
                allmeas.append(dict(group=group,n=n,route=route,
                   matched=mean(r['matched'] for r in a),improved=mean(r['improved'] for r in a),
                   gain_pct=change(mean(r['matched'] for r in a),mean(r['improved'] for r in a))))
    out=HERE/'results_v1'
    out.mkdir(exist_ok=True)
    for name,rows in [('summary',result),('decisions',selected),('predictions',samples),('warnings',bad),('vs_matched_all',allmeas)]:
        if rows:export(out,name,rows)
    info={'scenarios':len(selected),'paired':sum(r['paired'] for r in selected),'warnings':len(bad),
          'guard_model_stalls':sum(r['cycles'] is None for r in samples),'model_predictions':len(samples),
          'new_distinct_cases':len({d for d,_,_ in bank.values() if d.startswith('improved_v1/')}),
          'complete_new_cases':sum(d.startswith('improved_v1/') and v['cycles'] is not None for d,s,v in bank.values())}
    save(out/'audit.json',json.dumps(info,indent=1)+'\n')
    print(info)
    for r in result:print(r['group'],r['n'],r['route'],r['paired'],round(r['baseline'],3),round(r['matched_pct'],2),
            round(r['improved'],3),round(r['improved_pct'],2),r['improved_wtl'])
if __name__=='__main__':tally()
