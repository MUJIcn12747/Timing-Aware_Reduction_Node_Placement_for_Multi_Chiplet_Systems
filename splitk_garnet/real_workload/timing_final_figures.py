"""Additional final-stage figures from audited Garnet measurements."""
import json
from statistics import mean
import pacing_figures as dr
from pacing_figures import start,label,rect,line,dot,NAVY,G,TEAL,B,O,LIGHT,BG,WHITE
from timing_study import gain
from audit_pacing import csvread
from endpoint_diagnostics import write_csv
from audit_timing_v2 import OUT
from collections import defaultdict
AUDIT = OUT / "audit_final"
from verify_fixed_v2 import DEST


def save(folder,name):
    dr.im.save(folder/(name+'.png'),optimize=True)


def delays():
    pairs=csvread(AUDIT/'delay_pairs.csv')
    groups=defaultdict(list)
    for row in pairs:
        groups[row['pair']].append(row)
    values=[]
    for mask,group in sorted(groups.items()):
        assert len(group)==8 and len({r['order'] for r in group})==8
        f,t=(mean(int(r[key]) for r in group) for key in ('fixed_cycles','temporal_cycles'))
        values.append(dict(pair=mask,delay_chiplets='、'.join(mask),fixed_cycles=f,temporal_cycles=t,
                           saved_cycles=f-t,gain_pct=gain(f,t),
                           wins=sum(int(r['saved_cycles'])>0 for r in group),
                           ties=sum(int(r['saved_cycles'])==0 for r in group),
                           losses=sum(int(r['saved_cycles'])<0 for r in group)))
    assert len(values)==6 and sum(r['wins'] for r in values)==36
    write_csv(AUDIT/'delay_summary.csv',values)
    start(418)
    label(22,27,'两片同时晚启动时，六组调度的平均收齐时间都缩短',23,NAVY,1,'lm')
    label(22,62,'每组包含 8 种调度，选中两片各晚启动 650 周期。连线越长，平均节省的周期越多。',16,G,0,'lm')
    label(81,102,'晚启动的芯片',16,NAVY,1)
    for x,col,desc in ((303,TEAL,'时序策略'),(538,O,'固定 2301')):
        dot(x,102,6,col)
        label(x+14,102,desc,16,col,1,'lm')
    label(910,102,'时间缩短',16,NAVY,1)
    X=lambda v:165+(v-1500)*1.68
    for v in range(1500,1901,100):
        line([(X(v),125),(X(v),365)],LIGHT,1)
        label(X(v),389,f'{v:,}',15,G)
    label(902,389,'周期',15,G)
    for i,r in enumerate(values):
        y=143+41*i
        label(81,y,r['delay_chiplets'],17,NAVY,1)
        f,t=r['fixed_cycles'],r['temporal_cycles']
        line([(X(t),y),(X(f),y)],'#A6BFCA',3)
        for value,side,col,anchor in ((t,-1,TEAL,'rm'),(f,1,O,'lm')):
            dot(X(value),y,6,col)
            label(X(value)+side*13,y,f'{value:,.3f}',15,col,1,anchor)
        label(910,y,f"{r['gain_pct']:.2f}%",17,TEAL,1)
    save(AUDIT,'all_delays')


