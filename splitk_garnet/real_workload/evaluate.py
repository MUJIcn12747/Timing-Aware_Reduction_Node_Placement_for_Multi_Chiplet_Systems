"""Evaluate exhaustive measurements, including the best fixed placement."""
import argparse
import csv
import json
import math
from pathlib import Path
from statistics import mean, median
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
from strategy import PLACEMENTS, volume_score
from traffic import foreground_ready_times, route, scheduled_flows


def ranks(values):
    """Average ranks for tied values, suitable for Spearman correlation."""
    return [1 + sum(other < value for other in values)
            + (sum(other == value for other in values) - 1) / 2 for value in values]


def spearman(first, second):
    left, right = ranks(first), ranks(second)
    a, b = mean(left), mean(right)
    denominator = math.sqrt(sum((x-a)**2 for x in left) * sum((y-b)**2 for y in right))
    return sum((x-a)*(y-b) for x, y in zip(left, right)) / denominator if denominator else None


def link_counts(placement, spec):
    counts = {}
    for flow in scheduled_flows(placement, spec):
        path = route(flow['src'], flow['dst'])
        for edge in zip(path, path[1:]):
            counts[edge] = counts.get(edge, 0) + flow['count'] * 5
    return counts


def evaluate(rows, cases):
    results, tables = {}, {}
    for case in cases:
        group = [r for r in rows if r['scenario'] == case['name']]
        oracle = [r for r in group if r['role'] == 'oracle']
        if len(oracle) != 24 or {r['placement'] for r in oracle} != set(PLACEMENTS):
            raise ValueError('All 24 measured oracle placements are required for ' + case['name'])
        times = {r['placement']: float(r['batch_cycles']) for r in oracle}
        tables[case['name']] = times
        best = min(times.values())
        volume_best = min(volume_score(p, case['spec']) for p in PLACEMENTS)
        volume_set = [p for p in PLACEMENTS if volume_score(p, case['spec']) == volume_best]
        volume_times = [times[p] for p in volume_set]
        policies = {}
        for row in group:
            if row['role'] != 'policy':
                continue
            placement, measured = row['placement'], float(row['batch_cycles'])
            if measured != times[placement]:
                raise ValueError('Policy and oracle rows disagree for ' + placement)
            policies[row['policy']] = dict(
                placement=placement, cycles=measured,
                rank=1 + sum(t < measured for t in times.values()),
                regret_cycles=measured-best, regret_percent=100*(measured-best)/best,
                volume_tied_placements_slower=sum(t > measured for t in volume_times),
                volume_tied_placements_equal=sum(t == measured for t in volume_times),
                volume_tied_placements_faster=sum(t < measured for t in volume_times))
        origin = min(min(row) for row in foreground_ready_times(case['spec']))
        predictions = [float(r['predicted_finish_cycle']) - origin for r in oracle]
        measurements = [float(r['batch_cycles']) for r in oracle]
        results[case['name']] = dict(
            best_cycles=best, worst_cycles=max(times.values()),
            best_placements=[p for p in PLACEMENTS if times[p] == best],
            volume_tie_count=len(volume_set), volume_tied_min=min(volume_times),
            volume_tied_median=median(volume_times), volume_tied_mean=mean(volume_times),
            volume_tied_max=max(volume_times), policies=policies,
            prediction_spearman=spearman(predictions, measurements),
            prediction_mae_cycles=mean(abs(a-b) for a, b in zip(predictions, measurements)))
    adaptive = None
    if len(cases) > 1:
        # Verify that time-only comparisons keep each fixed placement's link volume.
        same_volumes = all(link_counts(p, cases[0]['spec']) == link_counts(p, case['spec'])
                           for p in PLACEMENTS for case in cases[1:])
        sums = {p: sum(tables[case['name']][p] for case in cases) for p in PLACEMENTS}
        fixed_sum = min(sums.values())
        oracle_sum = sum(r['best_cycles'] for r in results.values())
        shared = set(PLACEMENTS)
        for result in results.values():
            shared.intersection_update(result['best_placements'])
        adaptive = dict(
            scenario_weighting='Equal weight across the measured scenarios',
            fixed_placement_link_volumes_identical=same_volumes,
            best_fixed_placements=[p for p in PLACEMENTS if sums[p] == fixed_sum],
            best_fixed_mean_cycles=fixed_sum/len(cases),
            adaptive_oracle_mean_cycles=oracle_sum/len(cases),
            maximum_adaptation_gain_percent=100*(fixed_sum-oracle_sum)/fixed_sum,
            shared_optimal_placements=sorted(shared))
        if all('temporal_finish' in r['policies'] for r in results.values()):
            proposed_sum = sum(r['policies']['temporal_finish']['cycles'] for r in results.values())
            adaptive['temporal_finish_mean_cycles'] = proposed_sum/len(cases)
            adaptive['temporal_finish_gain_vs_best_fixed_percent'] = 100*(fixed_sum-proposed_sum)/fixed_sum
            adaptive['transfer_matrix'] = {
                case['name']: {p: tables[case['name']][p] for p in
                               sorted({r['policies']['temporal_finish']['placement'] for r in results.values()})}
                for case in cases}
    return dict(status='COMPLETE_EXHAUSTIVE_EVALUATION', cases=results, adaptation=adaptive,
                limitations=['Model dimensions with controlled release timing',
                             'Packet count reduced by the configured scale',
                             'Benefits over a volume representative alone establish tie-breaking benefit',
                             'Adaptation comparison uses equal weights and a measured, hindsight best fixed placement'])


