"""Typeset the course report from timing_report.md, retaining named sources per page."""
from pathlib import Path
from xml.sax.saxutils import escape
import re
from PIL import Image
from reportlab.pdfgen.canvas import Canvas
from reportlab.lib.pagesizes import A4
from reportlab.lib.colors import HexColor
from reportlab.lib.styles import ParagraphStyle
from reportlab.platypus import Paragraph
from reportlab.pdfbase import pdfmetrics as fm
from reportlab.pdfbase.ttfonts import TTFont
from pacing_figures import FONTS

base=Path(__file__).resolve().parent
out=base/'output/pdf/splitk_timing_report.pdf'
out.parent.mkdir(exist_ok=True,parents=True)
for name,path in zip(('Ya','YaB'),FONTS):
    fm.registerFont(TTFont(name,path,subfontIndex=0))
fm.registerFontFamily('Ya',normal='Ya',bold='YaB',italic='Ya',boldItalic='YaB')
src=(base/'timing_report.md').read_text(encoding='utf-8')
links=re.findall(r'\]\(([^)]+)\)',src)
assert all((base/path).is_file() for path in links)
W,H=A4
L=39
R=W-L
BW=R-L
ink='#102F42'
slate='#243F50'
sub='#476579'
teal='#067666'
line='#CBDDE1'
pages=[
('# Split-K','研究概览','timing_gem5_v2/audit_final/audit.json   ·   timing_gem5_v2/masks.json'),
('## 1　','接收端诊断','extension_v1/endpoints.csv   ·   extension_v1/paired_contrast.csv   ·   extension_v1/scale/measured.csv'),
('### 1.4','早期对照','timing_v2/p2_gem5_times.csv   ·   timing_v2/p2_gem5_links.csv'),
('## 2　','负载与网络','generate.py   ·   timing_policy.py   ·   timing_gem5_v2/runs/k8_F0/1230/scenario.json'),
('## 3　','选择方法','timing_policy.py   ·   timing_gem5_v2/audit46/endpoints.csv'),
('### 为什么在','模型探索','timing_v2/summary.csv   ·   timing_v2/model_grid.csv   ·   timing_v2/extra_grid.csv'),
('## 4　','仿真核验','timing_gem5_v2/masks.csv   ·   timing_fixed_v2/rank_measurements.csv   ·   audit_final.py'),
('### 4.2','等量对照','timing_gem5_v2/audit46/pairings.csv   ·   timing_gem5_v2/balanced_links.csv'),
('### 4.3','固定放置排名','timing_fixed_v2/rank_bounds.csv   ·   timing_gem5_v2/audit_final/bounds_by_order.csv'),
('## 5　','启动延迟','timing_gem5_v2/audit_final/delay_pairs.csv   ·   timing_gem5_v2/audit_final/delay_summary.csv'),
('### 5.2','误差推算','timing_gem5_v2/audit46/rotation.csv   ·   timing_gem5_v2/audit46/last_release.csv'),
('## 6　','结论与边界','timing_order_v2/measurements.csv   ·   timing_order_v2/optima.csv'),
('### 6.3','复现命令','real_workload/timing_report.md 中的相对链接指向各图、数据表和脚本。')]
idx=[next(m.start() for m in re.finditer('^'+re.escape(x[0]),src,re.M)) for x in pages]+[len(src)]
assert idx==sorted(idx)
pdf=Canvas(str(out),pagesize=A4,pageCompression=1)
pdf.setAuthor('现代 SoC 芯片架构设计 · 课程项目')
pdf.setTitle(src.splitlines()[0][2:])
pdf.setSubject('Split-K 归约放置与部分和就绪时间的 Garnet 实验')

def text(x,top,s,fs,col=ink,bold=False,where='left'):
    face='YaB' if bold else 'Ya'
    pdf.setFillColor(HexColor(col))
    pdf.setFont(face,fs)
    size=fm.stringWidth(s,face,fs)
    xx={'left':x,'right':x-size,'center':x-size/2}[where]
    if xx<L-0.5 or xx+size>R+0.5:
        raise ValueError((s,xx,xx+size))
    pdf.drawString(xx,H-top,s)


def box(x,y,w,h,col):
    pdf.setFillColor(HexColor(col))
    pdf.rect(x,H-y-h,w,h,stroke=0,fill=1)


def markup(s):
    s=escape(s)
    s=re.sub(r'\[([^\]]+)\]\([^)]+\)',r'<font color="#146181">\1</font>',s)
    s=re.sub(r'\*\*(.+?)\*\*',r'<b><font color="#0A544F">\1</font></b>',s)
    for a,b in zip('₁₂₃','123'):
        s=s.replace(a,f'<sub>{b}</sub>')
    return re.sub(r'_(plan|j|\(j,c\))',r'<sub>\1</sub>',s) if 'Σ' in s or 'p_j' in s or 'R_plan' in s else s


def body(s,top,fs,leading,draw,indent=0,col=slate):
    sty=ParagraphStyle('body',fontName='Ya',fontSize=fs,leading=leading,
                       textColor=HexColor(col),wordWrap='CJK',splitLongWords=0)
    p=Paragraph(markup(s),sty)
    _,height=p.wrap(BW-2*indent,2000)
    if draw:
        p.drawOn(pdf,L+indent,H-top-height)
    return top+height


