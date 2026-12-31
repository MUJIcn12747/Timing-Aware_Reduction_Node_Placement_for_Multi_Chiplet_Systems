"""Render the stage report. Use the supplied Markdown as the single text source."""
from pathlib import Path
from xml.sax.saxutils import escape
import re
from PIL import Image
from reportlab.pdfgen import canvas
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.lib.pagesizes import A4
from reportlab.lib.colors import HexColor
from reportlab.lib.styles import ParagraphStyle
from reportlab.platypus import Paragraph
import pacing_figures as fig

BASE=Path(__file__).resolve().parent
DEST=BASE/'output/pdf/splitk_pacing_report.pdf'
DEST.parent.mkdir(exist_ok=True,parents=True)
for name,path in zip(('CJK','CJKB'),fig.FONTS):
    pdfmetrics.registerFont(TTFont(name,path,subfontIndex=0))
pdfmetrics.registerFontFamily('CJK',normal='CJK',bold='CJKB',italic='CJK',boldItalic='CJKB')
W,H=A4
L=42
R=W-L
BW=R-L
ink='#102E43'
teal='#087568'
muted='#4C6574'
slate='#224153'
thin='#D6E3E8'
faint='#F0F6F7'
titles=['研究问题','负载建模','片上互联','实验口径','基准枚举','通信诊断','预测模型','新增实测','机制分析','后续实验','数据来源']
file=(BASE/'pacing_report.md').read_text(encoding='utf-8')
title=file.splitlines()[0][2:]
pages=re.split(r'\n## \d+  ',file)[1:]
assert len(pages)==11


def text(x,y,t,size=10,color=ink,bold=False,align='l'):
    c.setFillColor(HexColor(color))
    c.setFont('CJKB' if bold else 'CJK',size)
    {'l':c.drawString,'r':c.drawRightString,'c':c.drawCentredString}[align](x,H-y,t)


def box(x,y,w,h,col):
    c.setFillColor(HexColor(col))
    c.rect(x,H-y-h,w,h,fill=1,stroke=0)


def markup(s):
    s=escape(s)
    s=re.sub(r'\*\*(.+?)\*\*',r'<font color="#123B51"><b>\1</b></font>',s)
    return re.sub(r'\[([^\[\]]+)\]\((https?://[^)]+)\)',r'<a href="\2" color="#066A8D"><u>\1</u></a>',s)


def para(s,y,f,leading,color=slate,draw=False):
    style=ParagraphStyle('body',fontName='CJK',fontSize=f,leading=leading,
                         textColor=HexColor(color),wordWrap='CJK',splitLongWords=0)
    p=Paragraph(markup(s),style)
    _,hh=p.wrap(BW,2000)
    if draw:
        p.drawOn(c,L,H-y-hh)
    return y+hh


def table(lines,y,scale,draw):
    cells=[[s.strip() for s in t.strip('|').split('|')] for i,t in enumerate(lines) if i!=1]
    n=len(cells[0])
    assert all(len(r)==n for r in cells)
    fs=min(10.2,10.1*scale)
    def widths():
        return [max(pdfmetrics.stringWidth(r[j],'CJKB' if i==0 else 'CJK',fs) for i,r in enumerate(cells))+12 for j in range(n)]
    w=widths()
    while sum(w)>BW:
        fs-=.15
        w=widths()
    assert fs>=8.1,fs
    w=[v+(BW-sum(w))/n for v in w]
    h=23.2*scale
    for i,r in enumerate(cells):
        if draw:
            box(L,y,BW,h,ink if not i else faint if i%2 else '#FAFCFC')
            x=L
            for j,(v,width) in enumerate(zip(r,w)):
                col='#FFFFFF' if not i else ink
                if v.startswith('−'):col=teal
                if v.startswith('+'):col='#A13B19'
                text(x+width/2,y+h*.5+fs*.35,v,fs,col,i==0,'c')
                x+=width
        y+=h
    if draw:box(L,y,BW,.7,thin)
    return y


def layout(page,scale,draw=False):
    chunk=pages[page-1].strip()
    heading,body=chunk.split('\n',1)
    y=54
    if draw:
        box(L,25,19,3,teal)
        text(L+27,30,'现代 SoC 芯片架构设计     /     课程项目研究报告',9.1,muted,True)
        text(R,30,'SPLIT-K     /     '+titles[page-1],9.3,teal,True,'r')
        box(L,40,BW,.6,thin)
        c.bookmarkPage('sec'+str(page))
        c.addOutlineEntry(heading,'sec'+str(page))
        if page==1:
            text(L,73,title,22,ink,True)
            text(L,101,heading,15,teal,True)
        else:
            text(L,74,heading,20,ink,True)
        box(L,H-41,BW,.6,thin)
        text(L,H-23,'gem5 25.1.0.1     /     Garnet     /     2026.12.17',8.6,muted)
        text(R,H-23,f'{page:02d}   /   {len(pages):02d}',9.3,ink,True,'r')
    y=114 if page==1 else 91
    for b in body.strip().split('\n\n'):
        b=b.strip()
        if not b:continue
        if b.startswith('### '):
            y+=3*scale
            if draw:
                box(L,y+1,3.2,13.7*scale,teal)
                text(L+10,y+12*scale,b[4:],13.5*scale,ink,True)
            y+=22*scale
        elif b.startswith('|'):
            y=table(b.splitlines(),y+1,scale,draw)+8*scale
        elif b.startswith('!['):
            file=BASE/re.search(r'\(([^)]+)\)',b)[1]
            with Image.open(file) as im:
                w=BW*min(1.0,scale)
                h=w*im.height/im.width
            if draw:c.drawImage(str(file),(W-w)/2,H-y-h,w,h)
            y+=h+6*scale
        elif b.startswith('> '):
            parts=[s[2:] for s in b.splitlines()]
            h=12*scale+len(parts)*18.5*scale
            if draw:
                box(L,y,BW,h,'#E9F5F2')
                box(L,y,2.5,h,teal)
                for i,t in enumerate(parts):
                    mono=t.startswith(('bash ','cd '))
                    fs=10.0*scale if mono else 10.8*scale
                    assert pdfmetrics.stringWidth(t,'CJK' if mono else 'CJKB',fs)<BW-23
                    text(L+12,y+scale*(18.7+i*18.5),t,fs,'#055D56',not mono)
            y+=h+8*scale
        elif b.startswith('*') and not b.startswith('**'):
            y=para(b.strip('*'),y,9.2*scale,14.2*scale,muted,draw)+8*scale
        else:
            y=para(b,y,10.95*scale,17.55*scale,slate,draw)+8.5*scale
    return y


def build():
    global c
    c=canvas.Canvas(str(DEST),pagesize=A4,pageCompression=1)
    c.setTitle(title)
    c.setAuthor('现代 SoC 芯片架构设计课程项目')
    for page in range(1,12):
        for factor in range(109,78,-1):
            if layout(page,factor/100)<=H-48:
                break
        end=layout(page,factor/100,True)
        print(f'Page {page} scale {factor}% end {end:.1f}')
        assert end<=H-44 and factor>=82
        c.showPage()
    c.save()
    print(DEST)


if __name__=='__main__':
    build()
