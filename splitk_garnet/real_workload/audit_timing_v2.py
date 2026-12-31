"""Read-only audit of the first 46 runs. Reconstruct events and compare to registration."""
import json
from statistics import mean
from collections import Counter
from audit_pacing import frame, csvread
from audit_extension import check_run, runner, check, read, write_csv
from timing_policy import ORDERS, MAIN, ZERO, PLACEMENTS, FALLBACK, scenario, choose_timing
from timing_study import RING, gain
from run_timing import OUT, REG, HERE, DELAYS, plan, score, SIZES, simple_bound
from traffic import foreground_ready_times, scheduled_flows, route, chip

SHA = 'c7bda8bd23d5edf0985d8878d766505d8c8f278da8dc6f1af4972eb7e6a7b60b'
AUDIT = OUT/'audit46'


def shifted(order,d):
    return order[0]+str((int(order[1])+d)%4)


def main():
    design = read(REG)
    check(runner.digest(REG)==runner.digest(OUT/'registered.json')==SHA and design==plan(),'Registration drift')
    src = csvread(OUT/'all.csv')
    check(len(src)==46 and len({(r['scenario'],r['placement']) for r in src})==46,'Missing or duplicate runs')
    for key in ('pilot','ideal','order','all'):
        check(csvread(OUT/(key+'.csv'))==src[:SIZES[key]],'Stage mismatch')
    rows, endpoints, flows, volumes, times = [], [], [], {}, {}
    for i,(r,saved) in enumerate(zip(design['predictions'][:46],src),1):
        p,o,delay = r['placement'],r['order'],tuple(r['delays'])
        spec = design['cases'][r['scenario']]
        folder = OUT/'runs'/spec['name']/p
        data = check_run(folder,spec,p,design['binary'])
        check(all(r[k]==data[k] for k in r.keys() & data.keys()),'Run identity')
        new = {**r,**data}
        check({k:str(x) for k,x in new.items()}==saved,'Stored row drift for '+str(folder))
        summary = read(folder/'scheduled_summary.json')
        ready = foreground_ready_times(spec)
        origin = min(map(min,ready))
        check(summary['foreground_start_cycle']==origin,'Incorrect time origin')
        check(summary['peak_directed_link_flits']==560,'Unexpected peak load')
        for f in scheduled_flows(p,spec):
            key = "F:{}->{}".format(f['src'],f['dst'])
            check(summary['injection_cycles'][key]==[f['start']+t*f['period'] for t in range(f['count'])],
                  'Actual request times differ from registered schedule')
        a,b = frame(folder,spec,p,o,1)
        check(len(a)==12 and len(b)==4,'Flow/endpoint count')
        for dst in b:
            j = dst['block']
            dst.update(local_ready=ready[j][int(p[j])],last_ready=max(ready[j]),
                       remote_ready=max(t for s,t in enumerate(ready[j]) if s!=int(p[j])))
            dst['complete'] = max(dst['local_ready'],dst['last'])-origin
            dst['origin'] = origin
            dst['scenario'] = spec['name']
            check(dst['last']==summary['foreground_block_last_tail_cycles'][str(j)],'Incorrect tail')
        check(max(v['complete'] for v in b)==data['gem5_cycles'],'Endpoint accounting')
        flows.extend(dict(scenario=spec['name'],**v) for v in a)
        endpoints.extend(b)
        times[o,delay,p] = data['gem5_cycles']
        observed = {(int(x['source']),int(x['destination'])):int(x['observed_flits']) for x in csvread(folder/'link_flits.csv')}
        check(volumes.setdefault(p,observed)==observed,'Fixed placement link volume changed')
        rows.append(new)
        if i%8==0 or i==46:
            print('TRACE PASS',i,'of 46',flush=True)
    check(len(set(r['trace_sha256'] for r in rows))==46,'Repeated trace')
    for key in ('pilot','ideal','order','all'):
        check(read(OUT/(key+'.json'))==dict(status='MEASURED',**score(rows[:SIZES[key]],design['policy'])),'Summary drift')
    AUDIT.mkdir(exist_ok=True)
    selection = {o:choose_timing(scenario(o,MAIN)) for o in ORDERS}
    check(selection==design['policy'] and Counter(selection.values())==Counter({p:2 for p in RING}),'Unbalanced policy')
    cases = []
    for o,p in selection.items():
        v,w = [(times[o,d,p],times[o,d,FALLBACK]) for d in (ZERO,DELAYS[0])]
        cases.append(dict(order=o,policy=p,nominal=v[0],fixed2301=v[1],saved=v[1]-v[0],
                          fixed0123=times[o,ZERO,'0123'],delayed=w[0],delay_fixed2301=w[1],
                          delay_saved=w[1]-w[0],best_of_four=min(times[o,ZERO,q] for q in RING)))
    links = csvread(OUT/'balanced_links.csv')
    all_edges = {(i,j) for i in range(16) for j in range(16) if len(route(i,j))==2}
    check({(int(r['source']),int(r['destination'])) for r in links}==all_edges and len(links)==48,'Edges')
    for row in links:
        edge = int(row['source']),int(row['destination'])
        matched = sum(4*volumes[selection[o]].get(edge,0) for o in ORDERS)
        blind = sum(volumes[p].get(edge,0) for o in ORDERS for p in RING)
        check(matched==blind==int(row['matched'])==int(row['blind']) and int(row['difference'])==0 and
              int(row['cross_chiplet'])==int(chip(edge[0])!=chip(edge[1])),'Link mismatch')
    pairs = csvread(OUT/'balanced_pairs.csv')
    check(len(pairs)==32 and {(r['order'],r['blind']) for r in pairs}=={(o,p) for o in ORDERS for p in RING},'Pair coverage')
    for row in pairs:
        o = row['order']
        check(row['matched']==selection[o] and int(row['blind_cycles'])==times[o,ZERO,row['blind']]
              and int(row['matched_cycles'])==times[o,ZERO,row['matched']] and
              int(row['cycles_saved'])==int(row['blind_cycles'])-int(row['matched_cycles']),'Pair values')
    totals = [sum(int(x['matched']) for x in links if not cross or int(x['cross_chiplet'])) for cross in (False,True)]
    check(totals==[250880,125440],'Hop totals')
    blind = mean(int(r['blind_cycles']) for r in pairs)
    reference = mean(r['fixed2301'] for r in cases)
    ideal = mean(r['nominal'] for r in cases)
    delayed = mean(r['delayed'] for r in cases)
    delay_ref = mean(r['delay_fixed2301'] for r in cases)
    rotations, held = [], []
    for d in range(4):
        individual, errors = [], []
        for o in ORDERS:
            planned = foreground_ready_times(scenario(o,MAIN))
            actual = foreground_ready_times(scenario(shifted(o,d),MAIN))
            errors.extend(abs(a-b) for row1,row2 in zip(planned,actual) for a,b in zip(row1,row2))
            individual.append(times[shifted(o,d),ZERO,selection[o]])
        rotations.append(dict(shift=d,mean_cycles=mean(individual),mae=mean(errors)))
    check(mean(x['mean_cycles'] for x in rotations)==blind,'Projection to independent starting columns')
    bad = mean(x['mean_cycles'] for x in rotations[1:])
    check(ideal<reference<bad,'No break-even point')
    threshold = (reference-ideal)/(bad-ideal)
    check(abs(threshold-read(OUT/'all.json')['order_error']['threshold_2301'])<1e-10,'Threshold drift')
    for p in PLACEMENTS:
        mins = [times.get((o,ZERO,p),simple_bound(scenario(o,MAIN),p)) for o in ORDERS]
        held.append(dict(placement=p,measured=sum((o,ZERO,p) in times for o in ORDERS),mean_lower_bound=mean(mins)))
    best_bound = min(x['mean_lower_bound'] for x in held)
    check(best_bound==read(OUT/'all.json')['fixed_mean_lower_bound'],'Lower bound drift')
    note = dict(status='PASS',scope='all, first 46 runs',registration_sha256=SHA,
                shots=len(rows),new_gem5_runs=0,distinct_traces=len({r['trace_sha256'] for r in rows}),
                batch_matches=sum(r['gem5_cycles']==r['predicted'] for r in rows),
                **{k:sum(r[k] for r in rows) for k in ('source_head_slots','mismatched_source_head_slots',
                  'receive_slots','mismatched_receive_slots','flow_count','mismatched_flow_finishes','gem5_elapsed_seconds')},
                trace_mib=sum(r['trace_bytes'] for r in rows)/2**20,peak_rss_mib=max(r['gem5_peak_rss_kib'] for r in rows)/1024,
                matched=ideal,reference=reference,matched_gain=gain(reference,ideal),blind=blind,
                balanced_gain=gain(blind,ideal),balanced_edges=48,balanced_hops=totals,
                delayed=delayed,delayed_reference=delay_ref,delayed_gain=gain(delay_ref,delayed),
                error75_gain=gain(reference,blind),wrong_mean=bad,break_even=threshold,
                min_fixed_bound=best_bound, min_gain=gain(best_bound,ideal),
                best_of_four_hits=sum(r['nominal']==r['best_of_four'] for r in cases))
    for key,records in [('per_order',cases),('endpoints',endpoints),('flows',flows),('rotation',rotations),('bounds',held)]:
        write_csv(AUDIT/(key+'.csv'),records)
    (AUDIT/'audit.json').write_text(json.dumps(note,indent=2)+'\n',encoding='utf-8')
    print(json.dumps(note,indent=2))


if __name__=='__main__':
    main()