def table(block,y,scale,draw):
    rows=[[t.strip() for t in r.strip('|').split('|')] for i,r in enumerate(block.splitlines()) if i!=1]
    n=len(rows[0])
    assert all(len(row)==n for row in rows)
    def fmt(t,i):
        return t.replace('**',''),i==0 or '**' in t
    def width(t,i,fs):
        s,b=fmt(t,i)
        return fm.stringWidth(s,'YaB' if b else 'Ya',fs)
    fs=min(10.2,10.15*scale)
    while True:
        colw=[max(width(row[j],i,fs) for i,row in enumerate(rows))+11 for j in range(n)]
        if sum(colw)<=BW:break
        fs-=.1
    assert fs>=8.0,rows[0]
    w=[v+(BW-sum(colw))/n for v in colw]
    h=22.5*scale
    for i,row in enumerate(rows):
        if draw:
            box(L,y,BW,h,ink if not i else '#EBF3F5' if i%2 else '#F8FBFC')
            x=L
            for t,v in zip(row,w):
                s,b=fmt(t,i)
                col='#FFFFFF' if not i else '#AF4616' if s.startswith('−') else teal if b else ink
                if ' / ' in t and '**' in t:
                    parts = re.split(r'(\*\*.*?\*\*)',t)
                    xx=x+(v-sum(width(part,i,fs) for part in parts))/2
                    for part in parts:
                        if not part: continue
                        part_text, strong = fmt(part,i)
                        text(xx,y+h*.5+fs*.35,part_text,fs,teal if strong else ink,strong)
                        xx+=width(part,i,fs)
                else:
                    text(x+v/2,y+h*.5+fs*.35,s,fs,col,b,'center')
                x+=v
        y+=h
    if draw:box(L,y,BW,.6,line)
    return y


def layout(k,scale,draw=False):
    _,category,source=pages[k]
    blocks=src[idx[k]:idx[k+1]].strip().split('\n\n')
    title=re.sub(r'^#+ ','',blocks.pop(0))
    if k==0:
        blocks.pop(0)
    if draw:
        pdf.bookmarkPage(f'p{k}')
        pdf.addOutlineEntry(title,f'p{k}')
        box(L,23,18,3,teal)
        text(L+25,28,'现代 SoC 芯片架构设计     /     课程项目实验报告',9.1,sub,True)
        text(R,28,'SPLIT-K     /     '+category,9,teal,True,'right')
        box(L,39,BW,.7,line)
        text(L,70,title,min(20.5,(BW-3)/fm.stringWidth(title,'YaB',1)),ink,True)
        box(L,786,BW,.65,line)
        text(L,800,'资料    '+source,8.1,sub)
        text(L,820,'gem5 25.1.0.1     /     Garnet 3.0     /     2026.12.21',8.5,sub)
        text(R,820,f'{k+1:02d}   /   {len(pages):02d}',9.2,ink,True,'right')
    y=88
    fs=10.65*scale
    lh=17.9*scale
    for block in blocks:
        block=block.strip()
        if not block: continue
        if block.startswith('### '):
            if draw:
                box(L,y+2,3,13*scale,teal)
                text(L+10,y+13*scale,block[4:],13.3*scale,ink,True)
            y+=23.5*scale
            continue
        if block.startswith('!['):
            path=base/re.search(r'\(([^)]+)\)',block)[1]
            with Image.open(path) as image:
                w=BW*min(1,scale)
                h=w*image.height/image.width
            if draw:pdf.drawImage(str(path),(W-w)/2,H-y-h,w,h)
            y+=h
        elif block.startswith('|'):
            y=table(block,y,scale,draw)
        elif block.startswith('~~~'):
            code=block.splitlines()[1:-1]
            h=(12+len(code)*14.3)*scale
            if draw:
                box(L,y,BW,h,'#F0F5F8')
                for i,s in enumerate(code):
                    pdf.setFont('Courier',9.3*scale)
                    pdf.setFillColor(HexColor(ink))
                    pdf.drawString(L+10,H-y-(15.9+i*14.3)*scale,s)
            y+=h
        elif block.startswith('> '):
            parts=[a[2:].strip() for a in block.splitlines()]
            h=(14+len(parts)*20)*scale
            if draw:
                box(L,y,BW,h,'#E9F5F2')
                box(L,y,3,h,teal)
                for i,part in enumerate(parts):
                    end=body(part,y+(6+i*20)*scale,10.8*scale,20*scale,True,12,ink)
                    assert end<=y+h+1,part
            y+=h
        else:
            for i,s in enumerate(block.splitlines()):
                y+=4*scale if i else 0
                bullet=s.startswith('- ')
                if draw and bullet:box(L+1,y+7*scale,3.5,3.5,teal)
                y=body(s[2:] if bullet else s,y,fs,lh,draw,10 if bullet else 0)
        y+=9.8*scale
    return y-9.8*scale


for k in range(len(pages)):
    for step in range(108,78,-1):
        scale=step/100
        if layout(k,scale)<775:break
    else:raise ValueError(f'Page overflow {k+1}')
    end=layout(k,scale,True)
    print(k+1,pages[k][1],'font',round(10.65*scale,1),'bottom',round(end))
    pdf.showPage()
pdf.save()
print(out)
