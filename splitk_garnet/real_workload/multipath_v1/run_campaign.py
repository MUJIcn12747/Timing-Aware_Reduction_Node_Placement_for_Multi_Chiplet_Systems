"""Run staged XY versus TABLE minimal-multipath Garnet experiments."""
import argparse
from datetime import datetime
import json
from pathlib import Path
import shutil
import subprocess
import sys
import os
import tempfile
import gzip
from concurrent.futures import ThreadPoolExecutor

from common import HERE, PROJECT, STAGES, case_list, campaign_id
from audit_run import analyze_run, input_fingerprint, sha256_file

GEM5_CONFIG = PROJECT / 'splitk.py'


def immutable_write(path, content):
    """Create a file once, or accept an identical existing file without rewriting it."""
    path.parent.mkdir(parents=True, exist_ok=True)
    try:
        with path.open('x', encoding='utf-8') as stream:
            stream.write(content)
        return 'created'
    except FileExistsError:
        if path.read_text(encoding='utf-8') != content:
            raise RuntimeError(f'Existing file differs and was left unchanged: {path}')
        return 'verified'


def claim_attempt_directory(base, attempt):
    """Atomically claim a fresh output directory, or return None if occupied."""
    candidate = base if attempt == 0 else base.with_name(base.name+f'_attempt_{attempt:02d}')
    try:
        candidate.mkdir(parents=True, exist_ok=False)
    except FileExistsError:
        return None
    return candidate


def input_texts(case):
    case_only = {k:v for k,v in case.items() if k != 'scenario'}
    return (json.dumps(case_only, indent=2)+'\n',
            json.dumps(case['scenario'], indent=2)+'\n')


def validate_fresh_output(output_dir):
    """Require an exclusively claimed folder with exactly its planned inputs."""
    allowed_inputs = {'case.json', 'scenario.json'}
    existing_entries = {entry.name for entry in output_dir.iterdir()}
    if not allowed_inputs.issubset(existing_entries) or existing_entries - allowed_inputs or \
            not all((output_dir/name).is_file() for name in allowed_inputs):
        raise RuntimeError(f'Refusing to start gem5 unless the output location contains only its two planned input files: {output_dir}')


def execute(command, cwd, log_path, timeout):
    log_path.parent.mkdir(parents=True, exist_ok=True)
    output_dir = log_path.parent
    trace_path = log_path.parent/'trace.log'
    validate_fresh_output(output_dir)
    if log_path.exists() or trace_path.exists():
        raise RuntimeError(f'Refusing to start gem5 in a location with an existing simulation or trace log: {output_dir}')
    print('+', ' '.join(map(str, command)), flush=True)
    # Exclusive creation makes it impossible for this helper to truncate an old log.
    with log_path.open('x', encoding='utf-8', errors='replace') as log:
        try:
            proc = subprocess.run(command, cwd=cwd, stdout=log,
                                  stderr=subprocess.STDOUT, text=True,
                                  errors='replace', timeout=timeout)
        except subprocess.TimeoutExpired:
            raise RuntimeError(f'gem5 timed out after {timeout}s. See {log_path}')
    if proc.returncode:
        raise RuntimeError(f'gem5 returned {proc.returncode}. See {log_path}')


def verify_binary(gem5):
    binary = gem5 / 'build/NULL/gem5.opt'
    if not binary.is_file():
        raise FileNotFoundError(f'Missing Garnet_standalone binary {binary}')
    if not (gem5/'configs/example/garnet_synth_traffic.py').is_file():
        raise FileNotFoundError(f'Not a gem5 source root: {gem5}')
    return binary


