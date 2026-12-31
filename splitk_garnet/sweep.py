"""Enumerate placements in WSL, or summarize verified results on either OS."""
import argparse
from collections import Counter, defaultdict
from datetime import datetime
import csv
import hashlib
from itertools import product
import json
from pathlib import Path
import sys

sys.dont_write_bytecode = True
from run import BINARY, HERE, prepare, run_command
from traffic import route, workload
from verify import analyze

CORE_FILES = ('traffic.py', 'splitk.py', 'verify.py', 'run.py', 'sweep.py')


def digest(path):
    value = hashlib.sha256()
    with path.open('rb') as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b''):
            value.update(chunk)
    return value.hexdigest()


def config_signature(out):
    """Allow traffic endpoints and output paths to vary, retaining other parameters."""
    config = json.loads((out / 'config.json').read_text())
    for cpu in config['system']['cpu']:
        cpu['single_dest'] = '<placement>'
        cpu['num_packets_max'] = '<placement>'
    for redirect in config['system'].get('redirect_paths', []):
        redirect['host_paths'] = ['<run-output>']
    return hashlib.sha256(json.dumps(config, sort_keys=True).encode()).hexdigest()


def verified(out):
    placement = (out / 'placement.txt').read_text().strip()
    result = analyze(out, placement)
    with (out / 'packets.csv').open(newline='') as stream:
        packets = list(csv.DictReader(stream))
    block_cycles = [max(float(p['tail_cycle']) for p in packets if int(p['block']) == b)
                    for b in range(4)]
    hops = Counter(len(route(s, d)) - 1 for s, d in workload(placement).items())
    result.update(result_directory=str(out.resolve()), block_cycles=block_cycles,
                  packet_hop_histogram=dict(sorted(hops.items())))
    return result


