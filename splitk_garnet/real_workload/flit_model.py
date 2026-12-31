"""Standalone model of the 4x4 test rig. No gem5 logs are read by predict().
Assumes data vnet only, five flits per packet, one-cycle routers, XY routing,
fixed link delays and no endpoint stalls beyond serialization and credits.
All input times are requested generation cycles. No placement-specific constants.
"""
from collections import defaultdict, deque
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from traffic import FLITS, chip, foreground_ready_times, route, scheduled_flows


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


def simulate(flows, vcs=4, depth=4, limit=None):
    """Estimate network arrivals for a traffic table without reading measurements."""
    if not flows or min(vcs,depth) < 1:
        raise ValueError('Positive queue dimensions and at least one flow required')
    ports, sources = {}, {}
    pending = defaultdict(list)
    for flow in flows:
        s, d, n, period = (flow[key] for key in ('src','dst','count','period'))
        if not (0 <= s < 16 and 0 <= d < 16 and s != d and n > 0 and period > 0 and flow['start'] >= 0):
            raise ValueError('Bad flow')
        hops = [-1] + route(s,d) + [16]
        path = []
        for a,b in zip(hops,hops[1:]):
            if (a,b) not in ports:
                latency = 1 if a == -1 or b == 16 or chip(a) == chip(b) else 4
                ports[a,b] = Port(a,b,latency,vcs,depth)
            path.append(ports[a,b])
        sources[s] = path[0]
        pending[s].extend((flow['start'] + i*period, flow['kind'], d, path)
                          for i in range(n))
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
    inputs = sorted((p for p in ports.values() if p.dst != 16),key=lambda p:(p.dst,p.src))
    arrivals, returns = defaultdict(list), defaultdict(list)
    expected = sum(f['count'] for f in flows)*FLITS
    limit = limit or (max(q[-1][0] for q in backlog.values()) + expected*40 + 100)
    received, heads = defaultdict(list), defaultdict(list)
    left = expected

    def dispatch(port, vc, flit):
        port.credits[vc] -= 1
        if port.credits[vc] < 0:
            raise RuntimeError('Model credit underflow')
        arrivals[clock+1+port.latency].append((port,vc,flit))

    def release(port, vc, tail):
        # Receiver returns a credit after a dequeue. The source NI processes
        # returning credits after scheduling, modelled by one extra cycle.
        returns[clock+1+port.latency+int(port.src == -1)].append((port,vc,tail))

    for clock in range(min(q[0][0] for q in backlog.values()), limit+1):
        for port, vc, tail in returns.pop(clock, ()):
            port.credits[vc] += 1
            if tail:
                port.busy[vc] = False
            if port.credits[vc] > depth:
                raise RuntimeError('Model credit overflow')
        for port, vc, flit in arrivals.pop(clock, ()):
            path, hop, index, kind = flit
            if port.dst == 16:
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
    raise ValueError('Model did not finish within time limit')


def predict(placement, spec, **kwargs):
    times = foreground_ready_times(spec)
    origin = min(min(row) for row in times)
    local = max(times[b][int(owner)] for b,owner in enumerate(placement))
    trace = simulate(scheduled_flows(placement,spec),**kwargs)
    remote = max(ts[-1] for (kind,s,d),ts in trace['received'].items() if kind == 'F')
    return max(local,remote)-origin
