"""Direct N-block generalization of the four-chiplet timing policy."""
from collections import defaultdict
from functools import lru_cache
from itertools import combinations
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from design import cols, node, dist, COUNT

def counts(n):
    """Split each original tile into n/4 stripes, interleaved by parent ID."""
    assert n in (4, 8, 16)
    q = n // 4
    return tuple((k+1)*p//q - k*p//q for k in range(q) for p in COUNT)

def ready(n, order):
    # Preserve the controlled 1040-cycle schedule. Each row has a unique
    # maximizer, and chiplet c finishes exactly one output last.
    assert order[0] in 'FR' and 0 <= int(order[1:]) < n
    duration = [t//(n//4) for t in (224,224,296,296)]*(n//4)
    R = [[0]*n for _ in range(n)]
    for c in range(n):
        seq = [(c+int(order[1:])+k)%n for k in range(n)]
        if order[0] == 'R':
            seq.reverse()
        t = -min(duration)
        for b in seq:
            t += duration[b]
            R[b][c] = t
    return R

def maximize(R):
    """Hungarian assignment with integer costs -R, rows = blocks."""
    n = len(R)
    assert all(len(row)==n for row in R)
    u, v, row, prev = ([0]*(n+1) for _ in range(4))
    for i in range(1, n+1):
        row[0] = i
        j = 0
        best = [float('inf')]*(n+1)
        used = [False]*(n+1)
        while row[j]:
            used[j] = True
            a = row[j]
            for k in range(1, n+1):
                if used[k]:
                    continue
                cost = -R[a-1][k-1] - u[a] - v[k]
                if cost < best[k]:
                    best[k], prev[k] = cost, j
            nxt = min((k for k in range(1,n+1) if not used[k]),key=best.__getitem__)
            delta = best[nxt]
            for k in range(n+1):
                if used[k]:
                    u[row[k]] += delta
                    v[k] -= delta
                else:
                    best[k] -= delta
            j = nxt
        while j:
            row[j] = row[prev[j]]
            j = prev[j]
    owner = [None]*n
    for j in range(1,n+1):
        owner[row[j]-1] = j-1
    return tuple(owner)

@lru_cache(None)
def edge_load(n,b,o,route):
    """Predicted directed-link packet counts. TABLE splits on legal next hops."""
    w = cols(n)
    dst = node(n,o,b%4)
    load = defaultdict(float)
    for c in range(n):
        if c == o:
            continue
        front = {node(n,c,b%4): counts(n)[b]}
        while dst not in front:
            after = defaultdict(float)
            for a,q in front.items():
                adj = []
                if a%w != dst%w:
                    adj.append(a+(1 if a%w < dst%w else -1))
                if a//w != dst//w:
                    adj.append(a+(w if a//w < dst//w else -w))
                if route=='xy':
                    adj = adj[:1]
                for v in adj:
                    load[a,v] += q/len(adj)
                    after[v] += q/len(adj)
            front = after
    return load

@lru_cache(None)
def volume(n,route):
    """Static baseline. Pair swaps from fixed starts, no measured times."""
    if n == 4:
        return tuple(range(4))
    @lru_cache(None)
    def score(p):
        load = defaultdict(float)
        for b,o in enumerate(p):
            for e,x in edge_load(n,b,o,route).items():
                load[e] += x
        return max(load.values()), sum(x*x for x in load.values()), p
    def descend(p):
        while True:
            best = p
            for a,b in combinations(range(n),2):
                q = list(p)
                q[a],q[b] = q[b],q[a]
                if score(tuple(q)) < score(best):
                    best = tuple(q)
            if best == p:
                return p
            p = best
    starts = [tuple(range(n)),tuple(reversed(range(n))),
              tuple((i+n//2)%n for i in range(n))]
    return min(map(descend,starts),key=score)

def choose(n,order,route):
    R = ready(n,order)
    packet = counts(n)
    latest = maximize(R)
    assert sorted(latest)==list(range(n))
    assert all(r[c]==max(r) and r.count(max(r))==1 for r,c in zip(R,latest))
    span = max(max(r)-min(r) for r,q in zip(R,packet) if q==max(packet))
    threshold = (n-2)*max(packet)*5
    fixed = volume(n,route)
    fallback = (2,3,0,1) if n==4 else fixed
    return dict(volume=fixed,latest=latest,
                gated=latest if span>threshold else fallback),span,threshold

def case(n,order,route,seed,p):
    R = ready(n, order)
    packet = counts(n)
    flows = []
    for b,o in enumerate(p):
        for c in range(n):
            if c!=o:
                flows.append(dict(src=node(n,c,b%4),dst=node(n,o,b%4),
                                  block=b,count=packet[b],start=R[b][c]))
    assert len({(f['src'],f['dst']) for f in flows})==n*(n-1)
    assert sum(f['count'] for f in flows)==196*(n-1)
    # Each receiver must serialize all its flits. Ignore route latency for a lower bound.
    bound = max((n-1)*q*5-1 for q in packet)
    owner = max([bound]+[R[b][c] for b,c in enumerate(p)])
    return dict(n=n,route=route,order=order,table_seed=seed,owners=list(p),
                ready=R,flows=flows,stop=8192,lower=bound,owner_lower=owner)
