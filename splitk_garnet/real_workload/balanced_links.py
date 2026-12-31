"""Use equal placement and schedule frequencies to match aggregate traffic on every link."""
import argparse
from collections import Counter
from statistics import mean
from timing_policy import ORDERS, MAIN, ZERO, PLACEMENTS, choose_timing, scenario, VOLUME
from timing_study import DATA, RING, grid_read, jobs, gain
from run_timing import OUT, REG
from traffic import chip, route
from audit_pacing import csvread, read, check, write_csv
from evaluate import link_counts


def paired(mode):
    measured = mode=='measured'
    folder = OUT if measured else DATA
    orders = {o:scenario(o,MAIN) for o in ORDERS}
    key = {o:choose_timing(spec) for o,spec in orders.items()}
    edges = [(i,j) for i in range(16) for j in range(16) if len(route(i,j))==2]
    check(len(edges)==48,'Not a 4 by 4 mesh')
    volumes = {p:link_counts(p,orders['F0']) for p in PLACEMENTS}
    check(len({tuple(sorted(x.items())) for x in volumes.values()})==24,'New equivalence classes')
    check(len({VOLUME[p] for p in RING})==1,'Policy scores are unequal')
    cycles, loads = {}, {}
    if measured:
        check((OUT/'registered.json').read_bytes()==REG.read_bytes(),'Different plan')
        check(read(OUT/'order.json')['status']=='MEASURED','No measured table')
        for r in csvread(OUT/'order.csv'):
            o,p = r['order'],r['placement']
            root = OUT/'runs'/r['scenario']/p
            check(read(root/'scenario.json')==orders[o],'Input differs')
            t = read(root/'scheduled_summary.json')['foreground_batch_cycles']
            check(t==int(r['gem5_cycles']) and (o,p) not in cycles,'Timing mismatch')
            cycles[o,p] = t
            loads[o,p] = {(int(v['source']),int(v['destination'])):int(v['observed_flits'])
                          for v in csvread(root/'link_flits.csv')}
    else:
        grid = grid_read(DATA,'model_grid',jobs()['model_grid'])
        for o in ORDERS:
            for p in RING:
                cycles[o,p] = grid[o,MAIN,ZERO,p]
                loads[o,p] = link_counts(p,orders[o])
    check(set(cycles)=={(o,p) for o in ORDERS for p in RING},'Need 8 schedules x 4 owners')
    check(all(v==volumes[p] for (o,p),v in loads.items()),'Per-link mismatch')
    # For each actual order, evaluate all four placements once in the blind arm.
    # The matched arm reuses the correct choice four times, as deterministic weights.
    blind = [(o,p) for o in ORDERS for p in RING]
    matched = [(o,key[o]) for o,p in blind]
    for column in (0,1):
        check(Counter(v[column] for v in matched)==Counter(v[column] for v in blind),'Unbalanced')
    records = [dict(source=mode,order=o,blind=p,matched=key[o],blind_cycles=cycles[o,p],
                    matched_cycles=cycles[o,key[o]],cycles_saved=cycles[o,p]-cycles[o,key[o]])
               for o,p in blind]
    totals = []
    for a,b in edges:
        values = [sum(loads[pair].get((a,b),0) for pair in arm) for arm in (matched,blind)]
        totals.append(dict(source=a,destination=b,cross_chiplet=int(chip(a)!=chip(b)),matched=values[0],
                           blind=values[1],difference=values[1]-values[0]))
    check(all(x['difference']==0 for x in totals),'Link traffic differs')
    check(sum(x['blind'] for x in totals)==32*7840 and
          sum(x['blind']*x['cross_chiplet'] for x in totals)==32*3920,'Bad hop count')
    a = mean(cycles[pair] for pair in matched)
    b = mean(cycles[pair] for pair in blind)
    write_csv(folder/'balanced_links.csv',totals)
    write_csv(folder/'balanced_pairs.csv',records)
    source = 'Garnet 实测配对' if measured else '逐 Flit 模型预测，待实测'
    text = f"""# 每条有向链路总量相同的配对对照

{source}。8 种实际调度等权，每种调度的 4 个固定候选也等权。盲选组对每种调度分别用一次 0123、1230、2301、3012。时序组对同一调度重复计入 4 次相应选择的耗时。两个组各有 32 个等权条目，每种放置各出现 8 次。重复计权不增加独立样本数。

| 条件 | 平均收齐时间（周期） | 全部 Flit 跳数 | 跨片 Flit 跳数 |
| --- | ---: | ---: | ---: |
| 四种总量并列方案等权盲选 | {b:.4f} | {32*7840:,} | {32*3920:,} |
| 按预计就绪时间选择 | {a:.4f} | {32*7840:,} | {32*3920:,} |

按时序选择的平均收齐时间缩短 {gain(b,a):.2f}%。对照覆盖 48 条有向链路，逐条总量差均为 0。相等范围为整组加权累计，单次换放置会改变具体路径。两组的差异来自放置与任务顺序的配对关系。盲选仅覆盖上述 4 个总量并列方案。

逐链路和逐组合明细分别见 balanced_links.csv 与 balanced_pairs.csv。
"""
    (folder/'balanced.md').write_text(text,encoding='utf-8')
    return text


if __name__=='__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('source',choices=['model','measured'])
    print(paired(parser.parse_args().source))
