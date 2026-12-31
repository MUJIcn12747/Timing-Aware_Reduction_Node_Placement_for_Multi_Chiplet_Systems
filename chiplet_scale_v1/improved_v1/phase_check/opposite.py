"""Supplement the third wrong phase only, using already frozen choices."""
from run import *
def dest():
    return HERE/'opposite'/hashlib.sha256((hashfile(Path(__file__))+hashfile(folder()/'frozen.json')+folder().name).encode()).hexdigest()[:14]
def tests():
    docs={(x['n'],x['order']):x for x in read(folder()/'frozen.json')}
    records=[]
    for n in (8,16):
        for actual in ORDERS:
            R=releases(n,actual)
            doc=docs[n,shift(actual,2)]
            p=doc['owners']['matched']
            check(not any(s['n']==n and s['order']==actual and p==s['owners'] for s in read(folder()/'tests.json')),'duplicate')
            records.append(dict(n=n,route='table',order=actual,phase='start_offsets',owners=p,ready=R,
                policies=['matched/2']+[k+'/2' for k in ('prior','improved') if doc[k]=='matched'],
                lower=lower(n,R),owner_lower=lower(n,R,p),volume=list(volume(n,tuple(p),'table')),
                stop=max(map(max,R))+280*(n-1)*3+1024,flows=flows(n,R,p)))
    return records
if __name__=='__main__':
    d=dest();d.mkdir(exist_ok=True,parents=True)
    specs=tests()
    save(d/'tests.json',json.dumps(specs,indent=1,sort_keys=True))
    with ProcessPoolExecutor(5) as pool:
        rows=list(pool.map(identify_experiment,[(d,s) for s in specs]))
    save(d/'measured.json',json.dumps(rows,indent=1,sort_keys=True))
    print('measured',len(rows),'incomplete',sum(r['status']=='incomplete' for r in rows))
