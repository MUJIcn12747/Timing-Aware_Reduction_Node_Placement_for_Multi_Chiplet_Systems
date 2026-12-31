# coding: utf-8
"""Build a standalone case study from existing XY and TABLE experiments."""
from pathlib import Path
import sys, csv, json, statistics, math
from collections import Counter
from statistics import mean
from reportlab.pdfgen import canvas
from reportlab.lib.colors import HexColor
from reportlab.lib.pagesizes import A4
from reportlab.pdfbase import pdfmetrics as metrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.lib.styles import ParagraphStyle
from reportlab.platypus import Paragraph
from xml.sax.saxutils import escape
from itertools import groupby
from operator import itemgetter
from io import BytesIO
import os
BASE=Path.cwd()
sys.path[:0]=[str(BASE),str(BASE.parent)]
import timing_policy as tp, strategy, flit_model as fm
from traffic import foreground_ready_times, scheduled_flows, route, CHIPLETS
from endpoint_diagnostics import receive_events

def csvdata(fn):
    with Path(fn).open(encoding='utf-8-sig', newline='') as f:
        return list(csv.DictReader(f))
def js(fn):
    return json.loads(Path(fn).read_text(encoding='utf-8'))
def gain(b,t):
    return 100*(b-t)/b
def wt(r):
    return int(r['batch_cycles'])
def accuracy(a,b):
    return abs(a-b)<1e-6

