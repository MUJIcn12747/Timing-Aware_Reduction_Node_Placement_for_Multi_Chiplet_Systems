"""Four ResNet tiles on an N-chiplet mesh. No enumeration of placements."""
from functools import lru_cache
from collections import defaultdict
from itertools import combinations
COUNT=(42,42,56,56)
ORDERS=tuple(d+str(k) for d in 'FR' for k in range(4))
def cols(n):return 4 if n==4 else 8
def node(n,c,b):
    w=cols(n)
    return (c//(w//2)*2+b//2)*w+2*(c%(w//2))+b%2
def chip(n,u):
    w=cols(n)
    return u//(2*w)*(w//2)+u%w//2
def dist(n,u,v):
    w=cols(n)
    return abs(u%w-v%w)+abs(u//w-v//w)
def setup(n,order,phase):
    # The four order classes repeat in each 2x2 chiplet group.
    w=cols(n)//2
    R=[[0]*n for _ in COUNT]
    late=(n-2)*280 if phase=='tail' else 0
    for c in range(n):
        y,x=divmod(c,w)
        offset=(y%2*2+x%2+int(order[1]))%4
        seq=[(offset+i)%4 for i in range(4)]
        if order[0]=='R':seq.reverse()
        t=-224
        for b in seq:
            t+=(224,224,296,296)[b]
            R[b][c]=t
        # Stress: delay only the final computation on each of four central chips.
        if x in (w//2-1,w//2) and y in (n//w//2-1,n//w//2):
            R[seq[-1]][c]+=late
    return R
def flows(n,R,p):
    return [dict(src=node(n,c,b),dst=node(n,o,b),start=R[b][c],count=COUNT[b],block=b)
            for b,o in enumerate(p) for c in range(n) if c!=o]
@lru_cache(None)
def cost(n,b,o,mode):
    w=cols(n); target=node(n,o,b); load=defaultdict(float)
    for src in range(n):
        if src==o: continue
        frontier={node(n,src,b):COUNT[b]}
        while target not in frontier:
            new=defaultdict(float)
            for u,q in frontier.items():
                nh=[]
                if u%w!=target%w:nh.append(u+(1 if u%w<target%w else -1))
                if u//w!=target//w:nh.append(u+(w if u//w<target//w else -w))
                if mode=='xy':nh=nh[:1]
                for v in nh:
                    load[u,v]+=q/len(nh)
                    new[v]+=q/len(nh)
            frontier=new
    return load
@lru_cache(None)
def volume(n,p,mode):
    load=defaultdict(float)
    for b,o in enumerate(p):
        for e,v in cost(n,b,o,mode).items():load[e]+=v
    return max(load.values()),sum(x*x for x in load.values())
def improve(n,seed,score):
    p=tuple(seed)
    for _ in range(8):
        opts={p}
        for b in range(4):
            for c in range(n):
                if c not in p:opts.add(p[:b]+(c,)+p[b+1:])
        for a,b in combinations(range(4),2):
            t=list(p);t[a],t[b]=t[b],t[a];opts.add(tuple(t))
        best=min(opts,key=score)
        if best==p:break
        p=best
    return p
@lru_cache(None)
def static(n,mode):
    if n==4:return (0,1,2,3)
    w=cols(n)//2
    # Two starts, one-change and pair-swap descent. No factorial search.
    central=tuple(y*w+x for y in (n//w//2-1,n//w//2) for x in (w//2-1,w//2))
    key=lambda p:(volume(n,p,mode),p)
    return min((improve(n,s,key) for s in ((0,1,2,3),central)),key=key)
def select(n,R,mode):
    fixed=static(n,mode)
    # Each chip is last for exactly one output, hence all four maxima are compatible.
    seed=tuple(row.index(max(row)) for row in R)
    assert len(set(seed))==4
    if n==4:late=seed
    else:
        key=lambda p:(-sum(R[b][c] for b,c in enumerate(p)),volume(n,p,mode),p)
        late=improve(n,seed,key)
    assert all(R[b][o]==max(R[b]) for b,o in enumerate(late))
    span=max(max(R[b])-min(R[b]) for b in (2,3))
    trigger=span>(n-2)*5*56
    return {'rotation':(0,1,2,3),'volume':fixed,'latest':late,
            'gated':late if trigger else fixed}
def lower(n,R,p=None):
    # A legal owner receives at most one flit per cycle. Every route must
    # traverse at least the Manhattan distance and the chiplet-grid distance.
    # Conservatively omit all router and NI cycles from the certificate.
    def block(b,o):
        release=[]
        for c in range(n):
            if c==o:continue
            hops=dist(n,node(n,c,b),node(n,o,b))
            release.append(R[b][c]+hops+3*(hops//2))
        release.sort()
        return max([R[b][o]]+[a+(n-1-i)*COUNT[b]*5-1 for i,a in enumerate(release)])
    return max(min(block(b,o) for o in (range(n) if p is None else [p[b]])) for b in range(4))
def cases(n,order,phase,mode):
    R=setup(n,order,phase)
    choices=select(n,R,mode)
    for p in sorted(set(choices.values())):
        yield dict(n=n,route=mode,order=order,phase=phase,owners=list(p),ready=R,
                   policies=[k for k,v in choices.items() if v==p],
                   lower=lower(n,R),owner_lower=lower(n,R,p),volume=volume(n,p,mode),
                   stop=max(map(max,R))+280*(n-1)*3+1024,flows=flows(n,R,p))
