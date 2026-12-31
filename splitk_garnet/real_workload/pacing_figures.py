"""Static scientific plots for pacing_report.md. Needs Pillow and a Chinese TrueType font."""
from collections import Counter,defaultdict
from pathlib import Path
from functools import lru_cache
from math import hypot
import sys, csv, json, os
from PIL import Image, ImageFont, ImageDraw

BASE=Path(__file__).resolve().parent
sys.path.insert(0,str(BASE.parent))
from strategy import volume_score
from traffic import route, scheduled_flows
from screen_pacing import input_case
OUT=BASE/'figures'
OUT.mkdir(exist_ok=True)
NAVY='#102F42'
G='#506979'
TEAL='#087968'
B='#115F9B'
O='#B44C15'
V='#763CA2'
LIGHT='#D4E1E6'
BG='#F4F8FA'
WHITE='#FFFFFF'
FONTS=(os.getenv('CJK_REGULAR','C:/Windows/Fonts/msyh.ttc'),os.getenv('CJK_BOLD','C:/Windows/Fonts/msyhbd.ttc'))
S=2
@lru_cache(None)
def font(size,bold):
    return ImageFont.truetype(FONTS[bold],int(size*S))
def table(file):
    with (BASE/file).open(encoding='utf-8',newline='') as f:
        return list(csv.DictReader(f))
def start(h):
    global im,g
    im=Image.new('RGB',(1000*S,h*S),WHITE)
    g=ImageDraw.Draw(im)
def label(x,y,s,sz=19,color=NAVY,bold=0,a='mm'):
    g.text((x*S,y*S),str(s),font=font(sz,bold),anchor=a,fill=color)
def rect(x,y,w,h,c=BG,r=0,b=None):
    g.rounded_rectangle((x*S,y*S,(x+w)*S,(y+h)*S),r*S,fill=c,outline=b,width=S)
def line(pts,c=G,w=2):
    g.line([(x*S,y*S) for x,y in pts],fill=c,width=int(w*S),joint='curve')
def dot(x,y,r,c=TEAL,b=None):
    g.ellipse(((x-r)*S,(y-r)*S,(x+r)*S,(y+r)*S),fill=c,outline=b,width=2*S)
def arrow(x,y,z,u,c,w=3):
    dx,dy=z-x,u-y
    mag=hypot(dx,dy)
    dx,dy=dx/mag,dy/mag
    line([(x,y),(z-5*dx,u-5*dy)],c,w)
    g.polygon([(S*a,S*b) for a,b in [(z,u),(z-12*dx+6*dy,u-12*dy-6*dx),(z-12*dx-6*dy,u-12*dy+6*dx)]],fill=c)
def save(name):
    im.save(OUT/(name+'.png'),optimize=True)


def reversal():
    start(355)
    data={(r['phase'],r['placement'],int(r['period'])):int(r['gem5_cycles']) for r in table('pacing_v1/comparison.csv')}
    for r in table('pacing_v1/comparison.csv'):
        data[r['phase'],r['placement'],1]=int(r['measured_p1'])
    for k,(title,x1,x2,ps) in enumerate([
        ('正向调度  /  改变发包间隔','P = 1','P = 5',('0132','1302')),
        ('P = 2  /  改变就绪顺序','正向','反向',('0132','0123'))]):
        left=8+500*k
        rect(left,4,484,344,BG,10)
        label(left+242,34,title,23,NAVY,1)
        xa,xb=left+144,left+340
        y=lambda val:275-(val-860)*1.85
        for q in [880,920,960]:
            line([(xa,y(q)),(xb,y(q))],LIGHT,1)
        for p,c in zip(ps,[B,O]):
            v1=data['cyclic',p,2 if k else 1]
            v2=data['cyclic_reverse' if k else 'cyclic',p,2 if k else 5]
            line([(xa,y(v1)),(xb,y(v2))],c,4)
            for x,v,sgn in [(xa,v1,-1),(xb,v2,1)]:
                dot(x,y(v),7,c)
                label(x+sgn*14,y(v),f'{p}   {v}' if sgn==-1 else f'{v}   {p}',20,c,1,'rm' if sgn==-1 else 'lm')
        for x,t in [(xa,x1),(xb,x2)]:
            label(x,306,t,21,G,1)
        label(left+242,330,'整批收齐时间（周期）',16,G)
    save('01_reversal')


