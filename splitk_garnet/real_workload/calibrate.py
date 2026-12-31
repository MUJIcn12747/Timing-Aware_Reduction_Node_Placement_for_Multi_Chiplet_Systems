"""Six synthetic diagnostics of source/path service and destination convergence."""
import argparse
import hashlib
import importlib.util
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(ROOT))
from traffic import scheduled_flows
from endpoint_diagnostics import destination_rows, receive_events, write_csv

runner_spec = importlib.util.spec_from_file_location('calibration_runner', HERE / 'run.py')
runner = importlib.util.module_from_spec(runner_spec)
runner_spec.loader.exec_module(runner)
PLACEMENT = '2301'
SENTINEL_START = 2048
DESIGNS = (
    ('single_horizontal_p1', (2,), 1),
    ('single_vertical_p1', (8,), 1),
    ('single_diagonal_p1', (10,), 1),
    ('two_sources_p1', (2, 8), 1),
    ('three_sources_p1', (2, 8, 10), 1),
    ('three_sources_p16', (2, 8, 10), 16),
)


def build_spec(name, sources, period):
    spec = dict(name='cal_' + name, sim_cycles=4096,
                foreground_start=SENTINEL_START, foreground_packets=1,
                foreground_period=1,
                background=[dict(src=s, dst=0, count=56, start=0, period=period) for s in sources],
                diagnostic=dict(synthetic=True, measured_class='B', verification_only_class='F',
                                sentinel_packets=12,
                                note='Early B flows are measured. Late F packets exercise the unchanged verifier.'))
    scheduled_flows(PLACEMENT, spec)
    return spec


def prepare(profiles):
    profiles.mkdir(parents=True, exist_ok=True)
    cases = []
    for name, sources, period in DESIGNS:
        spec = build_spec(name, sources, period)
        path = profiles / (spec['name'] + '.json')
        path.write_text(json.dumps(spec, indent=2) + '\n', encoding='utf-8')
        cases.append(dict(name=spec['name'], path=str(path.resolve()), spec=spec,
                          requests=[dict(policy='diagnostic', placement=PLACEMENT,
                                         tie_count=1, role='manual')]))
    return cases


def summarize_case(out, spec):
    verified = json.loads((out / 'scheduled_summary.json').read_text(encoding='utf-8'))
    background = [f for f in scheduled_flows(PLACEMENT, spec) if f['kind'] == 'B']
    expected = sum(f['count'] for f in background)
    if verified['background_packets'] != expected or verified['foreground_packets'] != 12:
        raise ValueError('Calibration packet count mismatch')
    sentinel = min(SENTINEL_START, min(v for k, cycles in verified['injection_cycles'].items()
                                     if k.startswith('F:') for v in cycles))
    if verified['background_last_tail_cycle'] >= sentinel:
        raise ValueError('Calibration traffic overlaps verification-only traffic')
    events = receive_events(out / 'trace.log', {(f['src'], f['dst']) for f in background})
    for flow in background:
        if len(events[flow['src'], flow['dst']]) != 5 * flow['count']:
            raise ValueError('Calibration receiving-event count mismatch')
    destination = destination_rows(events)
    if (len(destination) != 1 or destination[0]['destination'] != 0
            or destination[0]['packets'] != expected):
        raise ValueError('Calibration destination mismatch')
    generated, heads, generation_delays, head_delays, releases_all, per_flow = [], [], [], [], [], []
    for flow in background:
        pair = f"{flow['src']}->{flow['dst']}"
        g = verified['injection_cycles']['B:' + pair]
        h = verified['actual_first_hop_cycles'][pair]
        releases = [flow['start'] + i * flow['period'] for i in range(flow['count'])]
        if not (len(g) == len(h) == len(releases)):
            raise ValueError('Calibration source count mismatch')
        generated.extend(g)
        heads.extend(h)
        releases_all.extend(releases)
        generation_delays.extend(a - b for a, b in zip(g, releases))
        head_delays.extend(a - b for a, b in zip(h, g))
        rows = events[flow['src'], flow['dst']]
        per_flow.append(dict(source=flow['src'], destination=flow['dst'],
                             first_source_head_cycle=min(h), last_source_head_cycle=max(h),
                             first_receive_cycle=min(t for t, _, _ in rows),
                             last_tail_cycle=max(t for t, _, flit in rows if flit == 4)))
    metrics = json.loads((out / 'run_metrics.json').read_text(encoding='utf-8'))
    row = dict(scenario=spec['name'], sources=len(background),
               period=background[0]['period'], requested_last_cycle=max(releases_all),
               generated_last_cycle=max(generated), source_head_last_cycle=max(heads),
               request_to_generation_max=max(generation_delays),
               generation_to_source_head_mean=sum(head_delays) / len(head_delays),
               generation_to_source_head_max=max(head_delays),
               measurement_done_cycle=verified['background_last_tail_cycle'],
               isolated_before_cycle=sentinel, gem5_seconds=metrics['gem5_elapsed_seconds'],
               peak_rss_mib=metrics.get('gem5_peak_rss_kib', 0) / 1024, **destination[0])
    return row, per_flow


