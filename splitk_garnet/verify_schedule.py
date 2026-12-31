"""Verify deterministic foreground/background traffic outputs from scheduled gem5 runs."""
from collections import Counter, defaultdict
import csv
import json
from pathlib import Path
import re
import sys

from traffic import TICKS_PER_CYCLE, chip, foreground_ready_times, route, scheduled_flows, workload

SCHEDULED = re.compile(r"Scheduled class=([FB]) cycle=(\d+) source=(\d+) destination=(\d+)")
FLIT = re.compile(r"PacketId=(\d+)\s+Id=(\d+).*?Size=(\d+)\s+Vnet=(\d+).*?Src Router=(\d+).*?Dest Router=(\d+)")
ROUTER = re.compile(r"Router\[(\d+)\] Consuming:")


def verify(out):
    out = Path(out)
    placement = (out / "placement.txt").read_text().strip()
    spec = json.loads((out / "scenario.json").read_text(encoding="utf-8"))
    scenario = spec.get("name", (out / "scenario.txt").read_text().strip())
    foreground = workload(placement)
    flows = scheduled_flows(placement, spec)
    background = Counter()
    classes = {}
    requested = defaultdict(list)
    expected = Counter()
    for row in flows:
        pair = row['src'], row['dst']
        expected[pair] += row['count']
        classes[pair] = row['kind']
        requested[row['kind'], row['src'], row['dst']].extend(
            row['start'] + i * row['period'] for i in range(row['count']))
        if row['kind'] == 'B':
            background[pair] += row['count']

    scheduled = Counter()
    arrivals = defaultdict(set)
    tails = {}
    packet_pairs = {}
    paths = defaultdict(list)
    injection_cycles = defaultdict(list)
    first_hop_cycles = defaultdict(list)
    link_flits = Counter()
    link_windows = Counter()
    trace = out / "trace.log"
    with trace.open(errors="replace") as trace_stream:
        for line in trace_stream:
            event = SCHEDULED.search(line)
            if event:
                kind, cycle, src, dst = event.groups()
                scheduled[kind, int(src), int(dst), int(cycle)] += 1
                injection_cycles[kind, int(src), int(dst)].append(int(cycle))
            router_event = ROUTER.search(line)
            if not router_event and "Recieved flit:" not in line and "Received flit:" not in line:
                continue
            match = FLIT.search(line)
            if not match:
                raise ValueError("Cannot parse arrival flit: " + line[:200])
            packet, flit, size, vnet, src, dst = map(int, match.groups())
            if size != 5 or vnet != 2 or not 0 <= flit < 5:
                raise ValueError(f"Unexpected packet format for {src}->{dst}")
            if (src, dst) not in classes:
                raise ValueError(f"Unexpected flow {src}->{dst}")
            packet_pairs[packet] = (src, dst)
            if router_event:
                paths[packet, flit].append(int(router_event[1]))
                if flit == 0 and int(router_event[1]) == src:
                    first_hop_cycles[src, dst].append(
                        int(line.split(":", 1)[0]) // TICKS_PER_CYCLE
                    )
            elif "Recieved flit:" in line or "Received flit:" in line:
                if flit in arrivals[packet]:
                    raise ValueError(f'Duplicate flit arrival for packet {packet}, flit {flit}')
                arrivals[packet].add(flit)
            if flit == 4 and not router_event:
                tails[packet] = int(line.split(":", 1)[0])

    generated = Counter()
    for (kind, src, dst, cycle), count in scheduled.items():
        generated[src, dst] += count
        if kind != classes.get((src, dst)):
            raise ValueError(f"Wrong traffic class for {src}->{dst}")
    if generated != expected:
        raise ValueError(f"Generated flow counts mismatch. Expected {expected}, got {generated}")
    for key, cycles in requested.items():
        if any(actual < release for actual, release in
               zip(sorted(injection_cycles[key]), sorted(cycles))):
            raise ValueError(f'Packet generated before its requested release for {key}')

    received = Counter(packet_pairs.values())
    if received != expected:
        raise ValueError(f"Received flow counts mismatch. Expected {expected}, got {received}")
    if len(tails) != sum(expected.values()):
        raise ValueError(f"Expected {sum(expected.values())} packet tails, got {len(tails)}")
    if any(f != set(range(5)) for f in arrivals.values()):
        raise ValueError("Packet missing one or more flits")
    for packet, pair in packet_pairs.items():
        for flit in range(5):
            if paths[packet, flit] != route(*pair):
                raise ValueError(f"Wrong route for packet {packet}, flit {flit}")
            link_flits.update(zip(paths[packet, flit], paths[packet, flit][1:]))

    fg_ids = [pid for pid, pair in packet_pairs.items() if classes[pair] == "F"]
    bg_ids = [pid for pid, pair in packet_pairs.items() if classes[pair] == "B"]
    ready_times = foreground_ready_times(spec)
    foreground_start = min(min(row) for row in ready_times)
    local_ready = max(ready_times[block][int(owner)] for block, owner in enumerate(placement))
    foreground_last_tail = max(tails[pid] for pid in fg_ids) // TICKS_PER_CYCLE
    summary = {
        "placement": placement,
        "scenario": scenario,
        "foreground_packets": len(fg_ids),
        "background_packets": len(bg_ids),
        "foreground_start_cycle": foreground_start,
        "foreground_last_tail_cycle": foreground_last_tail,
        "foreground_local_ready_cycle": local_ready,
        "foreground_collect_done_cycle": max(foreground_last_tail, local_ready),
        "foreground_batch_cycles": max(foreground_last_tail, local_ready) - foreground_start,
        "background_last_tail_cycle": max((tails[pid] for pid in bg_ids), default=0) / TICKS_PER_CYCLE if bg_ids else None,
        "flits_received": 5 * len(packet_pairs),
        "flit_hops": sum(link_flits.values()),
        "cross_chiplet_flit_hops": sum(n for (a, b), n in link_flits.items() if chip(a) != chip(b)),
        "peak_directed_link_flits": max(link_flits.values(), default=0),
        "foreground_block_last_tail_cycles": {
            str(block): max(tails[pid] for pid, pair in packet_pairs.items()
                            if pair in {(x['src'], x['dst']) for x in flows
                                        if x['kind'] == 'F' and x['block'] == block}) / TICKS_PER_CYCLE
            for block in range(4)
        },
        "foreground_flow_tails": {
            f"{src}->{dst}": max(
                tails[pid] for pid, pair in packet_pairs.items() if pair == (src, dst)
            ) / TICKS_PER_CYCLE
            for src, dst in foreground.items()
        },
        "background_flow_tails": {
            f"{src}->{dst}": max(
                tails[pid] for pid, pair in packet_pairs.items() if pair == (src, dst)
            ) / TICKS_PER_CYCLE
            for src, dst in background
        },
        "injection_cycles": {
            f"{kind}:{src}->{dst}": sorted(cycles)
            for (kind, src, dst), cycles in injection_cycles.items()
        },
        "actual_first_hop_cycles": {
            f"{src}->{dst}": sorted(cycles)
            for (src, dst), cycles in first_hop_cycles.items()
        },
    }
    # Router consumption at an upstream router is used as an activity marker.
    # This is not a measurement of the credit queue or exact link occupancy.
    with trace.open(errors='replace') as trace_stream:
        for line in trace_stream:
            router_event = ROUTER.search(line)
            if not router_event:
                continue
            match = FLIT.search(line)
            packet, flit, size, vnet, src, dst = map(int, match.groups())
            path = route(src, dst)
            router = int(router_event[1])
            index = path.index(router)
            if index + 1 < len(path):
                cycle = int(line.split(':', 1)[0]) // TICKS_PER_CYCLE
                link_windows[router, path[index + 1], cycle // 16] += 1
    with (out / 'link_flits.csv').open('w', newline='', encoding='utf-8') as stream:
        writer = csv.writer(stream)
        writer.writerow(['source', 'destination', 'observed_flits'])
        writer.writerows((a, b, n) for (a, b), n in sorted(link_flits.items()))
    with (out / 'link_activity.csv').open('w', newline='', encoding='utf-8') as stream:
        writer = csv.writer(stream)
        writer.writerow(['source', 'destination', 'window_start_cycle', 'upstream_router_flits'])
        writer.writerows((a, b, window * 16, n) for (a, b, window), n in sorted(link_windows.items()))
    (out / "scheduled_summary.json").write_text(json.dumps(summary, indent=2) + "\n")
    print("PASS: scheduled traffic counts and flit arrivals verified")
    print(json.dumps(summary, indent=2))
    return summary


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit("Usage: python3 verify_schedule.py GEM5_OUTPUT_DIRECTORY")
    try:
        verify(sys.argv[1])
    except (OSError, ValueError, KeyError) as exc:
        raise SystemExit("FAIL: " + str(exc))
