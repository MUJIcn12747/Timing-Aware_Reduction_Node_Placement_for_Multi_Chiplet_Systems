"""XY ablation probes, same inputs and simulator as the parent scale study."""
import json, csv, hashlib, gzip, re, tempfile, subprocess, os, sys, io
from pathlib import Path
from concurrent.futures import ProcessPoolExecutor
from collections import defaultdict,Counter
HERE=Path(__file__).resolve().parent
BASE=HERE.parent
sys.path.insert(0,str(BASE))
from summarize import read,check,save,export,hashfile
from run_scale import GEM
from design import dist,cols
RUN=BASE/'analysis/0b37ee7c314b37_712683bdb1d09c/runs.csv'
def index():
    with RUN.open() as f:
        return {(int(row['n']),row['route'],row['order'],k.replace('central_latest','matched')):BASE/row['source']
            for row in csv.DictReader(f) if row['phase']=='base' for k in row['policies'].split()}
def endpoint(v):
    return dict(first=min(v),idle=max(v)-min(v)+1-len(v),last=max(v))
def test(job):
    n,pol,enabled=job
    src=index()[n,'xy','F3',pol]
    target=1 if n==16 else 3
    s=read(src/'case.json')
    s['flows']=[f for f in s['flows'] if str(f['block']) in enabled]
    s['active']=enabled
    name=f'{n}_{pol}_{enabled}'
    out=HERE/'probes'/name
    if (out/'summary.json').exists():
        record=read(out/'summary.json')
        check(read(out/'case.json')==s and record['records_sha256']==hashfile(out/'times.csv.gz'),name)
        return record
    out.mkdir(parents=True,exist_ok=False)
    save(out/'case.json',json.dumps(s,indent=1))
    with tempfile.TemporaryDirectory(dir='/tmp',prefix='soc-ablation-') as t:
        d=Path(t)
        cfg=(BASE/'scale_config.py').read_text()
        needle="==4*(n-1)"
        check(cfg.count(needle)==1,'unexpected config version')
        cfg=cfg.replace(needle,"==len(spec['active'])*(n-1)")
        save(d/'ablated.py',cfg)
        cmd=['build/NULL/gem5.opt','-d',t,'--debug-flags=RubyNetwork,GarnetSyntheticTraffic',
             '--debug-file=trace.log',str(d/'ablated.py'),'--case-file',str(out/'case.json')]
        proc=subprocess.run(cmd,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,cwd=GEM,timeout=200)
        save(out/'simulation.log',proc.stdout.decode(errors='replace'))
        check(proc.returncode==0 and b'Network Tester completed simCycles' in proc.stdout,proc.stdout[-600:])
        expected={(f['src'],f['dst']):f for f in s['flows']}
        packets=Counter();paths=defaultdict(list); arrivals={}; times=defaultdict(list)
        rx=re.compile(rb'PacketId=(\d+) Id=(\d+) Type=\d+ Size=5 Vnet=2 VC=\d+ Src NI=\d+ Src Router=(\d+) Dest NI=\d+ Dest Router=(\d+)')
        router=re.compile(rb'Router\[(\d+)\] Consuming:')
        with (d/'trace.log').open('rb') as trace:
            for l in trace:
                recv=b'Recieved flit:' in l or b'Received flit:' in l
                if not recv and b'] Consuming:' not in l:continue
                pkt,i,u,v=map(int,rx.search(l).groups())
                k=u,v,pkt,i
                if recv:
                    check(k not in arrivals and i<5 and (u,v) in expected,'receive')
                    arrivals[k]=int(l.split(b':',1)[0])//1000
                    times[expected[u,v]['block']].append(arrivals[k])
                else:
                    paths[k].append(int(router.search(l)[1]))
        check(len(paths)==len(arrivals)==5*sum(f['count'] for f in s['flows']),name)
        with gzip.open(out/'times.csv.gz','xt',newline='') as f:
            w=csv.writer(f);w.writerow(['src','dst','pid','t0','t1','t2','t3','t4'])
            for u,v,pkt,i in sorted(arrivals):
                if i:continue
                path=paths[u,v,pkt,i]
                check(path[0]==u and path[-1]==v and len(path)==1+dist(n,u,v),name)
                check(all(dist(n,a,b)==1 and (a%cols(n)==v%cols(n) or a//cols(n)==b//cols(n))
                      for a,b in zip(path,path[1:])),name)
                check(all(paths[u,v,pkt,j]==path for j in range(5)),name)
                w.writerow([u,v,pkt]+[arrivals[u,v,pkt,j] for j in range(5)])
                packets[u,v]+=1
        check(packets==Counter({k:f['count'] for k,f in expected.items()}),name)
        check(all(len(set(a))==len(a) for a in times.values()),name)
        stats=(d/'stats.txt').read_text()
        for k in ('packets_received','packets_injected'):
            check(int(re.search('network[.]'+k+r'::total\s+(\d+)',stats)[1])==sum(packets.values()),name)
        with gzip.open(out/'stats.txt.gz','xb') as f:f.write(stats.encode())
        result=dict(n=n,policy=pol,active='C'+' C'.join(enabled),target=target,**endpoint(times[target]),
                    packets=sum(packets.values()),records_sha256=hashfile(out/'times.csv.gz'))
        save(out/'summary.json',json.dumps(result,indent=1))
        return result
if __name__=='__main__':
    jobs=[(n,p,a) for n,patterns in ((16,['012','013','01']),(8,['013','23','3']))
          for p in ('volume','matched') for a in patterns]
    with ProcessPoolExecutor(4) as pool:
        rows=list(pool.map(test,jobs))
    export(HERE,'ablations',rows)
    for x in rows:print(x['n'],x['policy'],x['active'],x['last'],x['idle'])