def summarize(output, cases):
    rows, flows = [], {}
    for case in cases:
        target = output / 'verified_runs' / 'runs' / case['name'] / PLACEMENT
        row, flow_rows = summarize_case(target, case['spec'])
        rows.append(row)
        flows[case['name']] = flow_rows
    write_csv(output / 'calibration.csv', rows)
    report = dict(status='PASS', synthetic_diagnostic=True, measured_runs=len(rows),
                  no_policy_comparison=True,
                  note='B is early diagnostic traffic. F is verification-only traffic at 2048. '
                       'Generic runner foreground_batch_cycles is irrelevant to this diagnostic.',
                  rows=rows, per_flow=flows)
    (output / 'calibration.json').write_text(json.dumps(report, indent=2) + '\n', encoding='utf-8')
    lines = ['# 小规模通信诊断结果', '',
             '这是人工微基准。早期 B 类流量为测量对象，2048 周期的 12 个 F 类包仅兼容既有验证器。'
             '测量流量必须在验证包就绪前完全排空。', '',
             '| 场景 | 源数 | 周期/包 | 测量结束周期 | 接收事件跨度 | 接收活跃周期比例 |',
             '| --- | ---: | ---: | ---: | ---: | ---: |']
    for r in rows:
        lines.append(f"| {r['scenario']} | {r['sources']} | {r['period']} | "
                     f"{r['measurement_done_cycle']:g} | {r['receive_span_cycles']} | "
                     f"{100*r['active_cycle_fraction']:.2f}% |")
    lines += ['', '接收活跃周期比例不等同于精确链路占用率或队列利用率。'
              '本实验检验端点与路径服务速率，不能直接证明放置算法有效。', '']
    (output / 'calibration.md').write_text('\n'.join(lines), encoding='utf-8')
    return report


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--gem5', type=Path, default=Path.home() / 'gem5')
    parser.add_argument('--output', type=Path, default=HERE / 'calibration_v1')
    parser.add_argument('--dry-run', action='store_true')
    parser.add_argument('--analyze-only', action='store_true')
    args = parser.parse_args()
    output = args.output.expanduser().resolve()
    output.mkdir(parents=True, exist_ok=True)
    fingerprint = dict(calibration_driver_sha256=hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
                       diagnostic_parser_sha256=hashlib.sha256((HERE / 'endpoint_diagnostics.py').read_bytes()).hexdigest())
    fp = output / 'driver_fingerprint.json'
    if fp.is_file() and json.loads(fp.read_text(encoding='utf-8')) != fingerprint:
        raise ValueError('Diagnostic code changed. Use a new output directory.')
    fp.write_text(json.dumps(fingerprint, indent=2) + '\n', encoding='utf-8')
    cases = prepare(output / 'profiles')
    if not args.analyze_only:
        runner.execute(output / 'profiles', output / 'verified_runs',
                       args.gem5.expanduser().resolve(), cases, args.dry_run)
    if not args.dry_run:
        if args.analyze_only:
            import contextlib
            import io
            for case in cases:
                target = output / 'verified_runs' / 'runs' / case['name'] / PLACEMENT
                if json.loads((target / 'scenario.json').read_text(encoding='utf-8')) != case['spec']:
                    raise ValueError('Calibration input changed')
                metrics = json.loads((target / 'run_metrics.json').read_text(encoding='utf-8'))
                if metrics['gem5_return_code'] != 0:
                    raise ValueError('Unsuccessful gem5 exit')
                with contextlib.redirect_stdout(io.StringIO()):
                    measured = runner.verify(target)
                runner.validate_stats(target, measured)
        summarize(output, cases)
        print('PASS six isolated diagnostics. See', output / 'calibration.md')


if __name__ == '__main__':
    main()
