"""Aggregate only audited run summaries, keeping order and route mode paired."""
from collections import defaultdict
import argparse
import csv
import io
import json
from pathlib import Path
from statistics import mean

from common import HERE, STAGES, campaign_id, case_list
from audit_run import analyze_run, immutable_write_text


def load_runs(stage):
    rows = []
    root = HERE/'runs'/stage/campaign_id(stage)
    expected_cases = {
        (case['order'], case['placement'], case['routing']): case
        for case in case_list(stage)
    }
    seen = {}
    for path in sorted(root.glob('**/summary.json')):
        try:
            data = json.loads(path.read_text(encoding='utf-8'))
        except (OSError, ValueError) as exc:
            print('Skipping preserved unreadable summary', path, exc)
            continue
        case_meta = json.loads((path.parent/'case.json').read_text(encoding='utf-8'))
        scenario = json.loads((path.parent/'scenario.json').read_text(encoding='utf-8'))
        case = {**case_meta, 'scenario': scenario}
        case_key = (case.get('order'), case.get('placement'), case.get('routing'))
        expected = expected_cases.get(case_key)
        if expected is None or case != expected:
            raise ValueError(f'Run inputs do not match the immutable plan: {path.parent}')
        if data['stage'] != stage or data['order'] != case['order'] or \
                data['placement'] != case['placement'] or data['routing'] != case['routing']:
            raise ValueError(f'Case/summary mismatch: {path}')
        repeat = int(data['repeat'])
        if repeat < 0:
            raise ValueError(f'Negative repeat number in {path}')
        logical_key = (*case_key, repeat)
        try:
            audited = analyze_run(path.parent, expected, repeat)
        except (OSError, KeyError, RuntimeError, ValueError, AssertionError) as exc:
            print('Skipping preserved invalid attempt', path.parent, exc)
            continue
        if audited != data:
            print('Skipping preserved attempt whose summary disagrees with its trace', path)
            continue
        if logical_key in seen:
            if audited == seen[logical_key]:
                print('Ignoring identical duplicate attempt for', logical_key)
                continue
            raise ValueError(f'Different valid runs share one planned case/repeat. Both are preserved for review: {logical_key}')
        seen[logical_key] = audited
        rows.append(audited)
    if not rows:
        raise ValueError(f'No audited run summaries under {root}')
    repeats = sorted({int(row['repeat']) for row in rows})
    if repeats != list(range(max(repeats)+1)):
        raise ValueError(f'Incomplete repeat numbering under {root}: {repeats}')
    actual = {(r['order'],r['placement'],r['routing'],int(r['repeat'])) for r in rows}
    planned = {(c['order'],c['placement'],c['routing'],repeat)
               for c in case_list(stage) for repeat in repeats}
    if actual != planned:
        missing = sorted(planned-actual)[:10]
        extra = sorted(actual-planned)[:10]
        raise ValueError(f'Campaign is incomplete. Missing={missing}, extra={extra}')
    return rows


