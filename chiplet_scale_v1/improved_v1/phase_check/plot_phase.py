"""Plot the fixed-cohort error sweep. Output is write-once."""
import csv,io
from PIL import Image,ImageDraw,ImageFont
from functools import lru_cache
from pathlib import Path
D=Path(__file__).resolve().parent/'analysis_v1'
def read(name):
    with (D/(name+'.csv')).open() as f:return list(csv.DictReader(f))
rows=read('sweep')
img=Image.new('RGB',(1650,923),'#fafbf9');draw=ImageDraw.Draw(img)
navy='#143249';teal='#007765';gray='#4b657a';rust='#b44625';grid='#cedce2'
@lru_cache(None)
def face(s,b):
    return ImageFont.truetype('/mnt/c/Windows/Fonts/msyh'+('bd' if b else '')+'.ttc',s)
def label(x,y,s,size=21,col=navy,b=False,anchor='lm'):
    draw.text((x,y),s,font=face(size,b),fill=col,anchor=anchor)
label(66,72,'准确预测起点，能为归约放置节省多少时间？',46,navy,True)
label(67,147,'纵轴为相对总量策略的收齐时间缩短比例。每种规模固定 7 个完整调度，误判时其余三个起点等概率。',25,gray)
for x,color,name in [(75,teal,'三次采样，多数通过才切换'),(490,rust,'七次采样，先比较未排空次数'),(985,gray,'随机猜起点对应 75% 误判率')]:
    if x!=985:draw.line((x,218,x+58,218),fill=color,width=6)
    else:
        for j in range(4):draw.line((x+j*16,218,x+8+j*16,218),fill=color,width=3)
    label(x+76,217,name,23,color,True)
for i,n in enumerate(('8','16')):
    x0=125+796*i
    fx=lambda q:x0+5.7*q
    fy=lambda v:693-v*55
    label(x0-28,305,n+' 片 TABLE',31,navy,True)
    for tick in range(7):
        draw.line((fx(0),fy(tick),fx(100),fy(tick)),fill=gray if tick==0 else grid,width=2)
        label(x0-15,fy(tick),str(tick)+'%',19,gray,False,'rm')
    for tick in (0,25,50,75,100):
        label(fx(tick),725,str(tick)+'%',20,gray,tick==75,'mm')
    for y in range(fy(6),fy(0),15):
        draw.line((fx(75),y,fx(75),y+7),fill=gray,width=2)
    for policy,color in [('prior',teal),('improved',rust)]:
        r=[a for a in rows if a['n']==n and a['policy']==policy]
        points=[(fx(int(a['error_pct'])),fy(float(a['common_gain_pct']))) for a in r]
        draw.line(points,fill=color,width=5)
        for j in (0,75,100):
            x,y=points[j]
            draw.ellipse([x-6,y-6,x+6,y+6],fill=color)
            if j==75:continue
            if i==0:y+=-23 if color==rust else 24
            if i==1:y+=-23 if (color==rust)==(j==100) else 24
            label(x+4 if j==0 else x+12,y,format(float(r[j]['common_gain_pct']),'.2f')+'%',20,color,True)
    label(fx(50),774,'起点误判率',22,navy,True,'mm')
draw.line((67,825,1583,825),fill=grid,width=2)
label(67,870,'两项未排空的仿真均涉及 F1，图中不含该调度。全部 8 个调度的完成率另列于报告。',22,gray)
buf=io.BytesIO();img.save(buf,format='PNG')
p=D/'phase_gain.png'
if not p.exists():
    with p.open('xb') as f:f.write(buf.getvalue())
elif p.read_bytes()!=buf.getvalue():raise FileExistsError(p)
