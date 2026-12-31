"""Serial, resumable Garnet evaluation of model-derived operator traffic."""
import argparse
import csv
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import sys

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(ROOT))
from strategy import PLACEMENTS, choose, predict, volume_score
from traffic import scheduled_flows
from verify import check_config
from verify_schedule import verify


def digest(path):
    hasher = hashlib.sha256()
    with path.open('rb') as stream:
        while chunk := stream.read(1024 * 1024):
            hasher.update(chunk)
    return hasher.hexdigest()


def make_plan(profiles, stage='smoke', layout='stripes', phases=None,
              placement='0123', include_legacy=False):
    phases = phases or ['cyclic', 'cyclic_reverse']
    manifest = json.loads((profiles / 'manifest.json').read_text(encoding='utf-8'))
    cases = []
    for row in manifest['profiles']:
        if row['layout'] != layout or row['phase'] not in phases:
            continue
        path = profiles / row['path']
        if digest(path) != row['sha256']:
            raise ValueError(f'Profile changed since manifest generation, regenerate profiles before running {path}')
        spec = json.loads(path.read_text(encoding='utf-8'))
        policies = ['round_robin', 'volume', 'temporal_finish']
        if include_legacy:
            policies.append('temporal')
        requests = []
        if stage == 'one':
            requests.append(dict(policy='manual', placement=placement, tie_count=1, role='manual'))
        else:
            for policy in policies:
                selection = choose(policy, spec)
                selected, ties = (selection, 1) if policy == 'round_robin' else selection[:2]
                requests.append(dict(policy=policy, placement=selected, tie_count=ties, role='policy'))
        if stage == 'oracle':
            requests.extend(dict(policy='oracle', placement=p, tie_count=1, role='oracle') for p in PLACEMENTS)
        cases.append(dict(name=spec['name'], path=str(path.resolve()), spec=spec, requests=requests))
    if not cases:
        raise ValueError('No profiles matched the requested layout and phases')
    return cases


def validate_stats(out, summary):
    check_config(out)
    stats = {}
    for line in (out / 'stats.txt').read_text(encoding='utf-8').splitlines():
        if line.startswith('system.ruby.network.'):
            key, value, *_ = line.split()
            try:
                stats[key.removeprefix('system.ruby.network.')] = float(value)
            except ValueError:
                continue  # Histogram display rows are not scalar statistics.
    packets = summary['foreground_packets'] + summary['background_packets']
    expected = {'packets_injected::total': packets, 'packets_received::total': packets,
                'flits_injected::total': 5 * packets, 'flits_received::total': 5 * packets,
                'int_link_utilization': summary['flit_hops']}
    for key, value in expected.items():
        if stats.get(key) != value:
            raise ValueError(f'Network statistic {key} expected {value}, got {stats.get(key)}')


