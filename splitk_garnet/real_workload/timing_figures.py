"""Render two research figures and one measured-vs-control comparison from local data."""
from statistics import mean
import json
import pacing_figures as draw
from pacing_figures import start, label, rect, line, dot, table, NAVY, G, TEAL, B, O, LIGHT, BG, WHITE
from timing_policy import scenario, choose_timing, foreground_ready_times
from timing_study import DATA, FALLBACK
from flit_model import simulate
from traffic import scheduled_flows
from endpoint_diagnostics import write_csv


def save(filename):
    draw.im.save(DATA/(filename+'.png'),optimize=True)


def measured():
    start(355)
    label(28,31,'相同的两种放置，调度与放置的配对决定收齐时间',24,NAVY,1,'lm')
    label(28,67,'Garnet 实测配对   /   P = 2   /   0123 与 0132 各使用一次，48 条有向链路的两次累计总量逐条相等',15,G,0,'lm')
    rows = table('timing_v2/p2_gem5_times.csv')
    left = {(r['phase'],r['placement']):int(r['measured']) for r in rows}
    groups = ['cyclic','cyclic_reverse']
    picks = {r['phase']:r['placement'] for r in rows if int(r['selected'])}
    x = [215,355]
    y = lambda v:260-(v-870)*3
    for t in (880,900):
        line([(x[0],y(t)),(x[1],y(t))],LIGHT,1)
    for p,c in (('0123',B),('0132',O)):
        points = [(xx,y(left[ph,p])) for xx,ph in zip(x,groups)]
        line(points,c,3)
        for i,(xx,yy) in enumerate(points):
            dot(xx,yy,6,c)
            v = left[groups[i],p]
            label(xx+(-13 if not i else 13),yy,f'{p}   {v}' if not i else f'{v}   {p}',17,c,1,'rm' if not i else 'lm')
    for xx,txt in zip(x,['正向','反向']):
        label(xx,296,txt,17,G)
    label(285,327,'两种放置的整批收齐周期',15,G)
    good = mean(left[ph,picks[ph]] for ph in groups)
    bad = mean(left[ph,picks[groups[1-i]]] for i,ph in enumerate(groups))
    fixed = mean(left[ph,'0312'] for ph in groups)
    crit = (fixed-good)/(bad-good)
    X = lambda v:580+349*v
    Y = lambda v:260-(v-870)*3
    line([(X(0),Y(fixed)),(X(1),Y(fixed))],G,2)
    label(X(.98),Y(fixed)+15,'固定 0312',15,G,0,'rm')
    line([(X(0),Y(good)),(X(1),Y(bad))],TEAL,3)
    for xx,val in [(0,good),(1,bad)]:
        dot(X(xx),Y(val),5,TEAL)
        label(X(xx),Y(val)-19,val,16,TEAL,1)
    dot(X(crit),Y(fixed),6,NAVY)
    label(X(crit)-4,Y(fixed)-23,f'{100*crit:.1f}%',17,NAVY,1,'rm')
    for v in (0,.5,1):
        label(X(v),296,f'{v:.0%}',16,G)
    label(754,327,'方向误判率与期望周期（实测加权）',15,G)
    save('p2')


def sweep():
    start(440)
    data = [r for r in table('timing_v2/summary.csv') if r['group']=='rotation']
    label(30,30,'就绪时间差拉大后，按时序放置开始有收益',25,NAVY,1,'lm')
    label(30,65,'逐 Flit 模型预测   /   8 种调度等权   /   对照为每档 24 种放置中平均耗时最短的固定方案',16,G,0,'lm')
    for xx,color,txt in [(112,B,'时序策略的收益'),(345,LIGHT,'按场景选最优放置的收益上限')]:
        rect(xx,95,20,12,color,2)
        label(xx+28,101,txt,16,G,0,'lm')
    x = lambda i: 131+i*96
    y = lambda v: 348-11*v
    for v in range(0,21,5):
        line([(85,y(v)),(956,y(v))],LIGHT,1)
        label(73,y(v),f'{v}%',15,G,0,'rm')
    for i,r in enumerate(data):
        lo,hi = float(r['gain_pct']),float(r['upper_pct'])
        col = TEAL if i==4 else B
        rect(x(i)-25,y(hi),50,348-y(hi),LIGHT,1)
        if lo>0:
            rect(x(i)-25,y(lo),50,348-y(lo),col,1)
        else:
            line([(x(i)-24,348),(x(i)+24,348)],col,3)
        label(x(i),y(lo)-16 if lo else 333,f'{lo:.2f}' if lo else '0',16,col,1)
        label(x(i),373,r['span'],17,TEAL if i==4 else NAVY,i==4)
    label(500,411,'最早与最晚部分和的就绪时间差（周期，各档等距排列）',16,G)
    save('timing_sweep')


