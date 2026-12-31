"""Retrospective checks only. Flit timing predictions are generated from traffic inputs."""
from collections import Counter
import csv
import json
from statistics import mean

from audit_calibration import HERE, PLACEMENT, check, read, runner
from endpoint_diagnostics import receive_events, write_csv
from evaluate import spearman
from flit_model import simulate
from traffic import scheduled_flows, foreground_ready_times


def compare(out,spec,p,kind):
    # Prediction happens before reading any trace information.
    flows = scheduled_flows(p,spec)
    trace = simulate(flows)
    selected = [(f['src'],f['dst']) for f in flows if f['kind']==kind]
    arrival = receive_events(out/'trace.log',set(selected))
    summary = read(out/'scheduled_summary.json')
    check(summary['placement']==p and read(out/'scenario.json')==spec,'Mismatching traffic')
    heads, rx, tails = [], [], []
    for src,dst in selected:
        key = (kind,src,dst)
        actual = sorted(t for t,_,_ in arrival[src,dst])
        estimate = trace['received'][key]
        logged = summary['actual_first_hop_cycles'][f'{src}->{dst}']
        generated = trace['heads'][key]
        check(len(estimate)==len(actual)==5*len(logged)==5*len(generated),'Count mismatch')
        heads.extend(abs(a-b) for a,b in zip(logged,generated))
        rx.extend(abs(a-b) for a,b in zip(actual,estimate))
        tails.append(abs(actual[-1]-estimate[-1]))
    model = max(trace['received'][kind,s,d][-1] for s,d in selected)
    measured = max(t for pair in arrival for t,_,_ in arrival[pair])
    if kind=='F':
        ready = foreground_ready_times(spec)
        local = max(ready[b][int(c)] for b,c in enumerate(p))
        origin = min(map(min,ready))
        model, measured = (max(t,local)-origin for t in (model,measured))
        check(summary['foreground_batch_cycles']==measured,'Bad measured completion')
    else:
        check(summary['background_last_tail_cycle']==measured,'Bad diagnostic completion')
    return dict(scenario=spec['name'],placement=p,model_cycles=model,gem5_cycles=measured,
                absolute_error=abs(model-measured),source_head_slots=len(heads),
                mismatched_source_head_slots=sum(t!=0 for t in heads),receive_slots=len(rx),
                mismatched_receive_slots=sum(t!=0 for t in rx),flow_count=len(tails),
                mismatched_flow_finishes=sum(t!=0 for t in tails),max_receive_slot_error=max(rx))


def backtest():
    cal, oracle = HERE/'calibration_v1', HERE/'results_s16_v1'
    check(read(cal/'audit.json')['runs']==6 and read(cal/'audit.json')['status']=='PASS','Check calibration first')
    check(read(oracle/'audit.json')['validated_unique_runs']==48 and read(oracle/'audit.json')['status']=='PASS',
          'Check operator experiment first')
    report, rows = {}, []
    for case in read(cal/'verified_runs/plan.json')['cases']:
        out = cal/'verified_runs/runs'/case['name']/PLACEMENT
        rows.append(dict(group='calibration',**compare(out,case['spec'],PLACEMENT,'B')))
    with (oracle/'results.csv').open(encoding='utf-8', newline='') as stream:
        data = [r for r in csv.DictReader(stream) if r['role']=='oracle']
    for case in read(oracle/'plan.json')['cases']:
        phase = case['spec']['workload']['task_order']
        for r in data:
            if r['scenario']!=case['name']:
                continue
            out = oracle/'runs'/case['name']/r['placement']
            row = compare(out,case['spec'],r['placement'],'F')
            check(row['gem5_cycles']==float(r['batch_cycles']), 'Archived CSV and trace disagree')
            rows.append(dict(group=phase,**row))
        print('Replayed',phase,flush=True)
    for group,n in [('calibration',6),('cyclic',24),('cyclic_reverse',24)]:
        subset = [r for r in rows if r['group']==group]
        check(len(subset)==n and len({(r['scenario'],r['placement']) for r in subset})==n,'Missing placements')
        report[group] = dict(runs=n,exact_batch_matches=sum(r['absolute_error']==0 for r in subset),
                             mae=mean(r['absolute_error'] for r in subset),
                             spearman=spearman([r['model_cycles'] for r in subset],
                                               [r['gem5_cycles'] for r in subset]),
                             **{key:sum(r[key] for r in subset) for key in
                                ('source_head_slots','mismatched_source_head_slots','receive_slots',
                                 'mismatched_receive_slots','flow_count','mismatched_flow_finishes')})
    directory = HERE/'model_v1'
    directory.mkdir(exist_ok=True)
    write_csv(directory/'replay.csv',rows)
    summary = dict(label='Retrospective replay, not a prospective prediction test',
                   note='Within-flow sorted event times, not a comparison of individual packet IDs.',
                   model_sha256=runner.digest(HERE/'flit_model.py'),groups=report)
    (directory/'replay.json').write_text(json.dumps(summary,indent=2)+'\n',encoding='utf-8')
    return summary


if __name__=='__main__':
    print(json.dumps(backtest(),indent=2))