def simulate(command, gem5, out, timeout):
    """Optional WSL-local trace buffering, with create-only archiving on the host."""
    parent = os.environ.get('GARNET_TRACE_TMP')
    if not parent:
        return execute(command, gem5, out/'simulation.log', timeout)
    parent = Path(parent).resolve(strict=True)
    if shutil.disk_usage(parent).free < 128 * 1024**2:
        raise RuntimeError('Insufficient temporary space for a trace')
    private = Path(tempfile.mkdtemp(dir=parent, prefix='splitk-trace-'))
    scratch = private/'trace.log'
    command[command.index('--debug-file=trace.log')] = '--debug-file=' + str(scratch)
    try:
        execute(command, gem5, out/'simulation.log', timeout)
    finally:
        if scratch.is_file():
            compress = os.environ.get('GARNET_GZIP') == '1'
            target = out/('trace.log.gz' if compress else 'trace.log')
            with scratch.open('rb') as source, (gzip.open(target,'xb',compresslevel=2) if compress else target.open('xb')) as dest:
                shutil.copyfileobj(source, dest, length=1024**2)
            if sha256_file(target) != sha256_file(scratch):
                raise RuntimeError(f'Trace copy failed. Preserved original at {scratch}')
            scratch.unlink()
        private.rmdir()


