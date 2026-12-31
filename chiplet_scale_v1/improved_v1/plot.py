"""Render a loss-inclusive gain chart from the audited CSV only."""
import csv,io
from pathlib import Path
from PIL import Image,ImageDraw,ImageFont
from functools import lru_cache
HERE=Path(__file__).resolve().parent/'results_v1'
@lru_cache(None)
def font(size,bold=False):
    return ImageFont.truetype('/mnt/c/Windows/Fonts/msyh'+('bd' if bold else '')+'.ttc',size,index=0)
img=Image.new('RGB',(1680,960),'#fafbf9')
draw=ImageDraw.Draw(img)
navy='#18354b';green='#00776b';gray='#546e84';gold='#b04d2e';grid='#d5dfe2'
def label(x,y,v,size=23,color=navy,b=False,a='lm'):
    draw.text((x,y),str(v),font=font(size,b),fill=color,anchor=a)
label(72,72,'8 片与 16 片下，原时序策略和改进策略各能节省多少时间？',44,navy,True)
label(74,143,'相对总量策略的平均收齐时间缩短比例。向右表示更快，向左表示更慢。',26,gray)
for x,color,name in [(86,gray,'原时序放置'),(371,green,'改进策略')]:
    draw.rectangle([x,201,x+36,219],fill=color);label(x+53,209,name,24,color,True)
with (HERE/'summary.csv').open() as f:rows=list(csv.DictReader(f))
for panel,(section,title) in enumerate([('base','普通调度'),('jitter','就绪时间扰动')]):
    x0=62+panel*822
    label(x0+5,288,title,32,navy,True)
    def sx(v):return x0+442+v*36
    for k in (-6,-3,0,3,6):
        x=sx(k)
        draw.line([x,337,x,802],fill=navy if k==0 else grid,width=2)
        label(x,832,str(k)+'%',21,gray,a='mm')
    sample=[r for r in rows if r['group']==section]
    for i,r in enumerate(sample):
        y=389+118*i
        label(x0+5,y,r['n']+' 片 '+r['route'].upper()+(' *' if r['paired']=='6' else ''),21,navy,True)
        for idx,(k,col) in enumerate([('matched_pct',gray),('improved_pct',green)]):
            z=float(r[k]);x=sx(z);yc=y-20+40*idx
            draw.rectangle([min(sx(0),x),yc-12,max(sx(0),x),yc+12],fill=col)
            label(x+(-9 if z<0 else 9),yc,f'{z:+.2f}%',21,col,True,'rm' if z<0 else 'lm')
draw.line([70,875,1610,875],fill=grid,width=2)
label(74,914,'* 16 片 TABLE 扰动组有 2 个总量基线触发可能死锁告警，按 6 组完整配对计算。其余各行均为 8 组。',23,gray)
blob=io.BytesIO();img.save(blob,'PNG');p=HERE/'gain.png'
if p.exists():
    if p.read_bytes()!=blob.getvalue():raise FileExistsError(p)
else:
    with p.open('xb') as f:f.write(blob.getvalue())
