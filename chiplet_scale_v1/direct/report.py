"""Build the direct extension report from the distributed result tables."""
from pathlib import Path
import csv
import os
import sys
from statistics import mean
from reportlab.pdfgen.canvas import Canvas
from reportlab.lib.colors import HexColor
from reportlab.lib.pagesizes import A4
from reportlab.pdfbase import pdfmetrics as fm
from reportlab.pdfbase.ttfonts import TTFont

ROOT = Path(__file__).resolve().parents[2]
FONTS = Path(os.getenv('FONT_DIR', 'C:/Windows/Fonts'))
for name, file in [('MS','msyh.ttc'),('MB','msyhbd.ttc')]:
    fm.registerFont(TTFont(name,str(FONTS/file), subfontIndex=0))

def read(name):
    with (ROOT/'reference/direct'/name).open(encoding='utf8') as f:
        return list(csv.DictReader(f))

records,summary,drain = map(read,['measurements.csv','summary.csv','drain.csv'])
assert len(records)==384 and len(drain)==4
complete = sum(x['status']=='ok' for x in records)
def row(n,r,p):
    return next(x for x in summary if x['seed']=='all' and int(x['n'])==n
                and x['route']==r and x['policy']==p)

out = Path(sys.argv[1]) if len(sys.argv)>1 else ROOT/'outputs'/'scale-validation.pdf'
out.parent.mkdir(parents=True,exist_ok=True)
if out.exists():
    raise FileExistsError(out)
W,H=A4
c=Canvas(str(out),pagesize=A4,invariant=1)
c.setTitle('8片与16片的时序放置实测')
c.setAuthor('PKUSoc2026 Final Project')
ink='#19334B'
red='#982933'
muted='#496478'
green='#137366'
L=43
width=W-2*L
def txt(x,y,s,size=11,font='MS',color=ink,align='left'):
    c.setFont(font,size)
    c.setFillColor(HexColor(color))
    {'left':c.drawString,'right':c.drawRightString,'center':c.drawCentredString}[align](x,H-y,str(s))

def section(y,s):
    txt(L,y,s,14,'MB',red)

def para(y,s,size=11,lead=19):
    line=''
    for ch in s:
        if fm.stringWidth(line+ch,'MS',size)>width and ch not in '，。；、）':
            txt(L,y,line,size)
            line=''
            y+=lead
        line+=ch
    txt(L,y,line,size)
    return y

def page(k,title,desc):
    txt(L,40,'PKU  /  现代 SoC 芯片架构设计',10,'MB',red)
    txt(W-L,40,'gem5 25.1.0.1    /    Garnet 3.0',9,'MS',muted,'right')
    c.setStrokeColor(HexColor('#D5DFE6'))
    c.line(L,H-52,W-L,H-52)
    txt(L,89,title,22,'MB')
    txt(L,114,desc,11,'MS',muted)
    c.line(L,50,W-L,50)
    txt(L,H-32,'多芯粒系统中基于计算时序预测的部分和归约节点放置研究',9,'MS',muted)
    txt(W-L,H-32,f'{k} / 2',9,'MB',red,'right')

def grid(y,headers,rows,widths,h=27):
    assert sum(widths)==100
    for i,vals in enumerate([headers]+rows):
        c.setFillColor(HexColor('#254C6B' if i==0 else '#EDF3F6' if i%2 else '#F7F9FB'))
        c.rect(L,H-y-h,width,h,stroke=0,fill=1)
        x=L
        for j,(v,pct) in enumerate(zip(vals,widths)):
            w=width*pct/100
            x+=w
            color='#FFFFFF' if i==0 else green if v.startswith('+') else red if v.startswith('-') else ink
            font='MB' if not i or v.endswith('%') else 'MS'
            assert fm.stringWidth(v,font,10)<w-8,(v,w)
            txt(x-7,y+h/2+3.5,v,10,font,color,'right')
        y+=h

page(1,'每片汇总一个输出块，时序放置还有收益吗？','保持四片算法的就绪时间评分，比较 8 片和 16 片的整批收齐时间')
section(153,'01   负载如何扩展')
para(179,'从 ResNet-50 的一层卷积构造部分和通信。将 K = 2,304 均分给 N 片，原有的四个输出块各拆成 N/4 块。每片计算全部 N 块的局部结果，并负责汇总其中一块。每块从其余 N−1 片接收数据。')
grid(241,['规模','路由器网格','每片 K 长度','远端流数','每批包数','每批 flit'],
     [['4 片','4 × 4','576','12','588','2,940'],['8 片','4 × 8','288','56','1,372','6,860'],
      ['16 片','8 × 8','144','240','2,940','14,700']],[12,20,19,16,16,17])
