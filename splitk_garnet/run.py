"""Run from Ubuntu using python3 splitk_garnet/run.py."""
import argparse
from datetime import datetime
import json
from pathlib import Path
import re
import shutil
import subprocess
import sys

sys.dont_write_bytecode = True
from traffic import chip, expected_load, route, workload
from verify import analyze

HERE = Path(__file__).resolve().parent
BINARY = 'build/NULL/gem5.opt'
CONFIG = 'build/NULL/gem5.build/config'


def run_command(command, root, log, verbose=False):
    print('+', ' '.join(str(s) for s in command), flush=True)
    with log.open('a', encoding='utf-8') as file:
        proc = subprocess.Popen(command, cwd=root, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                text=True, errors='replace')
        for line in proc.stdout:
            file.write(line)
            if verbose:
                print(line, end='', flush=True)
        if proc.wait():
            raise RuntimeError(f'Command failed ({proc.returncode}). See {log}')


def probe(root, out, name):
    log = out / (name + '.log')
    run_command([BINARY, '-d', str(out / name), str(HERE / 'splitk.py'), '--check-only'], root, log)
    match = re.search(r'^SPLITK_PROTOCOL=(\S+)', log.read_text(), re.M)
    if not match:
        raise RuntimeError(f'Cannot detect Ruby protocol. See {log}')
    print('Ruby protocol:', match[1], flush=True)
    return match[1]


def prepare(root, out, jobs):
    if not (root / 'configs/example/garnet_synth_traffic.py').is_file():
        raise RuntimeError(f'gem5 source tree missing at {root}. Use --gem5 /path/to/gem5')
    if (root / BINARY).is_file() and probe(root, out, 'before') == 'Garnet_standalone':
        return
    log = out / 'build.log'
    config = root / CONFIG
    if not config.exists():
        run_command(['scons', 'defconfig', 'build/NULL', 'build_opts/NULL'], root, log, True)
    shutil.copyfile(config, out / 'config.before')
    print('Configuring build/NULL for Garnet_standalone. Previous configuration:', out / 'config.before')
    run_command(['scons', 'setconfig', 'build/NULL', 'PROTOCOL=Garnet_standalone',
                 'RUBY_PROTOCOL_MI_example=n', 'RUBY_PROTOCOL_Garnet_standalone=y'], root, log, True)
    conf = config.read_text()
    if not (re.search(r'^PROTOCOL="Garnet_standalone"$', conf, re.M) and
            re.search(r'^RUBY_PROTOCOL_Garnet_standalone=y$', conf, re.M)):
        raise RuntimeError('Unexpected SCons configuration. Inspect ' + str(config))
    run_command(['scons', BINARY, f'-j{jobs}'], root, log, True)
    if probe(root, out, 'after') != 'Garnet_standalone':
        raise RuntimeError('Wrong Ruby protocol after compilation')


def main():
    p = argparse.ArgumentParser(description='Fixed Split-K batch on a 4x4 Garnet mesh')
    p.add_argument('--gem5', type=Path, default=Path.home() / 'gem5')
    p.add_argument('--jobs', type=int, default=2)
    p.add_argument('--placement', default='0000', help='one chiplet ID per output block')
    p.add_argument('--plan', action='store_true', help='only print expected traffic; do not launch gem5')
    p.add_argument('--verify', type=Path, help='recheck an existing output directory')
    args = p.parse_args()
    if args.jobs < 1:
        p.error('--jobs must be positive')
    if args.verify:
        out = args.verify.resolve()
        placement = (out / 'placement.txt').read_text().strip()
    else:
        placement = args.placement
    flows = workload(placement)
    counts = expected_load(flows)
    print('Expected traffic for placement', placement)
    for src, dst in flows.items():
        print('  ', ' -> '.join(map(str, route(src, dst))))
    print('Expected: 12 packets, 60 flits,', sum(counts.values()), 'flit-hops,',
          sum(n for (a,b),n in counts.items() if chip(a) != chip(b)),
          'cross-chiplet flit-hops, peak', max(counts.values()), 'flits/link')
    if args.plan:
        return
    if not args.verify:
        root = args.gem5.expanduser().resolve()
        out = HERE / 'results' / (datetime.now().strftime('%Y%m%d_%H%M%S_%f') + '_' + placement)
        out.mkdir(parents=True)
        (out / 'placement.txt').write_text(placement + '\n')
        print('Output:', out, flush=True)
        prepare(root, out, args.jobs)
        run_command([BINARY, '-d', str(out), '--debug-flags=RubyNetwork,GarnetSyntheticTraffic',
                     '--debug-file=trace.log', str(HERE / 'splitk.py'), '--placement', placement],
                    root, out / 'simulation.log', True)
    result = analyze(out, placement)
    print('PASS: Split-K 12/12 packets, 60/60 flits, all routes verified')
    print(json.dumps(result, indent=2))
    print('Output:', out)


if __name__ == '__main__':
    try:
        main()
    except (OSError, KeyError, RuntimeError, ValueError) as exc:
        sys.exit('FAIL: ' + str(exc))
