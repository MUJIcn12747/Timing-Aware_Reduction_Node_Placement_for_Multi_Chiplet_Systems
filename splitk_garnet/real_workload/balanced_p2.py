"""Retrospective matched and swapped comparisons using only existing P=2 Garnet traces."""
from statistics import mean
from audit_extension import check_run, runner, read, check, write_csv, csvread
from audit_pacing import PLAN_SHA
from pacing_check import OUT, PLAN
from screen_pacing import PHASES, input_case
from timing_study import gain, DATA
from strategy import volume_score
from traffic import route, chip


def replay():
    check(runner.digest(PLAN)==PLAN_SHA,'Pacing plan changed')
    reg = read(PLAN)
    prior = read(OUT/'audit.json')
    archive = {(r['scenario'],r['placement']):r['trace_sha256'] for r in prior['details']}
    placements = ['0123','0132','0312']
    table, volumes, chosen, records = {}, {}, {}, []
    for ph in PHASES:
        spec = input_case(ph,2)
        predicted = {r['placement']:r['model_cycles'] for r in reg['predictions']
                     if r['phase']==ph and r['period']==2}
        check(set(predicted)==set(placements),'Missing prospective measurements')
        chosen[ph] = min(predicted,key=predicted.get)
        for p in placements:
            out = OUT/'verified_runs/runs'/spec['name']/p
            result = check_run(out,spec,p,reg['binary_sha256'])
            check(result['trace_sha256']==archive[spec['name'],p],'Trace changed')
            check(volume_score(p,spec)==(112,117600),'Volume score')
            table[ph,p] = result['gem5_cycles']
            volumes[ph,p] = {(int(r['source']),int(r['destination'])):int(r['observed_flits'])
                             for r in csvread(out/'link_flits.csv')}
            records.append(dict(phase=ph,placement=p,predicted=predicted[p],measured=table[ph,p],
                                selected=int(chosen[ph]==p),path=out.relative_to(DATA.parent).as_posix()))
    f,r = PHASES
    a,b = chosen[f],chosen[r]
    check({a,b}==set(placements[:2]),'Unexpected choices')
    # Same two placements, simply change which scenario gets which placement.
    matched, swapped = [(f,a),(r,b)], [(f,b),(r,a)]
    links = []
    for i in range(16):
        for j in range(16):
            if len(route(i,j))!=2:
                continue
            x,y = [sum(volumes[pair].get((i,j),0) for pair in arm) for arm in (matched,swapped)]
            check(x==y,'Different link counts')
            links.append(dict(source=i,destination=j,matched=x,swapped=y,difference=x-y,
                              cross_chiplet=int(chip(i)!=chip(j))))
    check(len(links)==48 and sum(t['matched'] for t in links)==15680 and
          sum(t['matched']*t['cross_chiplet'] for t in links)==7840,'Incomplete links')
    write_csv(DATA/'p2_gem5_links.csv',links)
    write_csv(DATA/'p2_gem5_times.csv',records)
    good,bad = [mean(table[x] for x in arm) for arm in (matched,swapped)]
    fixed = {p:mean(table[ph,p] for ph in PHASES) for p in placements}
    best = min(fixed,key=fixed.get)
    blind = (good+bad)/2
    cross = (fixed[best]-good)/(bad-good)
    mae = mean(abs(x-y) for bb,cc in zip(input_case(f,2)['foreground_blocks'],input_case(r,2)['foreground_blocks'])
               for x,y in zip(bb['start_by_chiplet'],cc['start_by_chiplet']))
    text = f"""# 从已有实测复核每条链路总量相同的配对

固定 P=2，按既有预测在先前登记的三个候选中选择。正向选 {a}，反向选 {b}。两组对调放置后使用同一对候选各一次，48 条有向链路的两次累计 Flit 数逐条相等。

| 比较对象 | 对照平均周期 | 匹配平均周期 | 相对缩短 |
| --- | ---: | ---: | ---: |
| 强制对调 | {bad:g} | {good:g} | {gain(bad,good):.2f}% |
| 两候选与两调度独立等权 | {blind:g} | {good:g} | {gain(blind,good):.2f}% |
| 三候选中最优固定 {best} | {fixed[best]:g} | {good:g} | {gain(fixed[best],good):.2f}% |

若两个方向等权且误判概率均为 q，按实测组合加权，期望周期为 {good:g} + {bad-good:g}q。相对固定 {best} 的收益消失点为 {100*cross:.2f}%。一次方向误判时，16 个预计就绪时刻的平均绝对误差为 {mae:g} 周期。此处是两种方向的误判模型，不能当作逐包独立扰动的临界值。

这是对 6 次已完成仿真的事后配对，未再启动 gem5。强制对调只用来检验机制。与固定 {best} 的逐链路累计量可能不同。数据详见 p2_gem5_times.csv 和 p2_gem5_links.csv。
"""
    (DATA/'p2_gem5.md').write_text(text,encoding='utf-8')
    print(text)


if __name__=='__main__':
    replay()