def render(report):
    lines = ['# 全枚举结果评估', '', '完成周期来自当前场景的 Garnet 实测，评分和误差指标由脚本计算。', '',
             '| 场景 | 全枚举最优周期 | 总量并列集合最小/中位/最大周期 | 时序策略周期 | 时序策略排名 |',
             '| --- | ---: | --- | ---: | ---: |']
    for name, case in report['cases'].items():
        policy = case['policies'].get('temporal_finish')
        lines.append(f"| {name} | {case['best_cycles']:g} | {case['volume_tied_min']:g} / "
                     f"{case['volume_tied_median']:g} / {case['volume_tied_max']:g} | "
                     f"{policy['cycles'] if policy else '—'} | {policy['rank'] if policy else '—'} |")
    lines += ['', '排名按实测周期计算，存在并列时共用名次。胜过总量策略的编号代表，只能说明并列选择有改善。']
    adaptation = report['adaptation']
    if adaptation:
        lines += ['', '## 随调度改变放置是否有必要', '',
                  '各场景之间，同一种固定放置的链路累计流量一致性检查' +
                  ('通过。' if adaptation['fixed_placement_link_volumes_identical'] else '未通过，场景之间还存在总量差异。'),
                  f"所有场景等权时，最佳固定放置为 {', '.join(adaptation['best_fixed_placements'])}，"
                  f"平均 {adaptation['best_fixed_mean_cycles']:.2f} 周期。",
                  f"每个场景独立选择实测最优放置，平均 {adaptation['adaptive_oracle_mean_cycles']:.2f} 周期，"
                  f"相对最佳固定放置最多可缩短 {adaptation['maximum_adaptation_gain_percent']:.2f}%。",
                  f"各场景共享的最优放置有 {', '.join(adaptation['shared_optimal_placements']) or '无'}。"]
        if 'temporal_finish_mean_cycles' in adaptation:
            lines.append(f"当前时序策略平均 {adaptation['temporal_finish_mean_cycles']:.2f} 周期，"
                         f"相对最佳固定放置缩短 {adaptation['temporal_finish_gain_vs_best_fixed_percent']:.2f}%。负值表示更慢。")
        lines += ['', '最佳固定放置和逐场景最优放置均使用事后实测结果，是用于评估优化空间的参照。']
    lines += ['', '## 预测误差', '']
    for name, case in report['cases'].items():
        lines.append(f"- {name} 的预测排序 Spearman 相关系数为 {case['prediction_spearman']}，"
                     f"平均绝对误差为 {case['prediction_mae_cycles']:.2f} 周期。")
    lines += ['', '该评估限于当前算子通信及受控时序。正式应用结论还需原始包数和应用映射时间验证。']
    return '\n'.join(lines) + '\n'


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--input', type=Path, default=HERE/'results_s16_v1')
    args = parser.parse_args()
    folder = args.input.expanduser().resolve()
    marker = json.loads((folder/'complete.json').read_text(encoding='utf-8'))
    if marker['status'] != 'COMPLETE':
        raise ValueError('Requested campaign has not finished')
    plan = json.loads((folder/'plan.json').read_text(encoding='utf-8'))
    with (folder/'results.csv').open(newline='', encoding='utf-8') as stream:
        rows = list(csv.DictReader(stream))
    if len(rows) != marker['result_rows']:
        raise ValueError('Completion marker and result row count disagree')
    report = evaluate(rows, plan['cases'])
    (folder/'evaluation.json').write_text(json.dumps(report, indent=2, ensure_ascii=False)+'\n', encoding='utf-8')
    (folder/'evaluation.md').write_text(render(report), encoding='utf-8')
    print('PASS exhaustive evaluation written to', folder/'evaluation.md')


if __name__ == '__main__':
    try:
        main()
    except (OSError, ValueError, KeyError) as exc:
        raise SystemExit('FAIL ' + str(exc))
