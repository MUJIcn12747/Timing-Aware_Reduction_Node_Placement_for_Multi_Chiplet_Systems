"""Audit compressed packets, then bound the unmeasured per-order optima."""
from collections import Counter,defaultdict
from statistics import mean
from pathlib import Path
import csv, gzip, io, json, hashlib, argparse
from design import COUNT, ORDERS, dist, chip, cols, select
from run_scale import HERE, label, check, hashfile
from matched import center,identify

def read(p):return json.loads(p.read_text(encoding='utf8'))
def save(p,v):
    data=v.encode('utf8')
    try:
        with p.open('xb') as f:f.write(data)
    except FileExistsError:
        check(p.read_bytes()==data,'Conflict, original preserved: '+str(p))
def export(root,name,rows):
    f=io.StringIO(newline='')
    w=csv.DictWriter(f,list(rows[0]),lineterminator='\n')
    w.writeheader();w.writerows(rows);save(root/(name+'.csv'),f.getvalue())
def audit(d,s,v):
    for k,h in v['hashes'].items():check(hashfile(d/k)==h,d/k)
    expected={(f['src'],f['dst']):f for f in s['flows']}
    n=s['n'];links=Counter();counts=Counter();packets=set();ends=defaultdict(list)
    with gzip.open(d/'packets.csv.gz','rt') as f:
        for r in csv.DictReader(f):
            a,b,idx,pid=map(int,(r['src'],r['dst'],r['block'],r['pid']))
            path=list(map(int,r['route'].split('-')))
            t=[int(r['t'+str(i)]) for i in range(5)]
            check((a,b,pid) not in packets and expected[a,b]['block']==idx,d)
            packets.add((a,b,pid));counts[a,b]+=1
            check(t==sorted(t) and t[0]>=int(r['ready'])==expected[a,b]['start'],d)
            check(path[0]==a and path[-1]==b and len(path)==dist(n,a,b)+1,d)
            for u,w in zip(path,path[1:]):
                check(dist(n,u,w)==1,d);links[u,w]+=5
            ends[idx].extend(t)
    check(counts==Counter({k:f['count'] for k,f in expected.items()}),d)
    check(len(packets)==v['packets']==(n-1)*196,d)
    check({f'{a}-{b}':k for (a,b),k in links.items()}==v['flit_load'],d)
    check(sum(links.values())==v['hops']==2*v['cross'],d)
    check(v['cross']==sum(q for (a,b),q in links.items() if chip(n,a)!=chip(n,b)),d)
    for idx,t in ends.items():
        check(len(set(t))==len(t)==(n-1)*COUNT[idx]*5,d)
        check(v['endpoints'][idx]==dict(first=min(t),last=max(t),idle=max(t)-min(t)+1-len(t)),d)
    check(max(max(t) for t in ends.values())==v['tail'],d)
    check(v['cycles']==max(v['tail'],max(map(max,s['ready'])))>=s['owner_lower']>=s['lower'],d)
def gain(b,t):return 100*(b-t)/b
def load(audited=True):
    groups=defaultdict(dict); records=[];ids=[]
    for extra in (False,True):
        root,meta=identify(extra)
        ids.append(root.name)
        tests=read(root/'plan.json')
        check(tests==json.loads(json.dumps(meta)),root)
        for s in tests['tests']:
            results=sorted(root.glob(label(s)+'*/result.json'))
            results=[p for p in results if read(p.parent/'case.json')==s]
            check(len(results)==1,('missing or duplicate',label(s)))
            d=results[0].parent
            v=read(results[0])
            if audited:audit(d,s,v)
            key=n,phase,mode,o=s['n'],s['phase'],s['route'],s['order']
            p=tuple(s['owners'])
            check(p not in groups[key],key)
            groups[key][p]=v
            records.append(dict(n=n,phase=phase,route=mode,order=o,owners=' '.join(map(str,p)),
             policies=' '.join(s['policies']+(['matched'] if n>4 and p==center(n,o) and 'central_latest' not in s['policies'] else [])),
             lower=s['lower'],owner_lower=s['owner_lower'],cycles=v['cycles'],tail=v['tail'],local=v['local'],
             packets=v['packets'],flits=v['flits'],hops=v['hops'],cross=v['cross'],peak=v['peak'],multiroute_pairs=v['multi'],
             raw_bytes=v['raw_bytes'],source=d.relative_to(HERE).as_posix()))
    return ids,groups,records
