"""Run with python3 -B chiplet_scale_v1/direct/test_direct.py."""
import random
from itertools import permutations
from model import maximize, choose, counts, ready, case
from design import setup
from study import plan
from analyze import summarize

def test_matching():
    rng = random.Random(41)
    for n in range(2,8):
        for _ in range(6):
            R = [[rng.randint(0,20) for _ in range(n)] for b in range(n)]
            score = lambda p: sum(row[c] for row,c in zip(R,p))
            assert score(maximize(R))==max(map(score,permutations(range(n))))

def test_plan():
    for n in (4,8,16):
        assert sum(counts(n))==196
        for d in 'FR':
            for k in range(n):
                order = d+str(k)
                R = ready(n,order)
                if n==4:
                    assert R==setup(n,order,'base')
                for route in ('xy','table'):
                    p,span,threshold = choose(n,order,route)
                    assert (span, threshold)=={4:(744,560),8:(892,840),16:(966,980)}[n]
                    assert p['gated']==p['latest' if n!=16 else 'volume']
                    for o in set(p.values()):
                        assert sorted(o)==list(range(n))
                        spec = case(n,order,route,307,o)
                        assert len(set(f['dst'] for f in spec['flows']))==n
                        assert len(spec['flows'])==n*(n-1)
    assert len(list(plan()))==384
    assert choose(4,'F0','xy')[0]['gated']==(1,2,3,0)

def test_censoring():
    rows = [dict(n=8,route='table',order='F0',seed=307,span=892,threshold=840,
                 policies=p,status=s,cycles=t,local=928,tail=t,packets=1372,flits=6860)
            for p,s,t in [('volume','ok',1244),('latest+gated','incomplete','')]]
    assert all(r['paired']==0 and r['gain_pct']=='' and r['volume_ok']==1 and r['policy_ok']==0
               for r in summarize(rows))

if __name__=='__main__':
    test_matching()
    test_plan()
    test_censoring()
    print('PASS: matching, schedules, packet conservation, thresholds and incomplete cases')