def split():
    start(250)
    label(135,21,'14 × 14 个输出位置',20,NAVY,1)
    pos=44
    for i,h in enumerate((3,3,4,4)):
        rect(26,pos,217,13*h-2,('#DBE9F4','#CAE1F4','#FFE3CC','#C8EAE5')[i],4)
        label(134,pos+6.5*h-1,f'C{i}     {h} 行 × 14 列',18,NAVY,1)
        pos+=13*h
    arrow(251,198,328,198,TEAL,3)
    label(445,21,'每片计算 C3 的一份部分和',20,NAVY,1)
    for c in range(4):
        y=62+c*49
        col=TEAL if c==2 else B
        rect(333,y-19,236,38,'#E3F3F0' if c==2 else '#E9F1F9',5)
        label(451,y,f'片 {c}    K = 576',19,col,1)
        arrow(575,y,754,144,col,3)
    rect(758,81,220,123,'#E5F4F1',9)
    label(868,109,'片 2 · 节点 13',21,TEAL,1)
    label(868,144,'3 份远端 + 1 份本地',18,NAVY,1)
    label(868,179,'C3 收齐',20,TEAL,1)
    label(659,210,'绿色为本地',16,TEAL)
    save('02_split')


def mesh():
    start(379)
    for off,p in [(0,'0132'),(500,'1302')]:
        groups=defaultdict(set)
        finals={}
        for f in scheduled_flows(p,input_case('cyclic',1)):
            i=f['block']
            if i not in (2,3):
                continue
            path=route(f['src'],f['dst'])
            finals[i]=path[-1]
            for edge in zip(path,path[1:]):
                groups[edge].add(i)
        shared={e for e,k in groups.items() if len(k)==2}
        assert shared==(set() if off==0 else {(6,5),(14,13)})
        label(off+250,19,f'放置 {p}     C2 → {finals[2]}    C3 → {finals[3]}',21,NAVY,1)
        def point(n):
            return off+83+111*(n%4),73+72*(n//4)
        for i in range(4):
            x=off+34+i%2*222
            y=41+i//2*144
            rect(x,y,208,133,('#EEF5F7','#E6EFF3','#E6EFF3','#EEF5F7')[i],9)
            label(x+5,y+14,'片'+str(i),15,G,0,'lm')
        for i in range(16):
            for n in [i+1,i+4]:
                if n<16 and (i//4==n//4 or n-i==4):
                    line([point(i),point(n)],'#B9D0DB',2)
        for (s,d),k in groups.items():
            x,y=point(s)
            a,b=point(d)
            dx,dy=(a-x)/hypot(a-x,b-y),(b-y)/hypot(a-x,b-y)
            shift=6 if (d,s) in groups else 0
            c=V if len(k)==2 else O if 2 in k else B
            arrow(x+20*dx-dy*shift,y+20*dy+dx*shift,a-21*dx-dy*shift,b-21*dy+dx*shift,c,6 if len(k)>1 else 4)
        for i in range(16):
            x,y=point(i)
            c=O if i==finals[2] else B if i==finals[3] else WHITE
            dot(x,y,19,c,None if c!=WHITE else '#B6CDD7')
            label(x,y-1,i,18,WHITE if c!=WHITE else NAVY,1)
    for i,(txt,c) in enumerate([('C2 路径',O),('C3 路径',B),('两块共享的有向边',V)]):
        x=168+232*i
        arrow(x,356,x+43,356,c,4)
        label(x+55,356,txt,18,c,1,'lm')
    save('03_mesh')


def ties():
    start(235)
    rows=table('results_s16_v1/results.csv')
    x=lambda v:118+(v-880)*8.0
    for v in range(880,981,10):
        line([(x(v),48),(x(v),189)],LIGHT,1)
        label(x(v),211,v,17,G)
    for x0,col,s in [(268,B,'总量评分并列最优'),(565,O,'其余候选')]:
        dot(x0,20,7,col)
        label(x0+18,20,s,18,col,1,'lm')
    for ph,baseline,txt in [('cyclic',106,'正向'),('cyclic_reverse',185,'反向')]:
        spec=input_case(ph,1)
        group=[r for r in rows if r['role']=='oracle' and r['scenario']==spec['name']]
        best=min(volume_score(r['placement'],spec) for r in group)
        label(57,baseline-11,txt,20,NAVY,1)
        counts=Counter()
        for r in sorted(group,key=lambda r:volume_score(r['placement'],spec)):
            v=int(r['batch_cycles'])
            c=B if volume_score(r['placement'],spec)==best else O
            dot(x(v),baseline-counts[v]*16,4.0,c)
            counts[v]+=1
        assert sum(counts.values())==24
    label(986,211,'周期',15,G,0,'rm')
    save('05_ties')


def gaps():
    start(246)
    data=table('calibration_v1/receive_cycles.csv')
    x=lambda t:77+(t-14)*0.845
    y=lambda v:200-v*2.25
    for val in [0,20,40,60,80]:
        line([(x(14),y(val)),(x(925),y(val))],LIGHT,1)
        label(x(14)-14,y(val),val,16,G,0,'rm')
    for t in [14,200,400,600,800,925]:
        label(x(t),223,t,17,G)
    for t,c in [(1,B),(16,O)]:
        points=[]
        idle=0
        for r in data:
            if r['scenario']!='cal_three_sources_p'+str(t) or int(r['cycle'])<14:continue
            idle+=1-int(r['received_flits'])
            points.append((x(int(r['cycle'])),y(idle)))
        line(points,c,3.5)
        label(858,y(idle),f'P={t}   {idle}',19,c,1,'lm')
    label(115,46,'累计空闲周期',19,NAVY,1,'lm')
    label(884,223,'仿真周期',17,G,0,'lm')
    label(540,166,'第 614 周期',17,B,1)
    arrow(555,177,x(614),y(1),B,2)
    save('06_gaps')


def vc():
    start(158)
    markers=json.loads((BASE/'calibration_v1/audit.json').read_text())['horizontal_vc8_example']
    rect(0,3,1000,152,BG,10)
    line([(80,80),(923,80)],'#A9BFCA',3)
    series=[('previous_tail_grant','上一包尾获授权',B),('next_source_head','新包头进源路由器',O),
            ('free_credit_transmission','释放信用开始返回',TEAL),('next_head_grant','释放信用到达，包头获授权',B)]
    for i,(key,desc,c) in enumerate(series):
        k=markers[key]
        u=118+(k-21)*73
        dot(u,80,7,c)
        label(u,51 if i!=2 else 109,f'周期 {k}',18,c,1)
        label(u,23 if i!=2 else 136,desc,18,c,1)
    save('07_vc')


def idle():
    start(280)
    results=table('pacing_v1/paired_endpoints.csv')
    for x,s in [(13,'放置'),(120,'间隔'),(217,'两块接收区间内的空闲周期'),(840,'整批周期')]:
        label(x,22,s,18,G,1,'lm')
    for i,(p,t) in enumerate([('0132',1),('0132',5),('1302',1),('1302',5)]):
        y=66+58*i
        if i%2==0: rect(4,y-26,985,53,BG,5)
        group={int(r['block']):r for r in results if r['phase']=='cyclic' and r['placement']==p and int(r['period'])==t}
        label(14,y,p,21,NAVY,1,'lm')
        label(122,y,f'P={t}',19,NAVY,0,'lm')
        for j,c in [(2,O),(3,B)]:
            row=group[j]
            v=int(row['idle'])
            pos=y-12 if j==2 else y+12
            label(222,pos,'C'+str(j),17,c,1,'lm')
            rect(263,pos-7,5.15*v,14,c,2)
            label(273+5.15*v,pos,v,17,c,1,'lm')
            assert int(row['last'])==862+v
        last=max(int(a['last']) for a in group.values())
        label(888,y,last,23,NAVY,1)
    save('09_idle')


if __name__=='__main__':
    for f in [reversal,split,mesh,ties,gaps,vc,idle]:
        f()