def summarize(out, rows, cases):
    fields = ['scenario', 'policy', 'role', 'placement', 'tie_count', 'batch_cycles',
              'last_tail_cycle', 'predicted_finish_cycle', 'foreground_packets',
              'flit_hops', 'cross_chiplet_flit_hops', 'peak_link_flits',
              'host_seconds', 'peak_rss_mib', 'output']
    with (out / 'results.csv').open('w', newline='', encoding='utf-8') as stream:
        writer = csv.DictWriter(stream, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)
    lines = ['# ResNet-50 operator Garnet results', '',
             'These measurements cover scheduled partial-sum communication and local readiness. '
             'They exclude arithmetic reduction cost, full DNN execution and output redistribution.', '']
    structured = {}
    for case in cases:
        group = [row for row in rows if row['scenario'] == case['name']]
        oracle = [row for row in group if row['role'] == 'oracle']
        lines += ['## ' + case['name'], '',
                  '| Policy | Placement | Score ties | Measured batch cycles |',
                  '| --- | --- | ---: | ---: |']
        for row in group:
            if row['role'] != 'oracle':
                lines.append(f"| {row['policy']} | {row['placement']} | {row['tie_count']} | {row['batch_cycles']} |")
        result = dict(completed_oracle_placements=len(oracle))
        if len(oracle) == 24:
            best = min(row['batch_cycles'] for row in oracle)
            worst = max(row['batch_cycles'] for row in oracle)
            best_volume = min(volume_score(p, case['spec']) for p in PLACEMENTS)
            volume_tied = [row for row in oracle if volume_score(row['placement'], case['spec']) == best_volume]
            volume_times = [row['batch_cycles'] for row in volume_tied]
            result.update(best_cycles=best, worst_cycles=worst,
                          best_placements=[row['placement'] for row in oracle if row['batch_cycles'] == best],
                          volume_optimal_tie_count=len(volume_tied),
                          volume_optimal_min_cycles=min(volume_times),
                          volume_optimal_mean_cycles=sum(volume_times) / len(volume_times),
                          volume_optimal_max_cycles=max(volume_times),
                          policy_regret_cycles={row['policy']: row['batch_cycles'] - best
                                                for row in group if row['role'] == 'policy'})
            lines += ['', f'All 24 placements completed. Measured range is {best:g} to {worst:g} cycles.',
                      f'The {len(volume_tied)} placements tied under the complete volume score have measured times '
                      f'from {min(volume_times):g} to {max(volume_times):g} cycles, with mean {sum(volume_times)/len(volume_times):.2f}.',
                      'Comparisons against the volume policy must report this tied-set range. '
                      'A benefit over its lexicographic representative alone establishes a tie-breaking benefit.']
        else:
            lines += ['', 'The 24-placement measured reference is incomplete. No optimality or tie-set claim is made.']
        structured[case['name']] = result
        lines.append('')
    (out / 'analysis.md').write_text('\n'.join(lines), encoding='utf-8')
    (out / 'analysis.json').write_text(json.dumps(structured, indent=2) + '\n', encoding='utf-8')