def summarize(stage, rows):
    if not rows:
        raise ValueError(f'No audited run summaries under {HERE}/runs/{stage}')
    per_strategy = defaultdict(list)
    route_diversity = defaultdict(list)
    for row in rows:
        route_diversity[row['routing']].append(row['unique_packet_routes'])
        for label in row['strategies']:
            per_strategy[row['routing'], label, row['order']].append(float(row['batch_cycles']))
    orders = sorted({r['order'] for r in rows})
    strategies = sorted({label for r in rows for label in r['strategies']})
    by_mode = {}
    for route in sorted({r['routing'] for r in rows}):
        available = {strategy: {order: mean(values)
                                for (mode, label, order), values in per_strategy.items()
                                if mode == route and label == strategy}
                     for strategy in strategies}
        available = {k:v for k,v in available.items() if v}
        baseline = available.get('fixed_2301_reference', {})
        result = {}
        for strategy, values in available.items():
            paired = [(baseline[o], values[o]) for o in sorted(set(baseline)&set(values))]
            if not paired:
                continue
            base = mean(x for x,_ in paired)
            value = mean(y for _,y in paired)
            result[strategy] = {
                'orders': len(paired), 'mean_cycles': value,
                'gain_vs_2301_pct': 100*(base-value)/base if base else 0.0,
                'wins': sum(y<x for x,y in paired),
                'ties': sum(y==x for x,y in paired),
                'losses': sum(y>x for x,y in paired),
                'per_order': {o: values[o] for o in sorted(set(baseline)&set(values))},
            }
        by_mode[route] = result

    oracle = []
    if stage == 'oracle':
        data = {(r['order'], r['placement']): float(r['batch_cycles'])
                for r in rows if r['routing'] == 'table'}
        for order in sorted({r['order'] for r in rows}):
            group = {p:v for (o,p),v in data.items() if o == order}
            if not group:
                continue
            best = min(group.values())
            winners = sorted(p for p,v in group.items() if v == best)
            oracle.append({'order': order, 'best_cycles': best, 'winners': winners,
                           'placements_measured': len(group)})
    return {
        'stage': stage, 'runs': len(rows), 'orders': orders, 'strategies': strategies,
        'by_routing': by_mode,
        'route_diversity': {m: {'runs': len(v), 'mean_unique_routes': mean(v),
                                'maximum_unique_routes': max(v)}
                            for m,v in route_diversity.items()},
        'multipath_oracle': oracle,
    }


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--stage', choices=STAGES, required=True)
    args = parser.parse_args()
    rows = load_runs(args.stage)
    result = summarize(args.stage, rows)
    repeat_count = max(int(r['repeat']) for r in rows)+1
    root = HERE/'runs'/args.stage/campaign_id(args.stage)
    suffix = f'_r{repeat_count}'
    lines = [f'# Multi-path Garnet {args.stage} results', '',
             f"Audited run summaries: {result['runs']}", '',
             'The reported route mode `table` uses Garnet TABLE routing over the Mesh_XY topology.',
             'It records the realized minimum paths from the trace. Means are across completed runs.']
    for routing, strategies in result['by_routing'].items():
        lines += ['', f'## {routing.upper()} routing', '',
                  '| Strategy | Schedules | Mean cycles | Change vs fixed 2301 | Wins / ties / losses |',
                  '| --- | ---: | ---: | ---: | ---: |']
        for name, data in strategies.items():
            lines.append(f"| {name} | {data['orders']} | {data['mean_cycles']:.2f} | "
                         f"{data['gain_vs_2301_pct']:+.2f}% | "
                         f"{data['wins']} / {data['ties']} / {data['losses']} |")
    lines += ['', '## Realized route diversity', '',
              '| Routing | Runs | Mean unique routes per batch | Maximum |',
              '| --- | ---: | ---: | ---: |']
    for mode, data in result['route_diversity'].items():
        lines.append(f"| {mode} | {data['runs']} | {data['mean_unique_routes']:.2f} | "
                     f"{data['maximum_unique_routes']} |")
    if result['multipath_oracle']:
        lines += ['', '## Per-schedule multipath oracle', '',
                  '| Schedule | Minimum cycles | All winning placements | Measured placements |',
                  '| --- | ---: | --- | ---: |']
        for row in result['multipath_oracle']:
            lines.append(f"| {row['order']} | {row['best_cycles']:.2f} | "
                         f"{', '.join(row['winners'])} | {row['placements_measured']} |")
    lines += ['', 'See each run directory for the gem5 trace, reconstructed packet routes, '
              'observed directed-link Flits, and validation summary.']
    report = root/f'report{suffix}.md'
    immutable_write_text(root/f'analysis{suffix}.json', json.dumps(result, indent=2)+'\n')
    immutable_write_text(report, '\n'.join(lines)+'\n')
    buffer = io.StringIO(newline='')
    writer = csv.DictWriter(buffer, fieldnames=['order','placement','routing','repeat','strategies',
                                                'batch_cycles','unique_packet_routes',
                                                'flows_with_multiple_routes','peak_directed_link_flits'],
                            lineterminator='\n')
    writer.writeheader()
    summary_fields = ['order','placement','routing','repeat','strategies',
                      'batch_cycles','unique_packet_routes',
                      'flows_with_multiple_routes','peak_directed_link_flits']
    for row in rows:
        writer.writerow({field: (';'.join(row[field]) if field == 'strategies'
                                 else row[field]) for field in summary_fields})
    immutable_write_text(root/f'summary{suffix}.csv', buffer.getvalue())
    print(json.dumps(result, indent=2))
    print('Wrote', report)


if __name__ == '__main__':
    main()
