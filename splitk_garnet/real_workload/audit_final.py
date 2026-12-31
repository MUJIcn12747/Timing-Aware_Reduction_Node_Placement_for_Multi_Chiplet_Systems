"""Full read-only audit for the 116 timing runs and 68 fixed-placement runs."""
import contextlib
import io
import json
from statistics import mean

from audit_pacing import csvread
from audit_extension import check_run, check, read, runner
from run_timing import OUT, REG, plan, score, DELAYS, simple_bound, write_csv
from timing_policy import MAIN, ORDERS, PLACEMENTS, ZERO, scenario, foreground_ready_times
from timing_study import RING, gain
from verify_fixed_v2 import DEST, FROZEN, design as fixed_design

SHA = 'c7bda8bd23d5edf0985d8878d766505d8c8f278da8dc6f1af4972eb7e6a7b60b'
FIXED_SHA = '95c6a454f08ce8b4c9edb6a8cf8c944f29f08aa1fab66586122dd9b5b4d5796f'


def quiet_check_run(folder, spec, placement, binary):
    with contextlib.redirect_stdout(io.StringIO()):
        return check_run(folder, spec, placement, binary)


def audit_timing_runs(registration):
    rows = csvread(OUT / 'masks.csv')
    predictions = registration['predictions'][:len(rows)]
    check(len(rows) == len(predictions) == 116, 'Expected all 116 timing rows')
    seen, results = set(), []
    for expected, stored in zip(predictions, rows):
        check(all(stored[k] == str(v) for k, v in expected.items()), 'Timing CSV metadata')
        spec = registration['cases'][expected['scenario']]
        placement = expected['placement']
        folder = OUT / 'runs' / expected['scenario'] / placement
        check((expected['scenario'], placement) not in seen, 'Duplicate timing run')
        seen.add((expected['scenario'], placement))
        result = quiet_check_run(folder, spec, placement, registration['binary'])
        check(result['scenario'] == expected['scenario'] and result['placement'] == placement,
              'Timing run identity changed')
        check(result['model_cycles'] == expected['predicted'] == int(stored['model_cycles']),
              'Timing model result changed')
        check(result['gem5_cycles'] == int(stored['gem5_cycles']) and
              result['absolute_error'] == int(stored['absolute_error']) == 0,
              'Timing measurement changed')
        check(stored['trace_sha256'] == result['trace_sha256'], 'Trace hash changed')
        results.append({**expected, **result})
    check(len({r['trace_sha256'] for r in results}) == 116, 'Repeated timing trace')
    check(read(OUT / 'masks.json') == dict(status='MEASURED', **score(results, registration['policy'])),
          'Timing aggregate changed')
    return results


def audit_fixed_runs(registration):
    check(runner.digest(FROZEN) == runner.digest(DEST / 'registration.json') == FIXED_SHA,
          'Fixed plan hash changed')
    check(read(FROZEN) == fixed_design(), 'Fixed-placement registration changed')
    rows = csvread(DEST / 'rank_measurements.csv')
    check(len(rows) == 68, 'Expected 68 fixed-placement additions')
    results = []
    for stored in rows:
        order, placement = stored['order'], stored['placement']
        spec = scenario(order, MAIN)
        check(stored['scenario'] == spec['name'] and int(stored['lower']) == simple_bound(spec, placement),
              'Fixed CSV identity or bound')
        folder = DEST / 'runs' / spec['name'] / placement
        result = quiet_check_run(folder, spec, placement, registration['binary'])
        check(result['model_cycles'] == int(stored['model_cycles']) and
              result['gem5_cycles'] == int(stored['gem5_cycles']) and
              result['absolute_error'] == int(stored['absolute_error']) == 0,
              'Fixed-placement measurement changed')
        check(stored['trace_sha256'] == result['trace_sha256'], 'Fixed trace hash changed')
        results.append({**result, 'order': order})
    check(len({r['trace_sha256'] for r in results}) == 68, 'Repeated fixed trace')
    saved = csvread(DEST / 'rank_bounds.csv')
    bounds = {r['placement']: r for r in saved}
    check(len(saved) == 24 and set(bounds) == set(PLACEMENTS), 'Fixed-placement bound table incomplete')
    best = float(bounds['2301']['mean_lower_bound'])
    check(float(bounds['2301']['mean_measured']) == best and bounds['2301']['optimal'] == '1',
          '2301 is not the measured best fixed placement')
    for placement, row in bounds.items():
        if placement != '2301':
            check(float(row['mean_lower_bound']) > best, 'Unmeasured placement not excluded by lower bound')
            check(row['optimal'] == '0', 'Unexpected fixed-placement winner')
    return results, bounds


