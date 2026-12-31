"""Compare paired, audited Garnet runs. Generates a separate, write-once data bundle."""
import csv
import gzip
import json
from statistics import mean
from collections import defaultdict
from common import (HERE, REAL, ORDERS, ROUTES, PLACEMENTS, MAIN, CHIPLETS, scenario,
                    campaign_id, case_list, strategy_placements, foreground_ready_times,
                    volume_score_table)
from audit_run import (FLIT, require, trace_path, verify_config, input_fingerprint,
                       write_csv, immutable_write_text)
from timing_policy import VOLUME, VOL_TIES

STUDIES = ('main', 'vc2', 'vc8', 'fixed2', 'fixed8', 'oracle')
OUT = HERE/'comparison_v2'
def read(path):
    return json.loads(path.read_text(encoding='utf8'))

def csvrows(path):
    with path.open(encoding='utf-8-sig',newline='') as f:
        return list(csv.DictReader(f))

def write_rows(name,rows):
    write_csv(OUT/(name+'.csv'),list(rows[0]),[list(r.values()) for r in rows])

def gain(b,t):
    return 100*(b-t)/b

def record(b,t):
    return '/'.join(str(x) for x in (sum(j<i for i,j in zip(b,t)),
                                      sum(j==i for i,j in zip(b,t)),
                                      sum(j>i for i,j in zip(b,t))))

def root(s):
    return HERE/'runs'/s/campaign_id(s)

def fetch(s):
    path=root(s)
    planned=case_list(s)
    results=csvrows(path/'summary_r1.csv')
    meta=read(path/'analysis_r1.json')
    require(len(planned)==len(results)==meta['runs'] and meta['stage']==s, s+' incomplete')
    available={(r['order'],r['placement'],r['routing']):r for r in results}
    rows={}
    for case in planned:
        o,p,r=key=tuple(case[k] for k in ('order','placement','routing'))
        summary=available[key]
        matches=[]
        for f in sorted((path/o/p/r).glob('rep_00*/summary.json')):
            rec=read(f)
            if rec['input_fingerprint']!=input_fingerprint(case):
                continue
            if not all(float(rec[k])==float(summary[k]) for k in
                       ('repeat','batch_cycles','unique_packet_routes','flows_with_multiple_routes',
                        'peak_directed_link_flits')):
                continue
            require([rec[k] for k in ('flow_count','injected_packets','received_packets',
                'received_flits','flit_hops','cross_chiplet_flit_hops')]==[12,588,588,2940,7840,3920],str(f))
            require(rec['flows_with_multiple_routes']==(4 if r=='table' else 0),str(f))
            require(rec['batch_cycles']==rec['last_tail_tick']/1000-rec['foreground_origin_cycle'],str(f))
            require(rec['trace_bytes']==trace_path(f.parent).stat().st_size,str(f))
            verify_config(f.parent,r,case.get('vcs',4),case.get('depth',4))
            matches.append((rec,f.parent))
        require(matches and all(a==matches[0][0] for a,_ in matches),str(key))
        rows[key]=matches[0]
    return rows