def execute(profiles, out, gem5, cases, dry_run=False):
    out.mkdir(parents=True, exist_ok=True)
    planned_requests = sum(len(case['requests']) for case in cases)
    unique_runs = sum(len({r['placement'] for r in case['requests']}) for case in cases)
    plan = dict(status='PLANNED_ONLY' if dry_run else 'RUN_REQUESTED',
                serial=True, policy_requests=planned_requests, unique_gem5_runs=unique_runs,
                profile_directory=str(profiles), cases=cases)
    (out / 'plan.json').write_text(json.dumps(plan, indent=2) + '\n', encoding='utf-8')
    print(f'{planned_requests} result rows, {unique_runs} unique gem5 runs, executed serially.', flush=True)
    print(f'Output disk currently has {shutil.disk_usage(out).free / 2**30:.1f} GiB free.', flush=True)
    if dry_run:
        print('DRY RUN complete. No simulation results were generated.')
        return
    binary = gem5 / 'build/NULL/gem5.opt'
    if not binary.is_file():
        raise ValueError(f'Missing binary {binary}')
    version_files = [ROOT / name for name in ('traffic.py', 'strategy.py', 'splitk.py',
                                             'verify.py', 'verify_schedule.py', 'run_scheduled.py')]
    versions = dict(binary_sha256=digest(binary), scripts={path.name: digest(path) for path in version_files},
                    real_workload_runner_sha256=digest(Path(__file__)))
    (out / 'complete.json').write_text(json.dumps(dict(status='IN_PROGRESS', requested_rows=planned_requests,
                                                     requested_unique_runs=unique_runs), indent=2) + '\n', encoding='utf-8')
    rows, finished = [], 0
    for case in cases:
        cached = {}
        for request in case['requests']:
            placement = request['placement']
            target = out / 'runs' / case['name'] / placement
            target.mkdir(parents=True, exist_ok=True)
            fingerprint = dict(versions=versions, spec=case['spec'], placement=placement)
            fingerprint_path = target / 'input_fingerprint.json'
            if fingerprint_path.is_file() and json.loads(fingerprint_path.read_text(encoding='utf-8')) != fingerprint:
                raise ValueError(f'Inputs or executable changed for {target}. Use a new output directory.')
            if not fingerprint_path.is_file() and (target / 'scheduled_summary.json').is_file():
                raise ValueError(f'Existing result has no reproducibility fingerprint at {target}. Use a new output directory.')
            fingerprint_path.write_text(json.dumps(fingerprint, indent=2) + '\n', encoding='utf-8')
            if placement not in cached:
                finished += 1
                print(f'[{finished}/{unique_runs}] {case["name"]} {placement}', flush=True)
                if not (target / 'scheduled_summary.json').is_file():
                    command = [sys.executable, str(ROOT / 'run_scheduled.py'), '--gem5', str(gem5),
                               '--placement', placement, '--traffic-json', case['path'], '--output', str(target)]
                    with (target / 'driver.log').open('w', encoding='utf-8') as log:
                        completed = subprocess.run(command, stdout=log, stderr=subprocess.STDOUT, cwd=ROOT)
                    if completed.returncode:
                        raise ValueError(f'gem5 or trace validation failed. See {target / "driver.log"}')
                # Revalidate the raw trace on resume, without flooding the terminal.
                import contextlib
                import io
                with contextlib.redirect_stdout(io.StringIO()):
                    measured = verify(target)
                validate_stats(target, measured)
                cached[placement] = measured
            measured = cached[placement]
            metrics = json.loads((target / 'run_metrics.json').read_text(encoding='utf-8'))
            rows.append(dict(scenario=case['name'], policy=request['policy'], role=request['role'],
                             placement=placement, tie_count=request['tie_count'],
                             batch_cycles=measured['foreground_batch_cycles'],
                             last_tail_cycle=measured['foreground_last_tail_cycle'],
                             predicted_finish_cycle=predict(placement, case['spec'])[1],
                             foreground_packets=measured['foreground_packets'], flit_hops=measured['flit_hops'],
                             cross_chiplet_flit_hops=measured['cross_chiplet_flit_hops'],
                             peak_link_flits=measured['peak_directed_link_flits'],
                             host_seconds=metrics['gem5_elapsed_seconds'],
                             peak_rss_mib=metrics.get('gem5_peak_rss_kib', 0) / 1024,
                             output=str(target)))
            summarize(out, rows, cases)
    (out / 'complete.json').write_text(json.dumps(dict(status='COMPLETE', result_rows=len(rows),
                                                     unique_gem5_runs=unique_runs), indent=2) + '\n', encoding='utf-8')
    print('PASS. All requested runs, packet counts, paths, topology and network statistics verified.')


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--profiles', type=Path, default=HERE / 'profiles_s16')
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--gem5', type=Path, default=Path.home() / 'gem5')
    parser.add_argument('--stage', choices=('one', 'smoke', 'oracle'), default='smoke')
    parser.add_argument('--layout', choices=('quadrants', 'stripes'), default='stripes')
    parser.add_argument('--phase', action='append', choices=('sync', 'staggered', 'cyclic', 'cyclic_reverse'))
    parser.add_argument('--placement', default='0123', choices=PLACEMENTS)
    parser.add_argument('--include-legacy', action='store_true')
    parser.add_argument('--dry-run', action='store_true')
    args = parser.parse_args()
    try:
        cases = make_plan(args.profiles.resolve(), args.stage, args.layout, args.phase,
                          args.placement, args.include_legacy)
        execute(args.profiles.resolve(), args.output.resolve(), args.gem5.expanduser().resolve(), cases, args.dry_run)
    except (OSError, ValueError, KeyError) as exc:
        raise SystemExit('FAIL ' + str(exc))


if __name__ == '__main__':
    main()
