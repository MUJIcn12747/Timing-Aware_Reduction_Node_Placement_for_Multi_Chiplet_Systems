"""Placement selectors and a coarse cycle-based predictor for scheduled Garnet traffic."""
from collections import Counter, defaultdict
from heapq import heappop, heappush
from itertools import permutations
from pathlib import Path
import json

from traffic import chip, foreground_ready_times, route, scheduled_flows, workload

PLACEMENTS = ["".join(p) for p in permutations("0123")]
SERVICE_CYCLES_PER_PACKET = 5


def traffic_flows(placement, spec):
    return [(x['src'], x['dst'], x['start'], x['count'], x['period'], x['kind'])
            for x in scheduled_flows(placement, spec)]


def injection_events(placement, spec):
    requested = []
    for src, dst, start, count, period, kind in traffic_flows(placement, spec):
        requested.extend((start + i * period, 0 if kind == "F" else 1, src, dst, kind)
                         for i in range(count))
    next_cycle = defaultdict(int)
    events = []
    for requested_cycle, priority, src, dst, kind in sorted(requested):
        cycle = max(requested_cycle, next_cycle[src])
        events.append((cycle, src, dst, kind))
        next_cycle[src] = cycle + 1
    return events


def volume_score(placement, spec):
    counts = Counter()
    for s, d, start, n, period, kind in traffic_flows(placement, spec):
        path = route(s, d)
        for _ in range(n):
            counts.update(zip(path, path[1:]))
    return (max(counts.values(), default=0),
            sum(value * value for value in counts.values()))


def predict(placement, spec):
    events = []
    seq = 0
    for start, s, d, kind in injection_events(placement, spec):
        seq += 1
        heappush(events, (start, seq, s, d, 0, kind))
    link_free = defaultdict(int)
    max_wait = 0
    total_wait = 0
    fg_done = []
    while events:
        ready, pid, src, dst, hop, kind = heappop(events)
        path = route(src, dst)
        edge = (path[hop], path[hop + 1])
        service_start = max(ready, link_free[edge])
        wait = service_start - ready
        max_wait = max(max_wait, wait)
        total_wait += wait
        link_free[edge] = service_start + SERVICE_CYCLES_PER_PACKET
        link_delay = 1 if chip(edge[0]) == chip(edge[1]) else 4
        next_ready = link_free[edge] + link_delay + 1
        if hop + 2 < len(path):
            heappush(events, (next_ready, pid, src, dst, hop + 1, kind))
        elif kind == "F":
            fg_done.append(next_ready)
    ready_times = foreground_ready_times(spec)
    local_ready = max(ready_times[block][int(owner)] for block, owner in enumerate(placement))
    return max_wait, max(max(fg_done, default=0), local_ready), total_wait


def choose(placement_policy, spec):
    if placement_policy == "round_robin":
        return "0123"
    scores = {}
    for placement in PLACEMENTS:
        if placement_policy == "volume":
            scores[placement] = volume_score(placement, spec)
        elif placement_policy == "temporal":
            scores[placement] = predict(placement, spec)
        elif placement_policy == "temporal_finish":
            wait, finish, total_wait = predict(placement, spec)
            scores[placement] = (finish, wait, total_wait, *volume_score(placement, spec))
        else:
            raise ValueError("Unknown policy " + placement_policy)
    best_score = min(scores.values())
    tied = sorted(p for p, score in scores.items() if score == best_score)
    return tied[0], len(tied), best_score


def main():
    import argparse
    p = argparse.ArgumentParser()
    p.add_argument("--scenario-json", type=Path, required=True)
    p.add_argument("--policy", choices=("round_robin", "volume", "temporal", "temporal_finish"), required=True)
    a = p.parse_args()
    spec = json.loads(a.scenario_json.read_text(encoding="utf-8"))
    if a.policy == "round_robin":
        print(json.dumps({"policy": a.policy, "placement": "0123", "tie_count": 1}))
    else:
        placement, ties, score = choose(a.policy, spec)
        print(json.dumps({"policy": a.policy, "placement": placement,
                          "tie_count": ties, "score": score}))


if __name__ == "__main__":
    main()