def errors():
    start(435)
    label(26,30,'相同的平均误差，收益方向可能相反',25,NAVY,1,'lm')
    label(26,65,'逐 Flit 模型预测   /   就绪跨度 816 周期   /   正值表示相对固定 2301 更快',16,G,0,'lm')
    err = json.loads((DATA/'model_summary.json').read_text(encoding='utf-8'))['order_error']
    panels = [('两片同时晚启动','start_delay','mae','gain_pct',1024,[0,256,512,768,1024],TEAL),
              ('轮转起点预测错误','order_error','wrong_order_pct','gain_vs_2301_pct',100,[0,25,50,75,100],O)]
    for i,(title,name,xx,yy,limit,ticks,c) in enumerate(panels):
        left = 68+493*i
        width = 398
        X = lambda v:left+width*v/limit
        Y = lambda v:282-12*v
        label(left+width/2,105,title,20,NAVY,1)
        for v in (-5,0,5,10):
            line([(left,Y(v)),(left+width,Y(v))],G if not v else LIGHT,1)
            label(left-10,Y(v),f'{v}%',14,G,0,'rm')
        for t in ticks:
            label(X(t),375,t if i==0 else f'{t}%',15,G)
        data = table('timing_v2/'+name+'.csv')
        pts = [(X(float(r[xx])),Y(float(r[yy]))) for r in data]
        line(pts,c,3)
        for n,(x,y) in enumerate(pts):
            if not i or n%5==0:
                dot(x,y,4,c)
        target = 75 if i else 325
        val = next(float(r[yy]) for r in data if float(r[xx])==target)
        x,y = X(target),Y(val)
        dot(x,y,7,c,WHITE)
        if i:
            cross = X(100*err['threshold_2301'])
            dot(cross,Y(0),5,NAVY)
            label(cross+3,248,'临界点 61.0%',16,NAVY,1)
            label(x-6,y+26,f'{val:+.2f}%',17,c,1)
        else:
            label(x+7,y-21,f'{val:+.2f}%',17,c,1)
        label(left+width/2,410,'平均绝对误差（周期）' if not i else '误判率（75% 对应平均误差 325 周期）',16,G)
    save('timing_error')


def mechanism():
    spec = scenario('F0',8)
    rows = []
    start(375)
    label(30,31,'让最晚就绪的部分和留在本地，远端传输可提前完成',24,NAVY,1,'lm')
    label(30,64,'逐 Flit 模型预测   /   正向调度 F0   /   每段线从首个到最后一个 Flit 到达，中间可能有空闲',15,G,0,'lm')
    x = lambda t:180+t*0.57
    yaxis = 305
    for t in [0,200,400,600,800,1000,1200]:
        line([(x(t),116),(x(t),yaxis)],LIGHT,1)
        label(x(t),324,t,14,G)
    label(518,355,'从最早就绪起算（周期）',15,G)
    for xx,col,txt in [(192,O,'固定 2301'),(380,TEAL,'时序 1230'),(563,NAVY,'圆点为本地就绪时刻')]:
        if col==NAVY:
            dot(xx,97,4,NAVY)
        else:
            line([(xx-8,97),(xx+12,97)],col,5)
        label(xx+22,97,txt,16,col,1,'lm')
    for j,(p,col) in enumerate([(FALLBACK,O),(choose_timing(spec),TEAL)]):
        flows = scheduled_flows(p,spec)
        trace = simulate(flows)['received']
        for b in range(4):
            sub = [f for f in flows if f['block']==b]
            ts = sorted(t for f in sub for t in trace['F',f['src'],f['dst']])
            local = foreground_ready_times(spec)[b][int(p[b])]
            r = dict(placement=p,block=b,local=local,first=ts[0],last=ts[-1],flits=len(ts),
                     idle=ts[-1]-ts[0]+1-len(ts),complete=max(local,ts[-1]))
            rows.append(r)
            y = 135+46*b+19*j
            if not j:
                label(88,y+10,'C'+str(b),18,NAVY,1)
            line([(x(ts[0]),y),(x(ts[-1]),y)],col,6)
            dot(x(local),y,5,NAVY,WHITE)
            label(x(ts[-1])+12,y,ts[-1],15,col,1,'lm')
    assert [max(r['complete'] for r in rows if r['placement']==p) for p in ('2301','1230')]==[1194,1076]
    write_csv(DATA/'example_F0.csv',rows)
    save('timing_mechanism')


if __name__=='__main__':
    measured()
    sweep()
    errors()
    mechanism()