def main():
    parser = argparse.ArgumentParser(description='Run a multi-path Garnet campaign')
    parser.add_argument('--stage', choices=STAGES, required=True)
    parser.add_argument('--jobs', type=int, default=int(os.getenv('GARNET_JOBS','1')), choices=range(1,9))
    parser.add_argument('--gem5', type=Path, default=Path.home()/'gem5')
    parser.add_argument('--repeats', type=int, default=1,
                        help='fresh gem5 process repetitions per case, default 1')
    parser.add_argument('--limit', type=int, help='run only the first N cases for a command check')
    parser.add_argument('--dry-run', action='store_true')
    parser.add_argument('--timeout', type=int, default=900)
    args = parser.parse_args()
    if args.repeats < 1 or args.timeout < 1:
        parser.error('--repeats and --timeout must be positive')
    gem5 = args.gem5.expanduser().resolve()
    binary = verify_binary(gem5)
    cases = case_list(args.stage)
    if args.limit is not None:
        if args.limit < 1:
            parser.error('--limit must be positive')
        cases = cases[:args.limit]

    estimated_bytes = len(cases)*args.repeats*32*(1024**2) + 256*(1024**2)
    free_bytes = shutil.disk_usage(HERE).free
    if not args.dry_run and free_bytes < estimated_bytes:
        raise RuntimeError(f'Need about {estimated_bytes/(1024**3):.2f} GiB free for this stage, '
                           f'but only {free_bytes/(1024**3):.2f} GiB is available')

    run_root = HERE/'runs'/args.stage/campaign_id(args.stage)
    print(f'Stage {args.stage}: {len(cases)} unique cases × {args.repeats} fresh process(es)')
    print('Immutable campaign directory:', run_root)
    def run_case(item):
        case_index, case = item
        algorithm = 1 if case['routing'] == 'xy' else 0
        for repeat in range(args.repeats):
            base = (run_root/case['order']/case['placement']/case['routing']/f'rep_{repeat:02d}')
            prefix = f'[{case_index}/{len(cases)}] {case["order"]} {case["placement"]} {case["routing"]} repeat={repeat}'
            if args.dry_run:
                scenario_path = base/'scenario.json'
                command = [str(binary), '-d', str(base),
                           '--debug-flags=RubyNetwork,GarnetSyntheticTraffic',
                           '--debug-file=trace.log', str(GEM5_CONFIG),
                           '--placement', case['placement'], '--traffic-json', str(scenario_path),
                           '--topology', 'Mesh_XY', '--routing-algorithm', str(algorithm)]
                if algorithm == 0:
                    command.append('--equal-link-weights')
                if 'vcs' in case:
                    command.extend(['--vcs-per-vnet', str(case['vcs'])])
                if 'depth' in case:
                    command.extend(['--splitk-data-depth', str(case['depth'])])
                print(prefix, '+', ' '.join(command))
                continue

            case_content, scenario_content = input_texts(case)
            out = None
            summary = None
            for attempt in range(1000):
                candidate = base if attempt == 0 else base.with_name(base.name+f'_attempt_{attempt:02d}')
                claimed = claim_attempt_directory(base, attempt)
                if claimed is not None:
                    out = claimed
                    break

                summary_path = candidate/'summary.json'
                trace_path = candidate/('trace.log.gz' if (candidate/'trace.log.gz').is_file() else 'trace.log')
                if summary_path.is_file() and trace_path.is_file():
                    try:
                        old = json.loads(summary_path.read_text(encoding='utf-8'))
                    except (OSError, ValueError) as exc:
                        print(prefix, 'preserving unreadable existing summary', candidate, str(exc))
                        continue
                    if old.get('input_fingerprint') == input_fingerprint(case):
                        try:
                            summary = analyze_run(candidate, case, repeat)
                            print(prefix, 'existing result rechecked without rerun',
                                  summary['batch_cycles'], 'cycles')
                            break
                        except (OSError, KeyError, RuntimeError, ValueError) as exc:
                            print(prefix, 'preserving invalid existing attempt', candidate, str(exc))
                    continue

                raw_names = ('simulation.log', trace_path.name, 'stats.txt', 'config.ini')
                has_simulation_output = any((candidate/name).exists() for name in raw_names)
                if has_simulation_output:
                    # A completed gem5 run whose analysis was interrupted can be recovered
                    # into the same directory. Any failed or partial run stays untouched.
                    if all((candidate/name).is_file() for name in raw_names):
                        try:
                            immutable_write(candidate/'case.json', case_content)
                            immutable_write(candidate/'scenario.json', scenario_content)
                            summary = analyze_run(candidate, case, repeat)
                            print(prefix, 'existing raw run audited without rerun',
                                  summary['batch_cycles'], 'cycles')
                            break
                        except (OSError, KeyError, RuntimeError, ValueError) as exc:
                            print(prefix, 'preserving incomplete or invalid attempt', candidate, str(exc))
                    continue

                # Even input-only folders may belong to a concurrent process that
                # has not launched gem5 yet. Preserve them and allocate a fresh attempt.
                continue
            if summary is not None:
                continue
            if out is None:
                raise RuntimeError(f'No safe attempt directory available for {prefix}')

            immutable_write(out/'case.json', case_content)
            immutable_write(out/'scenario.json', scenario_content)
            scenario_path = out/'scenario.json'
            command = [str(binary), '-d', str(out),
                       '--debug-flags=RubyNetwork,GarnetSyntheticTraffic',
                       '--debug-file=trace.log', str(GEM5_CONFIG),
                       '--placement', case['placement'], '--traffic-json', str(scenario_path),
                       '--topology', 'Mesh_XY', '--routing-algorithm', str(algorithm)]
            if algorithm == 0:
                command.append('--equal-link-weights')
            if 'vcs' in case:
                command.extend(['--vcs-per-vnet', str(case['vcs'])])
            if 'depth' in case:
                command.extend(['--splitk-data-depth', str(case['depth'])])
            print(prefix, 'new immutable attempt', out, flush=True)
            simulate(command, gem5, out, args.timeout)
            summary = analyze_run(out, case, repeat)
            if args.stage == 'smoke' and case['routing'] == 'table' and \
                    summary['flows_with_multiple_routes'] == 0:
                raise RuntimeError('TABLE mode did not realize an alternate route in the smoke test. '
                                   'The raw run remains preserved. Inspect config.ini and trace.log.')
            immutable_write(out/'gem5_command.json', json.dumps({
                'binary': str(binary), 'gem5_root': str(gem5), 'command': command,
                'routing_algorithm': algorithm,
                'analysis_time': datetime.now().isoformat(timespec='seconds'),
            }, indent=2)+'\n')
            print('  PASS packets', summary['received_packets'],
                  'routes', summary['unique_packet_routes'],
                  'multi-route flows', summary['flows_with_multiple_routes'],
                  'batch', summary['batch_cycles'], 'cycles', flush=True)
    with ThreadPoolExecutor(max_workers=args.jobs) as pool:
        for _ in pool.map(run_case, enumerate(cases, 1)):
            pass
    print(f'Complete immutable stage output: {run_root}')


if __name__ == '__main__':
    try:
        main()
    except (OSError, KeyError, RuntimeError, ValueError, AssertionError) as exc:
        sys.exit('FAIL: ' + str(exc))
