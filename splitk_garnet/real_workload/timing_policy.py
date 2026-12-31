"""Placement using only expected task readiness, packet counts and known topology.
No measurement or simulated completion time is read by choose_endpoint().
"""
from itertools import permutations, combinations
from generate import build_spec
from strategy import PLACEMENTS, volume_score
from traffic import CHIPLETS, chip, foreground_ready_times, route
from flit_model import predict

# 1 is the original schedule. A block takes 28k or 37k compute cycles.
FACTORS = (1,2,4,6,8,10,12,16,32)
ORDERS = tuple(d+str(r) for d in 'FR' for r in range(4))
ROTATIONS = {o:tuple((c+int(o[1]))%4 for c in range(4)) for o in ORDERS}
EXTRA = {d+''.join(map(str,seq)):seq for d in 'FR' for seq in permutations(range(4))
         if seq not in ROTATIONS.values()}
COLUMNS = {**ROTATIONS,**EXTRA}
SPREADS = (0,64,128,256,512,650,1024,2048)
FALLBACK = '2301'  # lexicographically first best fixed from prior F0,R0 P=1 runs
MAIN = 8
PERIOD = 1
ZERO = (0,0,0,0)


def scenario(order, k, delays=ZERO):
    """Column rotations preserve each chip's order and per-block ready-time multiset."""
    if order not in COLUMNS or k not in FACTORS or len(delays)!=4 or min(delays)!=0:
        raise ValueError('Unexpected schedule')
    phase = 'cyclic' if order[0]=='F' else 'cyclic_reverse'
    columns = COLUMNS[order]
    spec = build_spec(phase=phase)
    spec['name'] = f'k{k}_{order}' + (('_d'+'_'.join(map(str,delays))) if any(delays) else '')
    for b in spec['foreground_blocks']:
        orig = b['start_by_chiplet']
        row = [k*orig[columns[c]]+delays[c] for c in range(4)]
        b.update(start=min(row),start_by_chiplet=row,period=PERIOD)
    ready = foreground_ready_times(spec)
    spec['sim_cycles'] = max(map(max,ready)) + 588*10 + 256
    w = spec['workload']
    w.update(task_order=order,source_columns=list(columns),compute_multiplier=k,chiplet_start_delays=list(delays),
             controlled_compute_duration_by_block=[x*k for x in w['controlled_compute_duration_by_block']],
             compute_schedule_note='F is cyclic, R reverses the cyclic list. source_columns assigns these '
             'lists to chips. Durations equal k times 28,28,37,37. Normalized time zero before delays.')
    return spec


def volume_table():
    ref = scenario('F0',1)
    return {p:volume_score(p,ref) for p in PLACEMENTS}


VOLUME = volume_table()
VOL_TIES = tuple(p for p in PLACEMENTS if VOLUME[p]==min(VOLUME.values()))


def flight(src, dst):
    # Three cycles to NI, two into the source router, two out to the destination.
    path = route(src,dst)
    return 7+sum(2 if chip(a)==chip(b) else 5 for a,b in zip(path,path[1:]))


def endpoint_table(spec):
    """Lower bound per block and owner. Each destination accepts at most one flit/cycle.
    P <= 5 makes the no-stall stream continuous after the first flit. Ignore internal
    contention and credit stalls. Charge the maximum of network and local readiness.
    """
    if spec.get('background') or any(not 1<=b['period']<=5 for b in spec['foreground_blocks']):
        raise ValueError('Requires no background and P in 1..5')
    ready = foreground_ready_times(spec)
    origin = min(map(min,ready))
    costs = {}
    for b, row in enumerate(ready):
        size = spec['foreground_blocks'][b]['count']*5
        for c in range(4):
            arrivals = sorted(row[s]+flight(CHIPLETS[s][b],CHIPLETS[c][b])
                              for s in range(4) if s!=c)
            # Even if all older data are already served, the remaining flows
            # cannot finish before their release plus the unavoidable service.
            remote = max(a+(3-i)*size-1 for i,a in enumerate(arrivals))
            costs[b,c] = max(remote,row[c])-origin
    return costs


def endpoint_scores(spec):
    c = endpoint_table(spec)
    return {p:tuple(sorted((c[b,int(o)] for b,o in enumerate(p)),reverse=True))
            for p in PLACEMENTS}


def choose_endpoint(spec):
    scores = endpoint_scores(spec)
    return min(PLACEMENTS,key=lambda p:(scores[p],VOLUME[p],p))


def choose_last(spec):
    ready = foreground_ready_times(spec)
    return min(PLACEMENTS,key=lambda p:(-sum(ready[b][int(c)] for b,c in enumerate(p)),VOLUME[p],p))


def choose_timing(spec):
    """Use the calibrated static placement for tightly bunched releases.
    A late remote stream may leave a gap after two streams drain at the receiver.
    This is a trigger heuristic, not a guarantee of idle cycles on a real path.
    """
    counts = [b['count'] for b in spec['foreground_blocks']]
    ready = foreground_ready_times(spec)
    if max(max(row)-min(row) for i,row in enumerate(ready) if counts[i]==max(counts)) > 2*5*max(counts):
        return choose_last(spec)
    return FALLBACK


def delay_masks(spread):
    if spread==0:
        return [ZERO]
    return [tuple(spread if c in mask else 0 for c in range(4))
            for mask in combinations(range(4),2)]


def model_row(job):
    order,k,delays,placements = job
    spec = scenario(order,k,delays)
    lower = endpoint_scores(spec)
    rows = []
    for p in placements:
        model = predict(p,spec)
        if lower[p][0]>model:
            raise ValueError(f'Invalid endpoint lower bound {order} {k} {delays} {p}')
        rows.append(dict(order=order,k=k,delays=' '.join(map(str,delays)),placement=p,
                         bound=lower[p][0],model_cycles=model))
    return rows


def mapped(jobs, workers):
    """Model jobs only. gem5 is always run serially in a separate command."""
    if workers==1:
        for job in jobs:
            yield model_row(job)
    else:
        try:
            from concurrent.futures import InterpreterPoolExecutor as Pool
        except ImportError:
            from concurrent.futures import ProcessPoolExecutor as Pool
        with Pool(max_workers=workers) as pool:
            yield from pool.map(model_row,jobs)
