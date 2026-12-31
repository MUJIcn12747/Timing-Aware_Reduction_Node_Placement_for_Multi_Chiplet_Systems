"""Recheck the six calibration traces, count receive gaps and preserve timing evidence."""
import contextlib
import csv
import io
import json
from itertools import groupby
from pathlib import Path
import re

from calibrate import DESIGNS, HERE, ROOT, PLACEMENT, SENTINEL_START, build_spec, runner, summarize_case
from endpoint_diagnostics import receive_events, write_csv
from traffic import TICKS_PER_CYCLE


def read(path):
    return json.loads(path.read_text(encoding='utf-8'))


def check(ok, error):
    if not ok:
        raise ValueError(error)


def interval_stats(events):
    slots = sorted(t for items in events.values() for t, _, _ in items)
    check(len(slots) == len(set(slots)), 'Multiple flits received at this destination in a cycle')
    runs = []
    for _, group in groupby(enumerate(slots), lambda row: row[1] - row[0]):
        times = [t for _, t in group]
        runs.append((times[0], times[-1]))
    gaps = [(a[1]+1, b[0]-1) for a, b in zip(runs, runs[1:])]
    return runs, gaps


def credit_example(log):
    # Logged times for VC 8 on the horizontal run. Not a hardware-wide constant.
    markers = {
        'previous_tail_grant': r'Router 2 granted outvc 8 at outport West .* PacketId=0 Id=4 ',
        'next_source_head': r'Router\[2\] Consuming:.* PacketId=4 Id=0 ',
        'free_credit_transmission': r'int_links13.credit_link: Transmission will finish at (\d+) .*VC=8 FreeVC=1 ',
        'next_head_grant': r'Router 2 granted outvc 8 at outport West .* PacketId=4 Id=0 '}
    found = {}
    with log.open(encoding='utf-8', errors='replace') as stream:
        for line in stream:
            for key, pattern in markers.items():
                if key in found:
                    continue
                match = re.search(pattern, line)
                if match:
                    found[key] = int(line.split(':', 1)[0]) // TICKS_PER_CYCLE
                    if match.groups():
                        found['free_credit_finish'] = int(match[1]) // TICKS_PER_CYCLE
            if all(k in found for k in markers):
                return found
    raise ValueError('No complete VC 8 reuse sequence in this trace')


def audit(base=HERE / 'calibration_v1'):
    raw = base / 'verified_runs'
    marker = read(raw / 'complete.json')
    check(marker == dict(status='COMPLETE', result_rows=6, unique_gem5_runs=6), 'Incomplete campaign')
    check(read(base / 'driver_fingerprint.json') == {
        'calibration_driver_sha256': runner.digest(HERE / 'calibrate.py'),
        'diagnostic_parser_sha256': runner.digest(HERE / 'endpoint_diagnostics.py')}, 'Driver mismatch')
    plan = read(raw / 'plan.json')['cases']
    old = read(base / 'calibration.json')
    check(old['status'] == 'PASS' and old['measured_runs'] == len(old['rows']) == len(plan) == 6, 'Case count')
    with (base/'calibration.csv').open(encoding='utf-8', newline='') as stream:
        csv_rows = list(csv.DictReader(stream))
    check(len(csv_rows) == 6, 'CSV count')
    binary = read(HERE / 'results_s16_v1/audit.json')['binary_sha256_recorded']
    required = ['traffic.py','strategy.py','splitk.py','verify.py','verify_schedule.py','run_scheduled.py']
    summary, timeline = [], []
    for design, case, row, csv_row in zip(DESIGNS, plan, old['rows'], csv_rows):
        spec = build_spec(*design)
        name = spec['name']
        out = raw / 'runs' / name / PLACEMENT
        fp = read(out / 'input_fingerprint.json')
        versions = fp['versions']
        check(case['name'] == name and fp['placement'] == (out/'placement.txt').read_text().strip() == PLACEMENT, name)
        check(spec == case['spec'] == fp['spec'] == read(out / 'scenario.json')
              == read(base/'profiles'/(name+'.json')), 'Input mismatch '+name)
        check([versions['binary_sha256']] == binary, 'Recorded binary differs from oracle campaign')
        check(versions['scripts'] == {f: runner.digest(ROOT/f) for f in required}
              and runner.digest(HERE/'run.py') == versions['real_workload_runner_sha256'], 'Script mismatch')
        check(read(out/'run_metrics.json')['gem5_return_code'] == 0 and
              'Simulation stop tick: 4096000 Network Tester completed simCycles'
              in (out/'simulation.log').read_text(encoding='utf-8'), 'Bad exit')
        original = read(out / 'scheduled_summary.json')
        with contextlib.redirect_stdout(io.StringIO()):
            measured = runner.verify(out)
        check(original == measured, 'Recomputed summary differs')
        runner.validate_stats(out, measured)
        result, flows = summarize_case(out, spec)
        check(result == row and flows == old['per_flow'][name], 'Raw result mismatch')
        check(all(csv_row[k] == str(v) or float(csv_row[k]) == v for k, v in row.items()), 'CSV mismatch')
        check([t for key, times in measured['injection_cycles'].items() if key.startswith('F:')
               for t in times] == [SENTINEL_START]*12, 'Unexpected verification packet release')
        events = receive_events(out/'trace.log', {(f['src'],0) for f in spec['background']})
        runs, gaps = interval_stats(events)
        check(runs[-1][1] == result['measurement_done_cycle'] < SENTINEL_START, 'Measurement not isolated')
        idle = sum(b-a+1 for a,b in gaps)
        check(runs[0][0] + result['received_flits'] - 1 + idle == runs[-1][1], 'Gap accounting mismatch')
        summary.append(dict(scenario=name, packets=result['packets'], flits=result['received_flits'],
                            first=runs[0][0], last=runs[-1][1], idle=idle,
                            busy_runs=[b-a+1 for a,b in runs], gap_lengths=[b-a+1 for a,b in gaps],
                            gap_intervals=gaps, generation_to_head_mean=result['generation_to_source_head_mean'],
                            last_flow_tails={str(f['source']): f['last_tail_cycle'] for f in flows},
                            trace_sha256=runner.digest(out/'trace.log'),
                            check_packets=12, first_check_generation=SENTINEL_START))
        by_time = {t:src for (src,_), rows in events.items() for t,_,_ in rows}
        timeline.extend(dict(scenario=name, cycle=t, received_flits=int(t in by_time),
                             source=by_time.get(t,'')) for t in range(runs[-1][1]+1))
        print('PASS', name, 'last',runs[-1][1], 'gaps',len(gaps), 'idle cycles',idle)
    vc = credit_example(raw/'runs'/plan[0]['name']/PLACEMENT/'trace.log')
    report = dict(status='PASS', runs=6, measured_packets=sum(r['packets'] for r in summary),
                  measured_flits=sum(r['flits'] for r in summary), verification_packets=72,
                  new_simulations=0, binary_sha256_recorded=binary, binary_rehashed=False,
                  gem5_seconds=sum(r['gem5_seconds'] for r in old['rows']),
                  max_rss_mib=max(r['peak_rss_mib'] for r in old['rows']),
                  horizontal_vc8_example=vc, rows=summary)
    write_csv(base/'receive_cycles.csv', timeline)
    (base / 'audit.json').write_text(json.dumps(report,indent=2)+'\n',encoding='utf-8')
    return report


if __name__ == '__main__':
    print(json.dumps({k:v for k,v in audit().items() if k!='rows'}, indent=2))
