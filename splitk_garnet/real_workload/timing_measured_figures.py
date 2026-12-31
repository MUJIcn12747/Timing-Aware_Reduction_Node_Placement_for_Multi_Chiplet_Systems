"""Plots based exclusively on the 46 measured Garnet runs and exact reweighting."""
from collections import Counter
from statistics import mean
import pacing_figures as dr
from pacing_figures import start,label,line,dot,rect,NAVY,TEAL,G,B,O,LIGHT,BG,WHITE
from audit_timing_v2 import AUDIT, ORDERS, RING, OUT, read, csvread
from timing_study import gain


def save(name):
    dr.im.save(AUDIT/(name+'.png'),optimize=True)


def pairings():
    info = read(AUDIT/'pairings.json')
    pop = csvread(AUDIT/'pairings.csv')
    bins = Counter(int(float(r['mean_cycles'])//10)*10 for r in pop)
    assert sum(bins.values())==info['assignments']
    start(440)
    label(25,31,'逐条链路总量相同，哪一种配对收齐最快？',25,NAVY,1,'lm')
    label(25,66,'由 32 次 Garnet 实测重新配对   /   每组 8 种调度，4 种放置各用两次   /   共 2,520 种组合',16,G,0,'lm')
    X=lambda v:92+(v-1080)*3.57
    Y=lambda n:348-188*n/max(bins.values())
    for n in range(0,max(bins.values())+1,100):
        line([(X(1080),Y(n)),(X(1320),Y(n))],LIGHT,1)
        label(X(1080)-13,Y(n),n,15,G,0,'rm')
    label(20,115,'组合数',15,G,0,'lm')
    for val,n in bins.items():
        h = max(1.5,348-Y(n))
        rect(X(val)+1,348-h,33,h,TEAL if val==1080 else '#74A5C8',2)
    for v in range(1080,1321,40):
        label(X(v),369,f'{v:,}',16,G)
    x=X(info['policy'])
    line([(x,345),(x,186),(x+12,186)],TEAL,2)
    label(x+22,183,'时序策略  1,087.25',18,TEAL,1,'lm')
    label(x+22,211,'唯一最短的配对',15,G,0,'lm')
    x=X(info['average'])
    line([(x,132),(x,347)],NAVY,2)
    label(x,115,'全部配对均值  1,221.94',17,NAVY,1)
    label(796,165,'缩短 11.02%',21,TEAL,1,'lm')
    label(517,410,'每组的平均收齐时间（周期，每 10 周期一组）',16,G)
    save('pairings')


def matrix():
    start(393)
    label(22,29,'8 种调度中，按就绪时间选出的放置都在实测四候选中最快',23,NAVY,1,'lm')
    label(22,63,'Garnet 实测   /   单元格为整批收齐周期   /   绿色为时序策略选择   /   每源请求间隔 1 周期',16,G,0,'lm')
    cells = {(r['order'],r['blind']):int(r['blind_cycles']) for r in csvread(OUT/'balanced_pairs.csv')}
    picks = {r['order']:r['policy'] for r in csvread(AUDIT/'per_order.csv')}
    label(71,112,'放置',17,G,1)
    for i,o in enumerate(ORDERS):
        x=176+i*105+(i>=4)*12
        label(x,112,o,18,NAVY,1)
        for j,p in enumerate(RING):
            y=155+j*49
            if i==0:
                label(71,y,p,19,NAVY,1)
            c=cells[o,p]
            chosen=p==picks[o]
            rect(x-50,y-22,100,44,TEAL if chosen else ('#DEEAF2' if c<1250 else '#F1F5F8'),4)
            label(x,y,str(c),19,WHITE if chosen else NAVY,chosen)
    label(497,358,'每列有 4 个候选。与固定 2301 相比，6 种调度更快，2 种选择相同。',16,G)
    save('matrix')


def errors():
    a = read(AUDIT/'audit.json')
    start(411)
    label(25,31,'平均绝对误差同为 325 周期，收益方向相反',25,NAVY,1,'lm')
    label(25,67,'Garnet 实测与配对推算   /   以固定 2301 为对照，正值表示时序策略更快',16,G,0,'lm')
    rect(20,98,455,286,BG,10)
    label(248,129,'相同平均误差下的时间收益',18,NAVY,1)
    X=lambda v:205+24*v
    line([(X(0),169),(X(0),302)],G,1)
    for desc,v,y in [('片 0、1 晚启动',a['delayed_gain'],205),('起点误判率 75%',a['error75_gain'],267)]:
        col = TEAL if v>0 else O
        label(34,y,desc,15,NAVY,0,'lm')
        rect(min(X(0),X(v)),y-14,abs(X(v)-X(0)),28,col,1)
        label(max(X(0),X(v))+10,y,f'{v:+.2f}%',17,col,1,'lm')
    label(248,338,'晚启动用 14 次实测，起点误判由 32 次实测加权。',14,G)
    label(248,360,'两种情形均覆盖 8 种调度。',14,G)
    label(737,129,'轮转起点的误判率如何影响收益',18,NAVY,1)
    X=lambda q:554+388*q
    Y=lambda v:275-11.6*v
    for v in (-5,0,5,10):
        line([(X(0),Y(v)),(X(1),Y(v))],G if v==0 else LIGHT,1)
        label(X(0)-8,Y(v),f'{v}%',14,G,0,'rm')
    y0,y1=Y(a['matched_gain']),Y(gain(a['reference'],a['wrong_mean']))
    cross=(X(a['break_even']),Y(0))
    line([(X(0),y0),cross],TEAL,3)
    line([cross,(X(1),y1)],O,3)
    dot(*cross,5,NAVY)
    label(cross[0]+6,236,'临界点 60.97%',16,NAVY,1,'lm')
    line([cross,(cross[0],244)],NAVY,1)
    dot(X(.75),Y(a['error75_gain']),5,O)
    for q in (0,.25,.5,.75,1):
        label(X(q),368,f'{100*q:g}%',14,G)
    save('error')


def mechanism():
    start(362)
    label(25,31,'F0 调度下，C2 提前 203 周期收齐，整批提前 118 周期',23,NAVY,1,'lm')
    label(25,64,'Garnet 实测   /   线段覆盖从首个到最后一个 Flit 的接收时段，包含空闲周期',16,G,0,'lm')
    for xx,col,txt in [(192,O,'固定 2301'),(380,TEAL,'时序 1230'),(563,NAVY,'圆点为本地就绪时刻')]:
        if col==NAVY:
            dot(xx,97,4,NAVY)
        else:
            line([(xx-8,97),(xx+12,97)],col,5)
        label(xx+22,97,txt,16,col,1,'lm')
    X=lambda t:157+t*0.59
    for t in range(0,1201,200):
        line([(X(t),120),(X(t),306)],LIGHT,1)
        label(X(t),324,t,15,G)
    label(910,324,'周期',14,G)
    for r in csvread(AUDIT/'endpoints.csv'):
        if r['scenario']!='k8_F0' or r['placement'] not in ('2301','1230'):
            continue
        fixed=r['placement']=='2301'
        b=int(r['block'])
        y=134+46*b+(0 if fixed else 20)
        if fixed:
            label(81,y+10,'C'+str(b),18,NAVY,1)
        col=O if fixed else TEAL
        x=X(int(r['last']))
        line([(X(int(r['first'])),y),(x,y)],col,6)
        dot(X(int(r['local_ready'])),y,5,NAVY,WHITE)
        label(x+10,y,r['last'],15,col,1,'lm')
    save('mechanism')


if __name__=='__main__':
    assert read(AUDIT/'audit.json')['status']=='PASS'
    for f in (matrix,pairings,errors,mechanism):
        f()
