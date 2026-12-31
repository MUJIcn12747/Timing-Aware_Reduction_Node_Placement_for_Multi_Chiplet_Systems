"""Trace the real four-chiplet selector and replay existing measurements, read-only."""
from pathlib import Path
import json
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from timing_policy import scenario, choose_timing, foreground_ready_times, VOLUME, FALLBACK
from traffic import scheduled_flows, source_schedules, FLITS

def inspect(plan, actual):
    R = foreground_ready_times(plan)
    packets = [b["count"] for b in plan["foreground_blocks"]]
    largest = max(packets)
    gate = 2 * FLITS * largest
    spans = [max(row)-min(row) for row in R]
    span = max(d for count,d in zip(packets,spans) if count == largest)
    scores = {p: sum(R[b][int(c)] for b,c in enumerate(p)) for p in VOLUME}
    expected = FALLBACK if span <= gate else min(scores, key=lambda p:(-scores[p], VOLUME[p], p))
    p = choose_timing(plan)
    assert expected == p and sorted(p) == list('0123')
    flows = scheduled_flows(p, actual)
    schedules = source_schedules(p, actual)
    assert len(flows)==12 and sum(map(len,schedules))==588
    return dict(ready=R, packets=packets, spans=spans, threshold=gate, max_large_span=span,
                chosen=p, chosen_score=scores[p], fallback_score=scores[FALLBACK],
                flows=flows)

def measured(p):
    d = ROOT/'timing_gem5_v2'/'runs'/'k8_F0'/p
    info = json.loads((d/'scheduled_summary.json').read_text())
    assert info['placement']==p and info['foreground_packets']==588
    return info['foreground_batch_cycles']

if __name__ == '__main__':
    actual = scenario('F0',8)
    for order,k in [('F0',8), ('F0',6), ('F1',8)]:
        plan = scenario(order,k)
        result = inspect(plan,actual if k==8 else plan)
        print('PLANNED',order,'k',k,'ACTUAL F0')
        print(json.dumps({key:v for key,v in result.items() if key!='flows'}))
        if k==8:
            print('C0 remote flows', [f for f in result['flows'] if f['block']==0])
            print('Recorded F0 XY batch cycles',measured(result['chosen']))
    print('Recorded F0 XY fixed 2301 cycles',measured('2301'))
