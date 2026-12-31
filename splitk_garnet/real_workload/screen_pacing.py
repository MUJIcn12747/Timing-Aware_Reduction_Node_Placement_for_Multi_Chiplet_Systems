"""Offline exhaustive search. No path in this module reads any measured latency."""
import json
from pathlib import Path
from statistics import mean

from flit_model import predict
from strategy import PLACEMENTS
from endpoint_diagnostics import write_csv
from evaluate import link_counts

HERE = Path(__file__).resolve().parent
PHASES = ('cyclic','cyclic_reverse')
PERIODS = tuple(range(1,17))


def input_case(phase, period):
    path = HERE/'profiles_s16'/('r50_conv4_3x3_stripes_'+phase+'_s16.json')
    spec = json.loads(path.read_text(encoding='utf-8'))
    if phase not in PHASES or period not in PERIODS:
        raise ValueError('Unexpected phase or period')
    if period != 1:
        spec['name'] += '_period'+str(period)
        for block in spec['foreground_blocks']:
            block['period'] = period
        spec['workload']['pacing_period_cycles'] = period
    return spec


def summarize(rows):
    scores = {(r['phase'],r['placement'],r['period']):r['model_cycles'] for r in rows}
    expected = {(s,p,t) for s in PHASES for p in PLACEMENTS for t in PERIODS}
    if set(scores) != expected or len(scores) != len(rows):
        raise ValueError('Missing or duplicate model rows')
    orders = [(p,t) for p in PLACEMENTS for t in PERIODS]
    def best(candidates):
        low = min(candidates.values())
        winners = [dict(placement=p, period=t) for (p,t),value in candidates.items() if value==low]
        return dict(cycles=low, choices=winners)
    output = dict(label='MODEL_ONLY', predictions=len(rows), scenarios={}, per_period=[])
    for phase in PHASES:
        all_scores = {(p,t):scores[phase,p,t] for p,t in orders}
        output['scenarios'][phase] = dict(
            period_one_best=best({x:v for x,v in all_scores.items() if x[1]==1}),
            joint_best=best(all_scores),
            fixed_2301_best=best({x:v for x,v in all_scores.items() if x[0]=='2301'}))
        for t in PERIODS:
            values = {p:scores[phase,p,t] for p in PLACEMENTS}
            output['per_period'].append(dict(phase=phase,period=t,
                min_cycles=min(values.values()), max_cycles=max(values.values()),
                mean_cycles=mean(values.values()),
                minimizers=' '.join(p for p,v in values.items() if v == min(values.values()))))
    avg = {(p,t):mean(scores[s,p,t] for s in PHASES) for p,t in orders}
    output['best_fixed_p1'] = best({x:v for x,v in avg.items() if x[1]==1})
    output['best_fixed_pair'] = best(avg)
    output['best_adaptive_mean'] = mean(v['joint_best']['cycles'] for v in output['scenarios'].values())
    output['best_fixed_placement_adaptive_period'] = min(
        mean(min(scores[s,p,t] for t in PERIODS) for s in PHASES) for p in PLACEMENTS)
    output['best_fixed_period_adaptive_placement'] = min(
        mean(min(scores[s,p,t] for p in PLACEMENTS) for s in PHASES) for t in PERIODS)
    return output


def screen(folder):
    rows = []
    baselines = {p:link_counts(p,input_case(PHASES[0],1)) for p in PLACEMENTS}
    for phase in PHASES:
        for period in PERIODS:
            spec = input_case(phase,period)
            for placement in PLACEMENTS:
                if link_counts(placement,spec) != baselines[placement]:
                    raise ValueError('A timing-only change altered link totals')
                rows.append(dict(phase=phase,placement=placement,period=period,
                                 model_cycles=predict(placement,spec)))
        print('MODEL',phase,len(PERIODS)*len(PLACEMENTS),'predictions',flush=True)
    report = summarize(rows)
    folder.mkdir(parents=True,exist_ok=True)
    write_csv(folder/'pacing_predictions.csv',rows)
    write_csv(folder/'pacing_by_period.csv',report['per_period'])
    (folder/'pacing_summary.json').write_text(json.dumps(report,indent=2)+'\n',encoding='utf-8')
    return report


if __name__ == '__main__':
    report = screen(HERE/'model_v1')
    print(json.dumps({k:v for k,v in report.items() if k!='per_period'},indent=2))