def evaluate():
    global data, traces, traj, cases, wide, packed, ordered, r0, f8, selections
    results=csvdata('results_s16_v1/results.csv')
    grid=csvdata('timing_v2/model_grid.csv')
    model={(int(r['k']),r['order'],r['placement']):int(r['model_cycles']) for r in grid}
    main=csvdata('timing_gem5_v2/order.csv')
    totals={(8,r['order'],r['placement']):int(r['gem5_cycles']) for r in main}
    assert len(totals)==32
    for r in results:
        if r['role']=='oracle':
            totals[1,('R0' if 'reverse' in r['scenario'] else 'F0'),r['placement']]=wt(r)
    assert len(totals)==80 and all(model[k]==v for k,v in totals.items())
    assert len(tp.VOL_TIES)==16 and set(tp.VOLUME.values())=={(112,117600),(112,137200)}
    records={}
    for k,orders in [(1,['F0','R0']),(6,tp.ORDERS),(8,tp.ORDERS)]:
        for order in orders:
            spec=tp.scenario(order,k)
            old,nt,sc=strategy.choose('temporal_finish',spec)
            new=tp.choose_timing(spec)
            fine=min(strategy.PLACEMENTS,key=lambda p:(model[k,order,p],p))
            vol=strategy.choose('volume',spec)[0]
            assert vol=='0123'
            lookup=model if k==6 else totals
            values=[lookup[k,order,p] for p in ('0123',vol,old,fine,new,'2301')]
            records[k,order]=dict(old=old,new=new,fine=fine,score=sc,values=values)
            if k==8:
                assert old==new==fine
                assert sc[0]==(884 if new in ('1230','3012') else 940)
    selections=records
    for k,expected in [(1,[956,956,915.5,891,892,892]),
                       (6,[1133,1133,1039.5,1026.25,1096.25,1096.25]),
                       (8,[1215.75,1215.75,1087.25,1087.25,1087.25,1196.75])]:
        means=list(map(mean,zip(*(r['values'] for (a,o),r in records.items() if k==a))))
        assert means==expected,(k,means)
        print('k',k,means)
    assert records[1,'F0']['old']=='2301' and records[1,'R0']['old']=='3012'
    assert [records[1,x]['fine'] for x in ('F0','R0')]==['1302','2301']
    r0=tp.scenario('R0',1)
    f8=tp.scenario('F0',8)
    assert strategy.choose('temporal',r0)[0]=='3210'
    assert strategy.predict('3012',r0)==(235,581,90678)
    assert strategy.predict('0312',r0)==(235,581,95214)
    assert strategy.predict('2301',r0)==(280,654,97216)
    assert strategy.predict('0123',r0)==(280,618,100380)
    assert records[1,'R0']['values']==[946,946,940,893,893,893]
    assert foreground_ready_times(f8)[2]==[520,296,72,816]
    assert tp.choose_timing(f8)=='1230'
    # Verify flit replay from original Rx logs, with all numbers used in diagrams.
    traces={}
    for k,order,placement in [(1,'R0','3012'),(1,'R0','2301'),(8,'F0','1230'),(8,'F0','2301')]:
        spec=tp.scenario(order,k)
        path=(Path('results_s16_v1/runs/r50_conv4_3x3_stripes_cyclic_reverse_s16') if k==1
              else Path('timing_gem5_v2/runs/k8_F0'))/placement
        assert foreground_ready_times(js(path/'scenario.json'))==foreground_ready_times(spec)
        flows=scheduled_flows(placement,spec)
        actual=receive_events(path/'trace.log',[(f['src'],f['dst']) for f in flows])
        modeled=fm.simulate(flows)['received']
        by_block={}
        for flow in flows:
            s,t,b=flow['src'],flow['dst'],flow['block']
            assert sorted(x[0] for x in actual[s,t])==sorted(modeled['F',s,t])
            by_block.setdefault(b,[]).extend(actual[s,t])
        for b,rec in by_block.items():
            rec.sort()
            assert len(rec)==len(set(t for t,*_ in rec))==[630,630,840,840][b]
        assert max(r[-1][0] for r in by_block.values())==totals[k,order,placement]
        traces[k,placement]=by_block
    assert [v[1] for v in traces[1,'3012'][2][:20]]==[9,10,13,14]*5
    assert [v[0] for v in traces[1,'3012'][2][:20]]==list(range(23,43))
    assert traces[1,'3012'][2][20][0]==49
    for k,p,b,first,idle,last in [(1,'3012',2,23,78,940),(1,'2301',2,30,24,893),
        (8,'2301',2,86,269,1194),(8,'1230',2,86,66,991),(8,'2301',3,86,262,1187),(8,'1230',3,93,144,1076)]:
        a=traces[k,p][b]
        assert (a[0][0],a[-1][0],a[-1][0]-a[0][0]+1-len(a))==(first,last,idle)
    packed=csvdata('pacing_v1/comparison.csv')
    assert len(packed)==8 and all(r['model_cycles']==r['gem5_cycles'] for r in packed)
    replay=js('model_v1/replay.json')['groups']
    assert all(replay[g]['exact_batch_matches']==24 for g in ('cyclic','cyclic_reverse'))
    assert [int(r['gem5_cycles']) for r in packed]==[909,872,882,872,913,890,869,926]
    ranked=csvdata('timing_fixed_v2/rank_bounds.csv')
    assert all(float(r['mean_lower_bound'])>1196.75 for r in ranked if r['placement']!='2301')
    opt=csvdata('timing_order_v2/optima.csv')
    assert len(opt)==8 and sum(int(r['measured']) for r in opt)==114 and sum(int(r['excluded']) for r in opt)==78
    assert all(r['chosen']==records[8,r['order']]['new'] and int(r['gap_cycles'])==0 for r in opt)
    paired=csvdata('multipath_v1/comparison_v2/paired.csv')
    ordered=[r for r in paired if r['stage']=='main' and r['routing']=='xy']
    assert len(ordered)==8 and all(records[8,r['order']]['new']==r['choice'] and
             records[8,r['order']]['values']==list(map(lambda c:int(float(r[c])),('volume','volume','timing','timing','timing','ref'))) for r in ordered)
    table=[r for r in paired if r['stage']=='main' and r['routing']=='table']
    assert [mean(float(v[f]) for v in table) for f in ('volume','timing')]==[1184,996.375]
    assert js('timing_gem5_v2/audit46/pairings.json')['assignments']==2520
    print('Verified 4 raw traces, P=1 reference, P=2/P=5, 8 main schedules, and k=6 model-only estimates.')
evaluate()