def analyze():
    ids,g,records=load()
    savepath=HERE/'analysis'/('_'.join(ids));savepath.mkdir(exist_ok=True,parents=True)
    for rt,vals in [('xy',(1294,1076)),('table',(1293,979))]:
        check(tuple(g[4,'base',rt,'F0'][p]['cycles'] for p in [(0,1,2,3),(1,2,3,0)])==vals,rt)
    fields=['rotation','volume','latest','matched','gated']
    paired=[];stats=[];bounds=[]
    for n in [8,16]:
        for phase in ['base','tail']:
            for mode in ('xy','table'):
                rows=[]
                for order in ORDERS:
                    key=(n,phase,mode,order)
                    from design import setup,lower
                    R=setup(n,order,phase);pol=select(n,R,mode)
                    pol['matched']=center(n,order)
                    check(set(pol.values())==set(g[key]),key)
                    run={k:g[key][a] for k,a in pol.items()}
                    check(all(run['matched'][f]==run['volume'][f] for f in ('hops','cross')),key)
                    row=dict(n=n,phase=phase,route=mode,order=order,measured=len(g[key]),
                        lb=lower(n,R),best=min(r['cycles'] for r in run.values()))
                    for k in fields:
                        row[k]=run[k]['cycles']
                        row[k+'_tail']=run[k]['tail']
                        row[k+'_hops']=run[k]['hops']
                        row[k+'_owner']=' '.join(map(str,pol[k]))
                    paired.append(row);rows.append(row)
                avg=lambda f:mean(x[f] for x in rows)
                b=avg('volume')
                for field in fields:
                    stats.append(dict(n=n,phase=phase,route=mode,strategy=field,
                        cycles=avg(field),gain_pct=gain(b,avg(field)),remote_tail=avg(field+'_tail'),
                        mean_hops=avg(field+'_hops'),wins=sum(r[field]<r['volume'] for r in rows),
                        ties=sum(r[field]==r['volume'] for r in rows),losses=sum(r[field]>r['volume'] for r in rows)))
                bounds.append(dict(n=n,phase=phase,route=mode,baseline=b,lower_cycles=avg('lb'),
                    best_measured_cycles=avg('best'),min_optimal_gain_pct=gain(b,avg('best')),
                    max_optimal_gain_pct=gain(b,avg('lb')),matched_gain_pct=gain(b,avg('matched')),
                    gated_gain_pct=gain(b,avg('gated')),measured=sum(r['measured'] for r in rows),
                    matched_at_bound=sum(r['matched']==r['lb'] for r in rows)))
    transfer=[]
    for n in (8,16):
        for mode in ['xy','table']:
            x,y=[next(r for r in bounds if (r['n'],r['phase'],r['route'])==(n,phase,mode))
                 for phase in ['base','tail']]
            a,b=[r['baseline']*r['matched_gain_pct']/100 for r in (x,y)]
            transfer.append(dict(n=n,route=mode,base_saved=a,tail_saved=b,
                tail_fraction_for_matched_to_win=(-a/(b-a) if a<0<b else 0 if min(a,b)>=0 else 'NA')))
    for name,data in [('runs',records),('paired',paired),('strategies',stats),('bounds',bounds),('mixture',transfer)]:
        export(savepath,name,data)
    info=dict(runs=len(records),packets=sum(x['packets'] for x in records),
        raw_trace_bytes=sum(x['raw_bytes'] for x in records),ids=ids)
    save(savepath/'audit.json',json.dumps(info,indent=2)+'\n')
    print(savepath,info)
    return savepath
if __name__=='__main__':analyze()
