from probe import HERE,index,read,export,check,gzip,csv,Counter,defaultdict,hashfile,endpoint
from statistics import mean
from itertools import combinations
from design import ORDERS,COUNT

def diagnosis():
    paths=index();detail=[];means=[];shared=[];experiments=[]
    for n in (8,16):
        for route in ['xy','table']:
            for policy in ['volume','matched']:
                sample=[]
                for order in ORDERS:
                    d=paths[n,route,order,policy]
                    s=read(d/'case.json');v=read(d/'result.json')
                    check(hashfile(d/'packets.csv.gz')==v['hashes']['packets.csv.gz'],d)
                    edges=defaultdict(Counter);times=defaultdict(list)
                    with gzip.open(d/'packets.csv.gz','rt') as f:
                        for line in csv.DictReader(f):
                            b=int(line['block'])
                            path=list(map(int,line['route'].split('-')))
                            for key in zip(path,path[1:]):edges[key][b]+=5
                            times[b].extend(int(line['t'+str(i)]) for i in range(5))
                    eps=[endpoint(times[b]) for b in range(4)]
                    check(eps==v['endpoints'],d)
                    c=max(range(4),key=lambda b:eps[b]['last'])
                    rec=dict(n=n,route=route,policy=policy,order=order,critical=c,
                           first=eps[c]['first'],service=len(times[c]),idle=eps[c]['idle'],cycles=v['cycles'],
                           peak=v['peak'],local_score=sum(row[o] for row,o in zip(s['ready'],s['owners'])),
                           late_streams=sum(f['start']==816 for f in s['flows']),
                           latest_remote=max(f['start'] for f in s['flows']))
                    check(rec['cycles']==rec['first']+rec['service']-1+rec['idle'],rec)
                    detail.append(rec);sample.append(rec)
                    if order=='F3' and route=='xy':
                        for (u,w),blocks in sorted(edges.items()):
                            shared.append(dict(n=n,policy=policy,src=u,dst=w,
                                            **{'C'+str(b):blocks[b] for b in range(4)}))
                        target=1 if n==16 else 3
                        experiments.append(dict(n=n,policy=policy,active='C0 C1 C2 C3',target=target,**eps[target]))
                means.append(dict(n=n,route=route,policy=policy,**{k:mean(x[k] for x in sample)
                            for k in list(sample[0])[5:]}))
    for f in sorted((HERE/'probes').glob('*/summary.json')):
        a=read(f)
        check(hashfile(f.parent/'times.csv.gz')==a['records_sha256'],f)
        experiments.append({k:a[k] for k in experiments[0]})
    check(len(experiments)==19,'probe count')
    for name,rs in [('critical',detail),('means',means),('edges_F3',shared),('all_controls',experiments)]:
        export(HERE,name,rs)
    print('PASS',len(detail),'full cases,',len(experiments)-4,'ablation runs')
if __name__=='__main__':diagnosis()