def fixed_bounds():
    rows=csvread(DEST/'rank_bounds.csv')
    groups=defaultdict(list)
    for row in rows:
        groups[float(row['mean_lower_bound']),int(row['measured'])].append(row['placement'])
    items=sorted(groups.items())
    (best,_),winners=items[0]
    assert winners==['2301'] and len(rows)==24
    start(536)
    label(22,28,'即使按最短可能时间计算，其余固定放置也都慢于 2301',23,NAVY,1,'lm')
    label(22,65,'实心点为 8 种调度的实测均值，空心点为未测项按接收端极限计算的均值下界。',16,G,0,'lm')
    label(24,107,'放置编号（相同结果合并）',15,NAVY,1,'lm')
    label(322,107,'每种已测',15,NAVY,1)
    label(631,107,'整批平均收齐时间（周期）',15,NAVY,1)
    label(960,107,'均值或下界',15,NAVY,1,'rm')
    x=lambda v:399+(v-1195)*9.6
    for v in (1195,1205,1215,1225,1235,1240):
        line([(x(v),129),(x(v),456)],LIGHT,1)
        label(x(v),475,f'{v:,}',14,G)
    line([(x(best),128),(x(best),456)],TEAL,2)
    for i,((v,n),ids) in enumerate(items):
        y=142+i*30
        col=TEAL if i==0 else B if n==8 else G
        label(24,y,'   '.join(ids),15,col,1 if n==8 else 0,'lm')
        label(322,y,f'{n} / 8',15,col)
        if i:
            line([(x(best)+2,y),(x(v),y)],'#A6BFCA',2)
        dot(x(v),y,6,col if n==8 else WHITE,col)
        label(966,y,('' if n==8 else '≥ ')+f'{v:,.3f}',15,col,1,'rm')
    label(22,511,f'最接近的下界为 {items[1][0][0]:,.2f} 周期，比 2301 的实测均值还多 {items[1][0][0]-best:.2f} 周期。',16,TEAL,1,'lm')
    save(DEST,'rank_bounds')


def errors():
    data=json.loads((OUT/'masks.json').read_text(encoding='utf-8'))
    order=data['order_error']
    start(414)
    label(22,28,'平均绝对误差同为 325 周期，时间收益方向相反',23,NAVY,1,'lm')
    label(22,62,'各自与相同实际调度下的固定 2301 比较。正值表示时序策略更快。',16,G,0,'lm')
    rect(19,91,460,299,BG,9)
    label(249,124,'两种误差下的平均收益',18,NAVY,1)
    x=lambda v:202+16*v
    line([(x(0),163),(x(0),287)],G,1)
    for desc,v,y in [('两片晚启动',data['all_delays']['gain_pct'],192),('随机猜起点',order['uncorrelated_gain_pct'],258)]:
        col=TEAL if v>0 else O
        label(35,y,desc,16,NAVY,0,'lm')
        rect(min(x(0),x(v)),y-14,abs(x(v)-x(0)),28,col,1)
        label(max(x(0),x(v))+10,y,f'{v:+.2f}%',17,col,1,'lm')
    label(249,326,'晚启动覆盖六种组合，使用 84 次仿真。',15,G)
    label(249,355,'随机猜测对应误判率 75%，由 32 次仿真加权。',15,G)
    label(744,124,'轮转起点误判率与期望收益',18,NAVY,1)
    X=lambda q:550+392*q
    Y=lambda v:278-11.5*v
    for v in (-5,0,5,10):
        line([(X(0),Y(v)),(X(1),Y(v))],G if v==0 else LIGHT,1)
        label(X(0)-8,Y(v),f'{v}%',14,G,0,'rm')
    q=order['threshold_2301']
    cross=(X(q),Y(0))
    line([(X(0),Y(data['ideal2301']['gain_pct'])),cross],TEAL,3)
    line([cross,(X(1),Y(gain(order['fixed']['2301'],order['wrong'])))],O,3)
    dot(*cross,5,NAVY)
    label(cross[0]+7,237,f'临界点 {100*q:.2f}%',15,NAVY,1,'lm')
    line([cross,(cross[0],242)],NAVY,1)
    dot(X(.75),Y(order['uncorrelated_gain_pct']),5,O)
    for v in (0,.25,.5,.75,1):
        label(X(v),367,f'{100*v:g}%',14,G)
    save(AUDIT,'error_types')


if __name__=='__main__':
    assert json.loads((AUDIT/'audit.json').read_text(encoding='utf-8'))['status']=='PASS'
    delays()
    fixed_bounds()
    errors()