def verify_bound_table(timing, fixed, bounds):
    baseline = {(r['order'], r['placement']): int(r['gem5_cycles']) for r in timing
                if tuple(r['delays']) == ZERO}
    check(set(baseline) == {(o,p) for o in ORDERS for p in RING}, 'Missing nominal runs')
    extra = {(r['order'], r['placement']): int(r['gem5_cycles']) for r in fixed}
    check(len(extra) == 68 and not set(extra).intersection(baseline), 'Duplicated runs')
    obs = {**baseline, **extra}
    specs = {o: scenario(o, MAIN) for o in ORDERS}
    detail = []
    for p in PLACEMENTS:
        values = []
        for o in ORDERS:
            spec = specs[o]
            ready = foreground_ready_times(spec)
            # Independently apply the receiver-capacity inequality at each output.
            terms = []
            for b, owner in enumerate(map(int, p)):
                f = spec['foreground_blocks'][b]['count'] * 5
                a, d, e = sorted(t for c,t in enumerate(ready[b]) if c != owner)
                terms.append(max(ready[b][owner], a+3*f-1, d+2*f-1, e+f-1))
            lb = max(terms) - min(map(min,ready))
            check(lb == simple_bound(spec,p), 'Receiver bound mismatch')
            val = obs.get((o,p),lb)
            check(val >= lb, 'Observed run violated receiver bound')
            detail.append(dict(placement=p,order=o,lower=lb,measured=obs.get((o,p),''),
                               used_cycles=val,source='gem5' if (o,p) in obs else 'lower_bound'))
            values.append(val)
        n = sum((o,p) in obs for o in ORDERS)
        row = bounds[p]
        check(int(row['measured']) == n and float(row['mean_lower_bound']) == mean(values),
              'Recomputed mean or coverage changed')
        check((float(row['mean_measured']) == mean(values)) if n==8 else row['mean_measured']=='',
              'Incorrect complete/incomplete status')
    check(sum(r['source']=='gem5' for r in detail) == 100, 'Nominal coverage')
    return detail


def delay_pairs(timing, policy):
    obs = {(tuple(r['delays']), r['order'], r['placement']): int(r['gem5_cycles']) for r in timing}
    keys = {(d,o,p) for d in DELAYS for o in ORDERS for p in ('2301',policy[o])}
    check(len(keys)==84 and keys=={k for k in obs if k[0]!=ZERO}, 'Delayed coverage')
    pairs = []
    for d in DELAYS:
        for o in ORDERS:
            t, f = obs[d,o,policy[o]], obs[d,o,'2301']
            actual = foreground_ready_times(scenario(o, MAIN, d))
            planned = foreground_ready_times(scenario(o, MAIN))
            mae = mean(abs(a-b) for x,y in zip(actual,planned) for a,b in zip(x,y))
            last = max(map(max,actual))
            def latest_local(p):
                return sum(row[int(c)]==last for row,c in zip(actual,p))
            check(mae==325 and sum(row.count(last) for row in actual)==2, 'Delay profile')
            pairs.append(dict(pair=''.join(str(i) for i,v in enumerate(d) if v),order=o,
                              placement=policy[o],fixed_cycles=f,temporal_cycles=t,saved_cycles=f-t,
                              mae=mae,origin=min(map(min,actual)),last_ready=last,
                              fixed_latest_local=latest_local('2301'),timing_latest_local=latest_local(policy[o])))
    return pairs


def main():
    registration = read(REG)
    check(runner.digest(REG) == runner.digest(OUT / 'registered.json') == SHA, 'Timing registration hash')
    check(registration == plan(), 'Timing plan changed')
    timing = audit_timing_runs(registration)
    fixed, bounds = audit_fixed_runs(registration)
    detail = verify_bound_table(timing, fixed, bounds)
    pairs = delay_pairs(timing, registration['policy'])
    both = timing + fixed
    check(len({r['trace_sha256'] for r in both})==184, 'Duplicate traces across archives')
    mismatches = {key:sum(r[key] for r in both) for key in
                  ('mismatched_source_head_slots','mismatched_receive_slots','mismatched_flow_finishes')}
    check(not any(mismatches.values()), 'Event timing mismatch')
    f,t = (mean(r[key] for r in pairs) for key in ('fixed_cycles','temporal_cycles'))
    check(gain(f,t)==read(OUT/'masks.json')['all_delays']['gain_pct'], 'Delay summary mismatch')
    report = dict(
        status='PASS',
        timing_plan_sha256=SHA, fixed_plan_sha256=FIXED_SHA,
        measured_nominal=sum(r['source']=='gem5' for r in detail),
        lower_bound_only=sum(r['source']=='lower_bound' for r in detail),
        measured_delayed=84, delay_pairs=len(pairs), delayed_gain_pct=gain(f,t),
        gem5_seconds=sum(r['gem5_elapsed_seconds'] for r in both),
        flow_count=sum(r['flow_count'] for r in both), **mismatches,
        timing_runs=len(timing),
        fixed_additional_runs=len(fixed),
        total_distinct_traces=len({r['trace_sha256'] for r in timing + fixed}),
        timing_batch_exact=sum(r['absolute_error'] == 0 for r in timing),
        fixed_batch_exact=sum(r['absolute_error'] == 0 for r in fixed),
        timing_trace_mib=sum(r['trace_bytes'] for r in timing) / 2**20,
        fixed_trace_mib=sum(r['trace_bytes'] for r in fixed) / 2**20,
        peak_rss_mib=max(r['gem5_peak_rss_kib'] for r in timing + fixed) / 1024,
        fixed_winner='2301',
        fixed_winner_mean_cycles=float(bounds['2301']['mean_measured']),
        smallest_excluded_lower_bound=min(
            float(row['mean_lower_bound']) for placement, row in bounds.items() if placement != '2301'),
        measured_source_head_slots=sum(r['source_head_slots'] for r in timing + fixed),
        measured_receive_slots=sum(r['receive_slots'] for r in timing + fixed),
    )
    out = OUT / 'audit_final'
    out.mkdir(exist_ok=True)
    write_csv(out/'bounds_by_order.csv',detail)
    write_csv(out/'delay_pairs.csv',pairs)
    (out / 'audit.json').write_text(json.dumps(report, indent=2) + '\n', encoding='utf-8')
    print(json.dumps(report, indent=2))


if __name__ == '__main__':
    main()
