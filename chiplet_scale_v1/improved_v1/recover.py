"""Preserve completed attempts; probe stalled cases with extended simulation limits."""
from evaluate import HERE,root,read,save,check,hashfile,execute,audit,lower,volume,flows,json,ProcessPoolExecutor
from run_scale import GEM,CFG,verify,label
from pathlib import Path
import csv,tempfile,gzip,subprocess,re,hashlib
from guarded import plan
from collections import defaultdict
from summarize import export
def signature():
    import evaluate
    return dict(frozen=hashfile(root()[0]/'decisions.json'),driver=hashfile(Path(evaluate.__file__)),
                   analyzer_source=hashfile(HERE.parent/'summarize.py'))
def target():
    sig=signature()
    d=HERE/'runs'/hashlib.sha256(json.dumps(sig,sort_keys=True).encode()).hexdigest()[:14]
    d.mkdir(parents=True,exist_ok=True)
    save(d/'experiment.json',json.dumps(sig,indent=1,sort_keys=True))
    return d
def find_result(out,s):
    paths=[p.parent for p in out.glob(label(s)+'*/result.json') if read(p.parent/'case.json')==s]
    check(len(paths)<=1,label(s))
    return paths[0] if paths else None
def long_run(out,s):
    path=out/'probe4x'/label(s)
    if (path/'status.json').exists():
        return read(path/'status.json')
    path.mkdir(parents=True,exist_ok=False)
    spec=dict(s,stop=s['stop']*4)
    save(path/'case.json',json.dumps(spec,indent=1))
    with tempfile.TemporaryDirectory(dir='/tmp',prefix='soc-extended-') as t:
        d=Path(t)
        cmd=['build/NULL/gem5.opt','-d',t,'--debug-flags=RubyNetwork,GarnetSyntheticTraffic',
             '--debug-file=trace.log',str(CFG),'--case-file',str(path/'case.json')]
        with (d/'simulation.log').open('xb') as f:
            p=subprocess.run(cmd,cwd=GEM,stdout=f,stderr=subprocess.STDOUT,timeout=240)
        log=(d/'simulation.log').read_text(errors='replace')
        fail=[x for x in log.splitlines() if re.search(r'panic:|fatal:|Possible network deadlock|deadlocked at cycle',x)]
        if p.returncode:
            data=dict(returncode=p.returncode,failure=fail,flits_received=None)
        else:
            check('Network Tester completed simCycles' in log,log[-500:])
            stat=(d/'stats.txt').read_text()
            data={k:int(re.search('network[.]'+k+r'::total\s+(\d+)',stat)[1]) for k in
                ['packets_injected','packets_received','flits_injected','flits_received']}
        data.update(original_limit=s['stop'],extended_limit=spec['stop'])
        if data['flits_received']==sum(f['count']*5 for f in s['flows']):
            verify(d,spec,path)
            data['status']='complete'
        else:
            last=0;sends=0;router=0;received=0;ph=hashlib.sha256()
            with (d/'trace.log').open('rb') as f:
                for l in f:
                    ph.update(l)
                    if b'Recieved flit:' in l or b'Received flit:' in l:
                        last=int(l.split(b':',1)[0])//1000;received+=1
                    elif b'Scheduled class=' in l:sends+=1
                    elif b'] Consuming:' in l:router=int(l.split(b':',1)[0])//1000
            data.update(status='incomplete',last_receive=last,scheduled=sends,router_last=router,
                    received_trace=received,raw_sha256=ph.hexdigest())
            for k in ('config.ini','simulation.log','stats.txt'):
                if not (d/k).exists():continue
                with gzip.open(path/(k+'.gz'),'xb') as f:f.write((d/k).read_bytes())
        save(path/'status.json',json.dumps(data,indent=1)+'\n')
        return data
def identify_experiment(item):
    out,s=item
    d=find_result(out,s)
    if not d and not (out/label(s)/'error.json').exists():
        tag,cycles,status=execute((out,s))
        print('New:',tag,cycles,status,flush=True)
        d=find_result(out,s)
    if d is None:
        check(read(out/label(s)/'error.json')=='not drained','unexpected attempt status')
        st=long_run(out,s)
        print('PROBE:',label(s),st,flush=True)
        d=out/'probe4x'/label(s)
        if st['status']!='complete':
            return dict(status='incomplete',directory=d.relative_to(HERE.parent).as_posix(),cycles=None,
                owners=s['owners'],lower=s['lower'],policies=s['policies'])
    v=read(d/'result.json');audit(d,read(d/'case.json'),v)
    return dict(status='complete',directory=d.relative_to(HERE.parent).as_posix(),cycles=v['cycles'],hops=v['hops'],
       owners=s['owners'],lower=s['lower'],policies=s['policies'])
def getjobs():
    plans=read(root()[0]/'decisions.json')
    check([x['task'] for x in plans]==root()[1]['tasks'],'inconsistent decisions')
    check(read(root()[0]/'manifest.json')==root()[1],'inconsistent sources')
    jobs=[]
    for row in plans:
        t=row['task'];n=t['n'];R=row['ready'];mode=t['route'];order=t['order']
        if t['cohort']=='existing':continue
        choices={**row['choices'],'queue':row['chosen']}
        for p in sorted({tuple(p) for p in choices.values()}):
            labels=[k for k,v in choices.items() if tuple(v)==p]
            s=dict(n=n,route=mode,order=order,phase=t['phase'],owners=list(p),ready=R,policies=labels,
                 lower=lower(n,R),owner_lower=lower(n,R,p),volume=list(volume(n,p,mode)),
                 stop=max(map(max,R))+280*(n-1)*3+1024,flows=flows(n,R,p))
            jobs.append(s)
    return jobs
if __name__=='__main__':
    out=target();plan()
    jobs=getjobs()
    with ProcessPoolExecutor(4) as pool:
        rows=list(pool.map(identify_experiment,[(out,s) for s in jobs]))
    save(out/'holdout_audit.json',json.dumps(rows,indent=1,sort_keys=True)+'\n')
    print('audited',len(rows),sum(r['status']=='incomplete' for r in rows),'incomplete')
