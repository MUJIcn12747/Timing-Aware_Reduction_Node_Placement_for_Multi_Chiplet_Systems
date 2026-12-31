"""Evaluate frozen XY choices against measured runs. Use --replay to skip gem5."""
import argparse
import csv
import json
import tempfile
from pathlib import Path
from concurrent.futures import ProcessPoolExecutor
from statistics import mean
from policy import REPO, setup
from model import case
from design import lower, flows
from study import save
from run_scale import execute, label

REF = REPO/'reference/placement_v2'

def measure(arg):
    out,s=arg
    tag,cycles,status=execute(arg)
    if cycles is None:
        raise RuntimeError((tag,status))
    result=json.loads((out/tag/'result.json').read_text())
    end=result['endpoints']
    b=max(range(len(end)),key=lambda i:end[i]['last'])
    return dict(tag=tag,status='ok',cycles=result['cycles'],peak=result['peak'],
                critical=b,first=end[b]['first'],idle=end[b]['idle'],packets=result['packets'])

def rows(path):
    with path.open() as f:
        return list(csv.DictReader(f))

def check(plans,out,replay,jobs):
    seen={}
    direct=rows(REPO/'reference/direct/measurements.csv')
    for r in direct:
        if r['route']=='xy':
            assert r['status']=='ok'
            seen['direct',int(r['n']),r['order'],tuple(map(int,r['owners'].split('-')))]=int(r['cycles'])
    old=rows(REF/'four_blocks_xy.csv')
    for r in old:
        seen[r['phase'],int(r['n']),r['order'],tuple(map(int,r['owners'].split()))]=int(r['cycles'])
    queue=[]
    def key(a,k):
        return a['mode'],a['n'],a['order'],tuple(a['candidates'][k])
    for a in plans:
        k=key(a,a['choice'])
        if k in seen:
            continue
        mode,n,o,p=k
        if mode=='direct':
            spec=case(n,o,'xy',0,p)
        else:
            R=setup(n,o,mode)
            spec=dict(n=n,route='xy',order=o,table_seed=0,owners=list(p),ready=R,
                      flows=flows(n,R,p),stop=8192,lower=lower(n,R),owner_lower=lower(n,R,p))
        spec.update(phase=mode,policies=[mode+'_'+a['choice']],span='',threshold='')
        queue.append((k,spec))
    print('new XY cases:',len(queue),'output:',out,flush=True)
    if replay:
        records={r['tag']:r for r in rows(REF/'new_measured.csv')}
        assert {label(s) for _,s in queue}==set(records)
        fresh=[records[label(s)] for _,s in queue]
    else:
        with ProcessPoolExecutor(jobs) as pool:
            fresh=list(pool.map(measure,[(out,s) for k,s in queue]))
    if fresh:save(out/'new_measured.csv',fresh)
    for (k,_),row in zip(queue,fresh):
        assert row['status']=='ok',row
        seen[k]=int(row['cycles'])
    detail=[]
    for a in plans:
        def actual(k):
            return seen[key(a,k)]
        detail.append(dict(mode=a['mode'],n=a['n'],order=a['order'],choice=a['choice'],
                           volume=actual('volume'),latest=actual('latest'),original=actual(a['original']),
                           pair=actual(a['pair_choice']),improved=actual(a['choice']),
                           predicted_volume=a['predictions']['volume'],
                           predicted_selected=a['predictions'][a['choice']],
                           source='new' if key(a,a['choice']) in [k for k,_ in queue] else 'prior'))
    save(out/'detail.csv',detail)
    summary=[]
    for m in ['base','tail','direct']:
        for n in (8,16):
            sub=[x for x in detail if x['n']==n and x['mode']==m]
            v=sum(x['volume'] for x in sub)
            res=dict(mode=m,n=n,orders=len(sub))
            for k in ['volume','latest','original','pair','improved']:
                res[k]=mean(x[k] for x in sub)
                if k!='volume':
                    res[k+'_gain_pct']=round(100*(1-sum(x[k] for x in sub)/v),4)
            res['wins']=sum(x['improved']<x['volume'] for x in sub)
            res['losses']=sum(x['improved']>x['volume'] for x in sub)
            print(res,flush=True)
            summary.append(res)
    save(out/'summary.csv',summary)


if __name__=='__main__':
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('folder',type=Path)
    ap.add_argument('--replay',action='store_true')
    ap.add_argument('--jobs',type=int,default=2,choices=range(1,7))
    args=ap.parse_args()
    folder=args.folder.resolve()
    plans=[a for p in sorted(folder.glob('*.json')) for a in json.loads(p.read_text())]
    expected={(m,n,d+str(i)) for m in ('base','tail','direct') for n in (8,16)
              for d in 'FR' for i in range(n if m=='direct' else 4)}
    assert len(plans)==80 and {(a['mode'],a['n'],a['order']) for a in plans}==expected
    out=Path(tempfile.mkdtemp(dir=folder,prefix='check-'))
    check(plans,out,args.replay,args.jobs)
    if args.replay:
        for f in ['detail.csv','summary.csv','new_measured.csv']:
            assert rows(out/f)==rows(REF/f),f
        print('PASS: 80 decisions, 10 new placement measurements and six aggregate rows.')