def endpoints(rows):
    out=[]
    for p in ('0123','1230'):
        rec,folder=rows['F0',p,'table']
        times=defaultdict(list)
        log=trace_path(folder)
        with (gzip.open(log,'rt') if log.suffix=='.gz' else log.open()) as f:
            for line in f:
                if 'Recieved flit:' in line or 'Received flit:' in line:
                    times[int(FLIT.search(line)[6])].append(int(line.split(':',1)[0])//1000)
        for b,c in enumerate(map(int,p)):
            dest=CHIPLETS[c][b]
            v=times[dest]
            require(len(v)==len(set(v))==[630,630,840,840][b],'NI throughput mismatch')
            out.append(dict(placement=p,block=b,dest=dest,first=min(v),last=max(v),
                            flits=len(v),idle=max(v)-min(v)+1-len(v),
                            peak_directed_link_flits=rec['peak_directed_link_flits']))
        require(max(x['last'] for x in out if x['placement']==p)==rec['batch_cycles'],'end mismatch')
    return out

def shift(o,d):
    return o[0]+str((int(o[1])+d)%4)

def build():
    stages={s:fetch(s) for s in STUDIES}
    main=stages['main']
    xyold=csvrows(REAL/'timing_gem5_v2/order.csv')
    xy={(r['order'],r['placement']):float(r['gem5_cycles']) for r in xyold}
    multi={(o,p):r['batch_cycles'] for (o,p,route),(r,_) in stages['oracle'].items()}
    require(len(xy)==32 and len(multi)==192,'missing measured combinations')
    same=0
    for (o,p,rt),(r,_) in main.items():
        require(r['batch_cycles']==(xy if rt=='xy' else multi)[o,p], 'Inconsistent rerun')
        if rt=='table':
            same+=int(r['trace_sha256']==stages['oracle'][o,p,rt][0]['trace_sha256'])
    plans={o:strategy_placements(o) for o in ORDERS}
    choices={o:data['timing_xy'] for o,data in plans.items()}
    require(all(data['timing_xy']==data['timing_table_tiebreak'] and
                data['round_robin']==data['volume_table_expected']=='0123'
                for data in plans.values()),'Unexpected strategy selection')
    spec=scenario('F0',MAIN)
    scores={p:volume_score_table(p,spec) for p in PLACEMENTS}
    require(len(VOL_TIES)==16 and min(VOL_TIES)=='0123' and
            [p for p,v in scores.items() if v==min(scores.values())]==['0123'],'Baseline mismatch')
    ranking=sorted([dict(placement=p,mean_cycles=mean(multi[o,p] for o in ORDERS),
                xy_peak=VOLUME[p][0],xy_squares=VOLUME[p][1],
                table_peak=scores[p][0],table_squares=scores[p][1]) for p in PLACEMENTS],
                key=lambda a:(a['mean_cycles'],a['placement']))
    best=ranking[0]['placement']
    fixed=[r['placement'] for r in ranking if r['mean_cycles']==ranking[0]['mean_cycles']]
    opts=[]
    for o in ORDERS:
        ranking_o=sorted((multi[o,p],p) for p in PLACEMENTS)
        low=ranking_o[0][0]
        opts.append(dict(order=o,chosen=choices[o],volume=multi[o,'0123'],ref=multi[o,'2301'],
                  best_fixed=multi[o,best],timing=multi[o,choices[o]],minimum=low,
                  gap=multi[o,choices[o]]-low,winners=' '.join(p for t,p in ranking_o if t==low),
                  runner_up=ranking_o[1][0],runner_up_p=ranking_o[1][1]))
    combos=[]; detail=[]; inventory=[]
    for s,raw in stages.items():
        for (o,p,rt),(row,path) in raw.items():
            inventory.append(dict(stage=s,order=o,placement=p,routing=rt,vcs=row.get('vcs',4),
                depth=row.get('depth',4),cycles=row['batch_cycles'],routes=row['unique_packet_routes'],
                peak_flits=row['peak_directed_link_flits'],sha256=row['trace_sha256'],
                directory=path.relative_to(HERE).as_posix()))
        if s=='oracle':
            continue
        for rt in ROUTES:
            def value(o,p):
                return raw[o,p,rt][0]['batch_cycles']
            b=[value(o,'0123') for o in ORDERS]
            ref=[value(o,'2301') for o in ORDERS]
            t=[value(o,choices[o]) for o in ORDERS]
            vc,depth=row.get('vcs',4),row.get('depth',4)
            combos.append(dict(stage=s,routing=rt,vcs=vc,depth=depth,slots=vc*depth,
                       volume=mean(b),ref=mean(ref),timing=mean(t),
                       gain_vs_volume=gain(mean(b),mean(t)),gain_vs_ref=gain(mean(ref),mean(t)),
                       wtl_volume=record(b,t),wtl_ref=record(ref,t)))
            for i,o in enumerate(ORDERS):
                detail.append(dict(stage=s,routing=rt,order=o,choice=choices[o],volume=b[i],
                                   ref=ref[i],timing=t[i],saved=b[i]-t[i]))
    errors=[]; shifted=[]; thresholds=[]; pairs=[]
    for rt,grid,best_p in [('xy',xy,'2301'),('table',multi,best)]:
        for d in range(4):
            values=[]
            for o in ORDERS:
                actual=shift(o,d)
                R=foreground_ready_times(scenario(o,MAIN))
                A=foreground_ready_times(scenario(actual,MAIN))
                mae=mean(abs(a-r) for actual_row,plan_row in zip(A,R) for a,r in zip(actual_row,plan_row))
                pairs.append(dict(route=rt,planned=o,actual=actual,shift=d,chosen=choices[o],
                        cycles=grid[actual,choices[o]],mae=mae))
                values.append((grid[actual,choices[o]],mae))
            shifted.append(dict(route=rt,shift=d,cycles=mean(v[0] for v in values),mae=mean(v[1] for v in values)))
        correct=shifted[-4]['cycles']
        wrong=mean(r['cycles'] for r in shifted[-3:])
        for label,p in [('volume','0123'),('reference','2301'),('best_fixed',best_p)]:
            base=mean(grid[o,p] for o in ORDERS)
            require(wrong>correct,'Wrong-shift scenarios did not increase time')
            q=(base-correct)/(wrong-correct)
            thresholds.append(dict(route=rt,baseline=label,placement=p,mean_baseline=base,
                        correct=correct,wrong=wrong,break_even_pct=q*100 if 0<=q<=1 else None))
            for pct in range(101):
                cycles=correct+(wrong-correct)*pct/100
                errors.append(dict(route=rt,baseline=label,placement=p,q_pct=pct,
                    cycles=cycles,gain_pct=gain(base,cycles),ready_mae=mean(r['mae'] for r in shifted[-3:])*pct/100))
    ep=endpoints(main)
    for name,rows in [('runs',inventory),('policies',combos),('paired',detail),('table_optima',opts),
                      ('table_fixed',ranking),('misclassification',errors),('thresholds',thresholds),
                      ('shifts',shifted),('shift_pairs',pairs),('f0_receivers',ep)]:
        write_rows(name,rows)
    info=dict(campaigns={s:campaign_id(s) for s in STUDIES},total=len(inventory),
              distinct=len({(i['order'],i['placement'],i['routing'],i['vcs'],i['depth']) for i in inventory}),
              table_rerun_hash_matches=same,choices=choices,best_table_fixed=fixed,
              main_choices_optimal=sum(i['gap']==0 for i in opts),table_optimum_mean=mean(i['minimum'] for i in opts),
              table_best_fixed_record=record([i['best_fixed'] for i in opts],[i['timing'] for i in opts]))
    immutable_write_text(OUT/'checks.json',json.dumps(info,indent=2)+'\n')
    return info

if __name__=='__main__':
    print(json.dumps(build(),indent=2))