def save_reports(out, records, complete):
    ordered = sorted(records, key=lambda r: r['placement'])
    (out / 'results.json').write_text(json.dumps(ordered, indent=2) + '\n', encoding='utf-8')
    fields = ['placement', 'received_packets', 'received_flits', 'flit_hops',
              'cross_chiplet_flit_hops', 'peak_directed_link_flits', 'batch_cycles',
              'block0_cycles', 'block1_cycles', 'block2_cycles', 'block3_cycles', 'result_directory']
    with (out / 'results.csv').open('w', newline='', encoding='utf-8') as stream:
        writer = csv.DictWriter(stream, fieldnames=fields)
        writer.writeheader()
        for r in ordered:
            row = {k: r[k] for k in fields if k in r}
            row.update({f'block{i}_cycles': v for i, v in enumerate(r['block_cycles'])})
            writer.writerow(row)
    groups = defaultdict(list)
    for r in ordered:
        groups[r['peak_directed_link_flits']].append(r)
    summary = {'verified_placements': len(ordered), 'full_sweep_complete': complete, 'groups': []}
    for peak, rows in sorted(groups.items()):
        best = min(r['batch_cycles'] for r in rows)
        worst = max(r['batch_cycles'] for r in rows)
        summary['groups'].append(dict(peak_directed_link_flits=peak, count=len(rows),
            min_batch_cycles=best, max_batch_cycles=worst,
            fastest_placements=[r['placement'] for r in rows if r['batch_cycles'] == best],
            slowest_placements=[r['placement'] for r in rows if r['batch_cycles'] == worst]))
    (out / 'analysis.json').write_text(json.dumps(summary, indent=2) + '\n', encoding='utf-8')
    lines = ['# 汇聚位置的真实仿真比较', '',
             f'已验证 {len(ordered)} 种 placement。完整 256 种枚举' + ('已完成。' if complete else '尚未完成。'), '',
             '每组均重新检查配置、统计和逐 flit 路径。批次时间从 tick 0 请求生成计到最后 tail flit 首次到达目的 NI。', '',
             '| 汇聚位置 | 包数 | flits | 总 flit-hops | 跨 chiplet flit-hops | 最大累计链路 flits | 批次周期 |',
             '| --- | --- | --- | --- | --- | --- | --- |']
    for r in ordered:
        lines.append(f"| `{r['placement']}` | {r['received_packets']} | {r['received_flits']} | {r['flit_hops']} | {r['cross_chiplet_flit_hops']} | {r['peak_directed_link_flits']} | {r['batch_cycles']:g} |")
    lines += ['', '| 最大累计链路 flits | 放置数 | 最短批次周期 | 最长批次周期 |', '| --- | --- | --- | --- |']
    for g in summary['groups']:
        lines.append(f"| {g['peak_directed_link_flits']} | {g['count']} | {g['min_batch_cycles']:g} | {g['max_batch_cycles']:g} |")
    by_placement = {r['placement']: r for r in ordered}
    if '0000' in by_placement and '0123' in by_placement:
        a, b = by_placement['0000'], by_placement['0123']
        delta = a['batch_cycles'] - b['batch_cycles']
        lines += ['', f"`0000` 与 `0123` 的批次时间分别为 {a['batch_cycles']:g} 和 {b['batch_cycles']:g} 周期，后者缩短 {delta:g} 周期，约 {100*delta/a['batch_cycles']:.2f}%。",
                  '', '仅凭这两组不能把时间差唯一归因于累计流量峰值。汇聚位置还改变源与目的分布、路由重叠及仲裁竞争。']
    varied = [g for g in summary['groups'] if g['max_batch_cycles'] > g['min_batch_cycles']]
    if varied:
        lines += ['', '已观察到累计流量峰值相同而批次时间不同的放置。以下各取一组最快和最慢的例子。']
        for g in varied:
            lines += ['', f"峰值为 {g['peak_directed_link_flits']} flits 时，`{g['fastest_placements'][0]}` 为 {g['min_batch_cycles']:g} 周期，`{g['slowest_placements'][0]}` 为 {g['max_batch_cycles']:g} 周期。"]
    else:
        lines += ['', '当前已测放置中，尚未观察到同一累计流量峰值对应不同批次时间。这一结果的适用范围限于已测负载和配置。']
    lines += ['', '模型只包含最小通信批次，没有执行矩阵乘法、算术规约或输出写回。更大输出块、分批到达及计算与通信重叠的影响尚待实验。', '']
    (out / 'comparison.md').write_text('\n'.join(lines), encoding='utf-8')


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--gem5', type=Path, default=Path.home() / 'gem5')
    p.add_argument('--jobs', type=int, default=2)
    p.add_argument('--output', type=Path, help='reuse the same directory to resume an interrupted sweep')
    p.add_argument('--summarize', type=Path, nargs='+', help='verify and compare existing outputs without running gem5')
    args = p.parse_args()
    if args.jobs < 1:
        p.error('--jobs must be positive')
    out = (args.output or HERE / ('comparisons' if args.summarize else 'sweeps') /
           datetime.now().strftime('%Y%m%d_%H%M%S_%f')).resolve()
    out.mkdir(parents=True, exist_ok=True)
    if args.summarize:
        if (out / 'manifest.json').exists():
            raise ValueError('Choose a separate comparison output directory, not an active sweep.')
        records, signature = [], None
        for source in args.summarize:
            source = source.resolve()
            result = verified(source)
            current = config_signature(source)
            if signature is not None and signature != current:
                raise ValueError('Configuration mismatch at ' + str(source))
            signature = current
            if result['placement'] in {r['placement'] for r in records}:
                raise ValueError('Repeated placement ' + result['placement'])
            records.append(result)
        save_reports(out, records, len(records) == 256)
        print(f'PASS: compared {len(records)} verified placements. Output: {out}')
        return
    root = args.gem5.expanduser().resolve()
    manifest_path = out / 'manifest.json'
    if manifest_path.exists():
        manifest = json.loads(manifest_path.read_text())
        if manifest['gem5_root'] != str(root):
            raise ValueError('gem5 path changed. Start a new output directory.')
    else:
        prepare(root, out, args.jobs)
        manifest = dict(gem5_root=str(root), binary_sha256=digest(root / BINARY),
                        sources_sha256={f: digest(HERE / f) for f in CORE_FILES})
        manifest_path.write_text(json.dumps(manifest, indent=2) + '\n')
    if manifest['binary_sha256'] != digest(root / BINARY):
        raise ValueError('gem5 binary changed. Start a new output directory.')
    if manifest['sources_sha256'] != {f: digest(HERE / f) for f in CORE_FILES}:
        raise ValueError('Experiment scripts changed. Start a new output directory.')
    print('Sweep output:', out, flush=True)
    records, reference = [], None
    for digits in product('0123', repeat=4):
        placement = ''.join(digits)
        target = out / 'runs' / placement
        marker = target / 'validated.json'
        if marker.exists():
            result = verified(target)
            status = 'reverified'
        else:
            target.mkdir(parents=True, exist_ok=True)
            (target / 'placement.txt').write_text(placement + '\n')
            # Restarting an interrupted run overwrites only this run's derived gem5 files.
            run_command([BINARY, '-d', str(target), '--debug-flags=RubyNetwork,GarnetSyntheticTraffic',
                         '--debug-file=trace.log', str(HERE / 'splitk.py'), '--placement', placement],
                        root, target / 'simulation.log')
            result = verified(target)
            status = 'measured'
        signature = config_signature(target)
        if reference is not None and signature != reference:
            raise ValueError('Configuration mismatch at ' + str(target))
        reference = signature
        marker.write_text(json.dumps({'placement': placement, 'config_signature': signature}) + '\n')
        records.append(result)
        save_reports(out, records, False)
        print(f"[{len(records)}/256] {placement} {status}, peak={result['peak_directed_link_flits']}, cycles={result['batch_cycles']:g}", flush=True)
    if manifest['binary_sha256'] != digest(root / BINARY) or manifest['sources_sha256'] != {f: digest(HERE / f) for f in CORE_FILES}:
        raise ValueError('Binary or experiment scripts changed during sweep. Results need review.')
    save_reports(out, records, True)
    print('PASS: all 256 placements verified. Output:', out, flush=True)


if __name__ == '__main__':
    try:
        main()
    except KeyboardInterrupt:
        sys.exit('Interrupted. Resume using the same --output directory.')
    except (OSError, KeyError, RuntimeError, ValueError) as exc:
        sys.exit('FAIL: ' + str(exc))
