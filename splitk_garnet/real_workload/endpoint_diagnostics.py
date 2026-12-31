"""Extract terminal receiving events from existing traces without new simulation."""
import argparse
from collections import Counter, defaultdict
import csv
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
from traffic import TICKS_PER_CYCLE, scheduled_flows
from verify_schedule import FLIT


def receive_events(path, pairs):
    """Return (cycle, packet_id, flit_id) receiving events per selected flow."""
    events, seen = defaultdict(list), set()
    with path.open(errors='replace') as stream:
        for line in stream:
            if 'Recieved flit:' not in line and 'Received flit:' not in line:
                continue
            match = FLIT.search(line)
            if not match:
                raise ValueError('Unparseable receiving event')
            packet, flit, size, vnet, src, dst = map(int, match.groups())
            if (src, dst) not in pairs:
                continue
            if size != 5 or vnet != 2 or not 0 <= flit < 5:
                raise ValueError('Unexpected packet format')
            if (packet, flit) in seen:
                raise ValueError('Duplicate receiving event')
            seen.add((packet, flit))
            tick = int(line.split(':', 1)[0])
            if tick % TICKS_PER_CYCLE:
                raise ValueError('Receiving event is off the configured cycle grid')
            events[src, dst].append((tick // TICKS_PER_CYCLE, packet, flit))
    if set(events) != set(pairs):
        raise ValueError('Missing flow in receiving events')
    for pair, rows in events.items():
        packets = defaultdict(set)
        for _, packet, flit in rows:
            packets[packet].add(flit)
        if any(flits != set(range(5)) for flits in packets.values()):
            raise ValueError('Incomplete packet at destination ' + str(pair))
    return dict(events)


def destination_rows(events):
    destinations = defaultdict(list)
    for (_, dst), rows in events.items():
        destinations[dst].extend(rows)
    result = []
    for dst, rows in sorted(destinations.items()):
        cycles = Counter(cycle for cycle, _, _ in rows)
        first, last = min(cycles), max(cycles)
        span = last - first + 1
        result.append(dict(destination=dst, packets=len({p for _, p, _ in rows}),
                           received_flits=len(rows), first_receive_cycle=first,
                           last_receive_cycle=last, receive_span_cycles=span,
                           max_received_flits_per_cycle=max(cycles.values()),
                           active_receive_cycles=len(cycles),
                           active_cycle_fraction=len(cycles) / span,
                           mean_received_flits_per_cycle=len(rows) / span))
    return result


def write_csv(path, rows):
    if not rows:
        raise ValueError('No diagnostic records')
    with path.open('w', newline='', encoding='utf-8') as stream:
        writer = csv.DictWriter(stream, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


def diagnose(folder):
    audit = json.loads((folder / 'audit.json').read_text(encoding='utf-8'))
    if audit['status'] != 'PASS' or audit['validated_unique_runs'] != 48:
        raise ValueError('Run the 48-run raw-output audit first')
    plan = json.loads((folder / 'plan.json').read_text(encoding='utf-8'))
    records = []
    for case in plan['cases']:
        for placement in sorted({r['placement'] for r in case['requests']}):
            out = folder / 'runs' / case['name'] / placement
            flows = scheduled_flows(placement, case['spec'])
            if any(f['kind'] != 'F' for f in flows):
                raise ValueError('This campaign diagnostic expects foreground traffic only')
            events = receive_events(out / 'trace.log', {(f['src'], f['dst']) for f in flows})
            for flow in flows:
                if len(events[flow['src'], flow['dst']]) != 5 * flow['count']:
                    raise ValueError('Receiving-event count disagrees with input')
            records.extend(dict(scenario=case['name'], placement=placement, **row)
                           for row in destination_rows(events))
        print('PASS destination events', case['name'], flush=True)
    report = dict(status='PASS', new_simulations=0, unique_runs=48,
                  destination_records=len(records),
                  max_observed_flits_per_destination_cycle=max(
                      r['max_received_flits_per_cycle'] for r in records),
                  note='Counts terminal receiving events. Active-cycle fraction is not exact '
                       'link occupancy, NI queue utilization, or isolated causal attribution.',
                  records=records)
    write_csv(folder / 'endpoint_diagnostics.csv', records)
    (folder / 'endpoint_diagnostics.json').write_text(json.dumps(report, indent=2) + '\n', encoding='utf-8')
    return report


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--input', type=Path, default=HERE / 'results_s16_v1')
    args = parser.parse_args()
    report = diagnose(args.input.expanduser().resolve())
    print(json.dumps({k: v for k, v in report.items() if k != 'records'}, indent=2))
