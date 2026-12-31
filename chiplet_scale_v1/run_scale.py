"""Run only selected placements. All outputs are exclusive, traces are compacted in /tmp."""
import sys, tempfile, json, csv, gzip, hashlib, re, argparse, configparser, os, time
from collections import Counter,defaultdict
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from subprocess import run,STDOUT
from design import cases,cols,chip,dist,ORDERS,COUNT
HERE=Path(__file__).resolve().parent
GEM=Path(os.getenv('GEM5_ROOT',Path.home()/'gem5')).resolve()
CFG=HERE/'scale_config.py'
def hashfile(p):
    h=hashlib.sha256()
    with p.open('rb') as f:
        while chunk:=f.read(1048576):h.update(chunk)
    return h.hexdigest()
def check(v,msg):
    if not v:raise RuntimeError(msg)
def write(path,obj):
    with path.open('x') as f:json.dump(obj,f,sort_keys=True,indent=1)
def verify(d,s,out):
    n=s['n'];w=cols(n);total=n*4;mode=s['route']
    cfg=configparser.ConfigParser(interpolation=None,strict=False)
    cfg.read(d/'config.ini')
    net=cfg['system.ruby.network']
    check(net.getint('routing_algorithm')==int(mode=='xy') and
        net.getint('vcs_per_vnet')==4 and net.getint('buffers_per_data_vc')==4
        and net.getint('num_rows')==total//w,'network config')
    edges=set()
    for name in net['int_links'].split():
        link=cfg[name];a,b=[int(cfg[link[x]]['router_id']) for x in ['src_node','dst_node']]
        lat=1 if chip(n,a)==chip(n,b) else 4
        check(dist(n,a,b)==1 and all(cfg[link[x]].getint('link_latency')==lat
             for x in ('network_link','credit_link')),'bad link')
        check(mode=='xy' or link.getint('weight')==1,'weight')
        edges.add((a,b))
    check(len(edges)==4*total-2*(total//w+w),'mesh')
    for i in range(total):
        check(not cfg[f'system.ruby.l1_cntrl{i}.responseFromCache'].getboolean('ordered'),'vnet')
    expected={(f['src'],f['dst']):f for f in s['flows']}
    rx=re.compile(rb'PacketId=(\d+) Id=(\d+) Type=\d+ Size=5 Vnet=2 VC=\d+ Src NI=\d+ Src Router=(\d+) Dest NI=\d+ Dest Router=(\d+)')
    route=re.compile(rb'Router\[(\d+)\] Consuming:')
    paths=defaultdict(list);arrivals={};digest=hashlib.sha256()
    with (d/'trace.log').open('rb') as trace:
        for l in trace:
            digest.update(l)
            recv=b'Recieved flit:' in l or b'Received flit:' in l
            if not recv and b'] Consuming:' not in l:continue
            m=rx.search(l)
            if not m:
                check(b'Router[' not in l and not recv,l[:200]);continue
            pkt,i,src,dst=map(int,m.groups())
            key=(src,dst,pkt,i)
            if not recv:
                paths[key].append(int(route.search(l)[1]))
            else:
                check(key not in arrivals and (src,dst) in expected and i<5,'bad receive')
                tick=int(l.split(b':',1)[0])
                check(tick%1000==0,'tick conversion')
                arrivals[key]=tick//1000
    nums=Counter();links=Counter();routes=defaultdict(set);ends=defaultdict(list)
    check(len(paths)==len(arrivals)==5*sum(f['count'] for f in s['flows']),'not drained')
    with gzip.open(d/'packets.csv.gz','xt',compresslevel=2,newline='') as f:
        wr=csv.writer(f)
        wr.writerow(['block','src','dst','pid','ready','route','t0','t1','t2','t3','t4'])
        for src,dst,pkt,i in sorted(arrivals):
            if i:continue
            path=tuple(paths[src,dst,pkt,0])
            check(path[0]==src and path[-1]==dst and len(path)==dist(n,src,dst)+1,'path')
            for u,v in zip(path,path[1:]):
                check((u,v) in edges and (mode!='xy' or u%w==dst%w or u//w==v//w),'routing')
                links[u,v]+=5
            times=[arrivals[src,dst,pkt,j] for j in range(5)]
            flow=expected[src,dst]
            check(all(tuple(paths[src,dst,pkt,j])==path for j in range(5)) and
                times==sorted(times) and times[0]>=flow['start'],'flit ordering')
            nums[src,dst]+=1;routes[src,dst].add(path)
            ends[flow['block']].extend(times)
            wr.writerow([flow['block'],src,dst,pkt,flow['start'],'-'.join(map(str,path)),*times])
    check(nums==Counter({k:f['count'] for k,f in expected.items()}),'flow counts')
    for ts in ends.values():check(len(ts)==len(set(ts)),'ejection bandwidth')
    stats={}
    for l in (d/'stats.txt').read_text().splitlines():
        if l.startswith('system.ruby.network.'):
            k,v=l.split()[:2];stats[k.split('.')[-1]]=v
    packets=sum(nums.values())
    for stat,num in [('packets_injected::total',packets),('packets_received::total',packets),
        ('flits_injected::total',packets*5),('flits_received::total',packets*5),
        ('int_link_utilization',sum(links.values()))]:
        check(float(stats[stat])==num,stat)
    multi=sum(len(z)>1 for z in routes.values())
    check((mode=='table')==(multi>0),'path diversity')
    tail=max(arrivals.values());local=max(s['ready'][b][o] for b,o in enumerate(s['owners']))
    finish=max(tail,local)
    check(finish>=s['owner_lower']>=s['lower'],'lower bound violated')
    result=dict(cycles=finish,tail=tail,local=local,packets=packets,flits=5*packets,
        peak=max(links.values()),hops=sum(links.values()),
        cross=sum(q for (a,b),q in links.items() if chip(n,a)!=chip(n,b)),multi=multi,
        flit_load={f'{u}-{v}':k for (u,v),k in sorted(links.items())},
        endpoints=[dict(first=min(ends[b]),last=max(ends[b]),idle=max(ends[b])-min(ends[b])+1-len(ends[b]))
                   for b in range(len(s["owners"]))],raw_trace_sha256=digest.hexdigest(),raw_bytes=(d/'trace.log').stat().st_size)
    for fname in ('packets.csv.gz','simulation.log','stats.txt','config.ini'):
        dest=out/(fname if fname.endswith('gz') else fname+'.gz')
        opener=dest.open('xb') if fname.endswith('gz') else gzip.open(dest,'xb',compresslevel=2)
        with opener as dst:dst.write((d/fname).read_bytes())
    result['hashes']={p.name:hashfile(p) for p in out.iterdir()}
    write(out/'result.json',result)
    return result
def label(s):
    return '_'.join([str(s[k]) for k in ['n','phase','route','order']]+['-'.join(map(str,s['owners']))])
def execute(arg):
    root,s=arg;tag=label(s)
    for attempt in range(100):
        out=root/(tag+('' if not attempt else f'_retry{attempt}'))
        try:out.mkdir()
        except FileExistsError:
            if (out/'result.json').exists():
                v=json.loads((out/'result.json').read_text())
                check(all(hashfile(out/k)==h for k,h in v['hashes'].items()),'changed files')
                check(json.loads((out/'case.json').read_text())==json.loads(json.dumps(s)),'conflict')
                return tag,v['cycles'],'cached'
            continue
        break
    else:raise RuntimeError('occupied')
    write(out/'case.json',s)
    try:
        with tempfile.TemporaryDirectory(prefix='soc-scale-',dir='/tmp') as t:
            d=Path(t)
            cmd=['build/NULL/gem5.opt','-d',t,'--debug-flags=RubyNetwork,GarnetSyntheticTraffic',
                 '--debug-file=trace.log',str(CFG),'--case-file',str(out/'case.json')]
            with (d/'simulation.log').open('xb') as f:
                p=run(cmd,cwd=GEM,stdout=f,stderr=STDOUT,timeout=240)
            log=(d/'simulation.log').read_text(errors='replace')
            check(p.returncode==0 and 'gem5 version 25.1.0.1' in log and
                'Network Tester completed simCycles' in log,log[-1100:])
            result=verify(d,s,out)
            return tag,result['cycles'],'measured'
    except Exception as exc:
        write(out/'error.json',str(exc))
        return tag,None,str(exc)
def plan():
    tests=[]
    for n in [4,8,16]:
        for phase in (['base'] if n==4 else ['base','tail']):
            for o in (['F0'] if n==4 else ORDERS):
                for rt in ('xy','table'):
                    tests+=list(cases(n,o,phase,rt))
    return tests
def main():
    p=argparse.ArgumentParser()
    p.add_argument('--jobs',type=int,default=4,choices=range(1,8))
    p.add_argument('--check',action='store_true')
    args=p.parse_args()
    tests=plan()
    meta=dict(tests=tests,source={f.name:hashfile(f) for f in (CFG,HERE/'design.py',Path(__file__))})
    root=HERE/'runs'/hashlib.sha256(json.dumps(meta,sort_keys=True).encode()).hexdigest()[:14]
    root.mkdir(parents=True,exist_ok=True)
    if not (root/'plan.json').exists():write(root/'plan.json',meta)
    else:check(json.loads((root/'plan.json').read_text())==json.loads(json.dumps(meta)),'plan conflict')
    print(root,len(tests),flush=True)
    samples=[v for v in tests if v['order']=='F0' and v['phase']=='base' and 'latest' in v['policies']]
    with ProcessPoolExecutor(args.jobs) as pool:
        for tag,cycles,status in pool.map(execute,[(root,s) for s in samples]):
            print(tag,cycles,status,flush=True)
            check(cycles is not None and (not tag.startswith('4_') or
                cycles==(1076 if '_xy_' in tag else 979)),'pilot failed')
        if args.check:return
        fails=[]
        for i,(tag,cycles,status) in enumerate(pool.map(execute,[(root,s) for s in tests]),1):
            if i%10==0 or cycles is None:print(i,tag,cycles,status,flush=True)
            if cycles is None:fails.append(tag)
        check(not fails,fails)
    print('PASS',len(tests),root,flush=True)
if __name__=='__main__':main()
