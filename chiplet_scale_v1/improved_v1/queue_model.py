"""Credit-based offline estimator adapted from the existing 4-chiplet model.
Reads task release times and topology, and never reads gem5 results.
TABLE uses per-packet sampled minimal paths with fixed, simulator-independent seeds.
"""
from collections import defaultdict,deque
from random import Random
import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent.parent))
from design import chip,cols,flows
FLITS=5
class Stalled(RuntimeError):
    """No flit can move under this sampled set of routes and credits."""

def route(n,s,d,mode,rng):
    w=cols(n);path=[s]
    while s!=d:
        choices=[]
        if s%w!=d%w:choices.append(s+(1 if s%w<d%w else -1))
        if s//w!=d//w:choices.append(s+(w if s//w<d//w else -w))
        s=choices[0] if mode=='xy' else rng.choice(choices)
        path.append(s)
    return path

class Port:
    """A directed link with separate downstream queues and credit accounting."""
    def __init__(self, src, dst, latency, vcs, depth):
        self.src, self.dst, self.latency = src, dst, latency
        self.buffers = [deque() for _ in range(vcs)]
        self.mapping = [None] * vcs
        self.credits = [depth] * vcs
        self.busy = [False] * vcs
        self.rr = 0
        self.last_in = -1


def simulate(flows, n, mode="xy", seed=17, vcs=4, depth=4, limit=None):
    total=n*4
    rng=Random(seed)
    """Estimate network arrivals for a traffic table without reading measurements."""
    if not flows or min(vcs,depth) < 1:
        raise ValueError('Positive queue dimensions and at least one flow required')
    ports, sources = {}, {}
    pending = defaultdict(list)
    for flow in flows:
        s, d, count, period = (flow[key] for key in ('src','dst','count','period'))
        if not (0 <= s < total and 0 <= d < total and s != d and count > 0 and period > 0 and flow['start'] >= 0):
            raise ValueError('Bad flow')

        for packet in range(count):
            hops=[-1]+route(n,s,d,mode,rng)+[total]
            path=[]
            for a,b in zip(hops,hops[1:]):
                if (a,b) not in ports:
                    latency=1 if a==-1 or b==total or chip(n,a)==chip(n,b) else 4
                    ports[a,b]=Port(a,b,latency,vcs,depth)
                path.append(ports[a,b])
            sources[s]=path[0]
            pending[s].append((flow['start']+packet*period,'F',d,path))
    # One successful synthetic tester request per source per cycle. A fixed
    # three-cycle offset precedes the first possible NI scheduling event.
    backlog = {}
    for s, messages in pending.items():
        q, free = deque(), 0
        for t,k,d,path in sorted(messages,key=lambda m:(m[0], m[1]!='F',m[2])):
            t = max(free,t)
            q.append((t+3,k,path))
            free = t+1
        backlog[s] = q
    ni_rr = {s:0 for s in sources}
    ni_send_rr = {s:0 for s in sources}
    ni_buffers = {s:[deque() for _ in range(vcs)] for s in sources}
    inputs = sorted((p for p in ports.values() if p.dst != total),key=lambda p:(p.dst,p.src))
    arrivals, returns = defaultdict(list), defaultdict(list)
    expected = sum(f['count'] for f in flows)*FLITS
    last_release=max(q[-1][0] for q in backlog.values())
    limit = limit or (last_release + expected*3 + 100)
    received, heads = defaultdict(list), defaultdict(list)
    left = expected

    def dispatch(port, vc, flit):
        nonlocal last_dispatch
        last_dispatch=clock
        port.credits[vc] -= 1
        if port.credits[vc] < 0:
            raise RuntimeError('Model credit underflow')
        arrivals[clock+1+port.latency].append((port,vc,flit))

    def release(port, vc, tail):
        # Receiver returns a credit after a dequeue. The source NI processes
        # returning credits after scheduling, modelled by one extra cycle.
        returns[clock+1+port.latency+int(port.src == -1)].append((port,vc,tail))

    last_dispatch=last_release
    for clock in range(min(q[0][0] for q in backlog.values()), limit+1):
        if clock>last_release and clock-last_dispatch>64 and not arrivals and not returns:
            raise Stalled(f'no events at {clock}, {left} flits left')
        for port, vc, tail in returns.pop(clock, ()):
            port.credits[vc] += 1
            if tail:
                port.busy[vc] = False
            if port.credits[vc] > depth:
                raise RuntimeError('Model credit overflow')
        for port, vc, flit in arrivals.pop(clock, ()):
            path, hop, index, kind = flit
            if port.dst == total:
                received[kind,path[0].dst,port.src].append(clock)
                release(port,vc,index == FLITS-1)
                left -= 1
            else:
                if hop == 0 and index == 0:
                    heads[kind,port.dst,path[-1].src].append(clock)
                port.buffers[vc].append(flit)
        if not left:
            return dict(received=dict(received), heads=dict(heads))
        for s,port in sources.items():
            q, buffers = backlog[s], ni_buffers[s]
            if q and q[0][0] <= clock:
                for j in range(vcs):
                    v = (ni_rr[s]+j) % vcs
                    if not port.busy[v]:
                        ni_rr[s] = (v+1) % vcs
                        _,kind,path = q.popleft()
                        port.busy[v] = True
                        buffers[v].extend((path,0,index,kind) for index in range(FLITS))
                        break
            for j in range(vcs):
                v = (ni_send_rr[s]+j) % vcs
                if buffers[v] and port.credits[v]:
                    dispatch(port,v,buffers[v].popleft())
                    ni_send_rr[s] = (v+1) % vcs
                    break
        # Two-stage round-robin. Each input requests only one output per cycle.
        requests = defaultdict(list)
        for inp in inputs:
            for j in range(vcs):
                v = (inp.rr+j) % vcs
                if not inp.buffers[v]:
                    continue
                path,hop,index,kind = inp.buffers[v][0]
                out = path[hop+1]
                ov = inp.mapping[v]
                if (ov is None and False in out.busy) or (ov is not None and out.credits[ov]):
                    requests[out].append((inp,v))
                    break
        for out, options in requests.items():
            inp,v = next((item for item in options if item[0].src > out.last_in), options[0])
            path,hop,index,kind = inp.buffers[v].popleft()
            ov = inp.mapping[v]
            if ov is None:
                if index != 0:
                    raise RuntimeError('Missing head')
                ov = out.busy.index(False)
                out.busy[ov] = True
                inp.mapping[v] = ov
            dispatch(out,ov,(path,hop+1,index,kind))
            release(inp,v,index == FLITS-1)
            if index == FLITS-1:
                inp.mapping[v] = None
            inp.rr = (v+1)%vcs
            out.last_in = inp.src
    raise Stalled('Exceeded estimator time limit')


def predict(n,R,p,mode,seed=17):
    table=[dict(f,period=1) for f in flows(n,R,p)]
    received=simulate(table,n,mode,seed)['received']
    remote=max(max(ts) for ts in received.values())
    local=max(map(max,R))
    return max(remote,local)