para(377,'单片的原始四块各产生 42、42、56、56 包，拆分后仍共 196 包。每包占 5 个 flit。各片有 4 个网络端口，子块复用原块的端口。片内链路延迟 1 周期，跨片 4 周期。',10.5,18)
section(442,'02   如何选择汇总片')
para(469,'每片按不同起点循环计算。根据计划得到各块在各片上的预计就绪时刻 R。匈牙利算法为每块分配不同的汇总片，使留在本地的部分和就绪时刻之和最大。这组调度中，各块最晚完成的芯粒都不同，所以每块的最晚结果都可以留在本地。')
para(541,'设大块在各片间的最大就绪跨度为 D，每个来源发 Q 包。若 D 超过 (N−2) × Q × 5 周期，就采用时序匹配。否则回退到总量策略。总量策略通过交换汇总片，优先减小最繁忙链路的预计累计包数。')
grid(605,['规模','Q（包）','D（周期）','门槛（周期）','算法选择'],
     [['8 片','28','892','840','时序匹配'],['16 片','14','966','980','总量放置']],[14,18,21,24,23])
para(720,'实验将单片的总计算时长固定为 1,040 周期，子块均分原块的计算时长。收齐周期从首份部分和就绪算起，取最晚本地就绪和最后一个远端尾 flit 到达的较晚时刻。结果限于通信阶段，不含归约加法、决策或后续分发开销。',10.5,18)
c.showPage()

page(2,'8 片的收益随路由改变，16 片回退到总量放置','每次比较使用相同的芯粒数、路由、计算顺序和随机种子')
section(151,'03   保留门槛的主实验')
vals=[]
for n in [8,16]:
    for r in ['xy','table']:
        x=row(n,r,'gated')
        pct=float(x['gain_pct'])
        vals.append([str(n)+' 片',r.upper(),x['paired']+'/'+x['planned'],
                     "%.2f"%float(x['volume_mean']),"%.2f"%float(x['policy_mean']),
                     f'{pct:+.2f}%' if pct else '0.00%'])
grid(168,['规模','路由','配对组数','总量周期','时序周期','缩短比例'],vals,[11,15,17,19,19,19])
para(329,'8 片在 XY 下平均节省 89.38 周期。在等权随机最短路径路由（TABLE）下，总量放置完成全部 48 组，时序放置完成 46 组，配对平均耗时增加 13.68%。16 片时，两种策略选出相同的放置，因此已收齐样本的耗时完全相同。')
section(405,'04   16 片取消门槛后，强制匹配能否更快？')
values=[]
for r in ['xy','table']:
    x=row(16,r,'latest')
    values.append([r.upper(),x['volume_ok']+'/'+x['planned'],x['policy_ok']+'/'+x['planned'],
                   x['paired']+'/'+x['planned'],(f"{float(x['gain_pct']):+.2f}%" if x['paired']!='0' else '无配对')])
grid(423,['路由','总量收齐','强制时序收齐','配对组数','配对缩短比例'],values,[15,19,24,20,22])
x=row(16,'table','latest')
peaks=[mean(int(z['peak']) for z in records if z['n']=='16' and z['route']=='xy' and
            p in z['policies'].split('+')) for p in ['volume','latest']]
para(532,f"在 XY 下，强制匹配的平均收齐时间从 1,366.78 延长至 1,929.50 周期。最忙链路的平均负载从 {peaks[0]:,.0f} 增至 {peaks[1]:,.0f} flit。把最晚的结果留在本地，仍可能加重网络竞争。TABLE 下仅 {x['paired']} 组双方完成，无法从中推断整体耗时变化。")
section(608,'05   如何处理未收齐的仿真')
para(634,f'8 片和 16 片分别测试 16 和 32 种调度。XY 各测一次，TABLE 使用种子 307、401、503。带门槛策略复用选中放置的记录。共 384 次仿真，{complete} 次在 8,192 周期内收齐。缩短比例等于 1 减去两种放置在共同完成样本上的平均周期之比。',10.5,18)
para(700,'将两例未收齐的时序仿真延长至 32,768 周期，8 片 F3 仍只收到 1,123 / 1,372 包，16 片 F0 仍只收到 1,412 / 2,940 包。复测表明这两组没有继续收包，尚不能据此确定根因。',10.5,18)
txt(L,768,'数据来源    reference/direct/ 下的 measurements.csv、summary.csv 和 drain.csv',9,'MS',muted)
c.showPage()
c.save()
