"""Complete the new-seed baseline. Decisions are read from the already frozen plan."""
from test_switch import HERE, D, save, load, resource, NEW, build, run_one, safe, ProcessPoolExecutor, json
from analyze import read,mean,gain
def main():
    resource.setrlimit(resource.RLIMIT_CORE,(0,0))
    plan=load(HERE/'validation/plan.json')
    old={(int(r['n']),int(r['seed']),r['order']):r for r in read(HERE,'new_seeds')}
    assert len(old)==6
    _,meta,_=build()
    specs={(r['n'],r['order'],tuple(r['owners'])):r for r in meta['cases']}
    dest=HERE/'baseline'
    dest.mkdir(exist_ok=True)
    for j in NEW:(dest/str(j)).mkdir(exist_ok=True)
    todo=[];rows=[]
    for r in plan['decisions']:
        n=r['n'];o=r['order']
        for seed in NEW:
            if r['action']=='stay':
                assert r['fixed']==r['pick']
                todo.append((dest/str(seed),dict(specs[n,o,tuple(r['fixed'])],table_seed=seed)))
            else:
                a=old[n,seed,o]
                rows.append(dict(n=n,order=o,seed=seed,decision='switch',fixed=int(a['fixed']),
                       selected=int(a['switch']),fixed_path=a['fixed_path'],chosen_path=a['switch_path']))
    assert len(todo)==26 and len(rows)==6
    safe(dest/'jobs.json',json.dumps([s for d,s in todo],sort_keys=True,indent=1))
    with ProcessPoolExecutor(5) as pool:
        for i,((d,s),v) in enumerate(zip(todo,pool.map(run_one,todo))):
            rows.append(dict(n=s['n'],order=s['order'],seed=s['table_seed'],decision='stay',fixed=v['cycles'],
                        selected=v['cycles'],fixed_path=v['directory'],chosen_path=v['directory']))
            if i%6==0:print(i+1,'of 26',flush=True)
    assert len(set((r['n'],r['seed'],r['order']) for r in rows))==32
    rows.sort(key=lambda r:(r['n'],r['seed'],r['order']))
    save('all_orders',rows)
    summary=[]
    for n in (8,16):
        for seed in ('both',*NEW):
            sub=[r for r in rows if r['n']==n and (seed=='both' or r['seed']==seed)]
            ok=[r for r in sub if r['fixed'] and r['selected']]
            x,y=(mean(r[k] for r in ok) for k in ['fixed','selected'])
            summary.append(dict(n=n,seed=seed,planned=len(sub),finished=len(ok),fixed=x,chosen=y,gain=gain(x,y),
                    wins=sum(r['fixed']>r['selected'] for r in ok),ties=sum(r['fixed']==r['selected'] for r in ok),
                    losses=sum(r['fixed']<r['selected'] for r in ok)))
            print(summary[-1])
    save('validation_summary',summary)
if __name__=='__main__':main()
