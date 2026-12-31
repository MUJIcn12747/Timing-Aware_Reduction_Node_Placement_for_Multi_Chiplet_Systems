from checks import *
from reportlab.lib.utils import simpleSplit
FONT=Path('C:/Windows/Fonts')
for alias,fn in [('R','msyh.ttc'),('B','msyhbd.ttc'),('D','consola.ttf'),('DB','consolab.ttf'),('N','segoeui.ttf'),('NB','segoeuib.ttf')]:
    metrics.registerFont(TTFont(alias,str(FONT/fn)))
W,H=A4
L=42
R=W-L
CW=R-L
navy='#123449'
ink='#193A4E'
text='#223F50'
muted='#526C7C'
line='#CCDBE1'
light='#F1F6F8'
teal='#007665'
tint='#E1F3ED'
rust='#AF481E'
sand='#FFF0E6'
blue='#255B92'
sky='#E9F1FA'
white='#FFFFFF'
pno=0
dest=Path('output/pdf/resnet50_timing_algorithms.pdf')
buf=BytesIO()
c=canvas.Canvas(buf,pagesize=A4,pageCompression=1)
c.setTitle('ResNet-50 Split-K 归约放置｜原时序策略与改进策略')
c.setSubject('整包时序预测、逐 flit 建模、就绪时间启发式与轮转及总量基线的对照')
c.setAuthor('现代 SoC 芯片架构设计课程项目')
col=HexColor
def box(x,y,w,h,fill,stroke=None,r=0,sw=.6):
    c.setFillColor(col(fill))
    if stroke: c.setStrokeColor(col(stroke))
    c.setLineWidth(sw)
    c.roundRect(x,H-y-h,w,h,r,fill=1,stroke=int(bool(stroke)))
def ln(x,y,xx,yy,co=line,w=.7,dash=None):
    c.setStrokeColor(col(co)); c.setLineWidth(w)
    if dash: c.setDash(dash)
    c.line(x,H-y,xx,H-yy)
    if dash: c.setDash()
def circ(x,y,r,color,stroke=None,sw=1):
    if stroke: c.setStrokeColor(col(stroke))
    c.setLineWidth(sw);c.setFillColor(col(color))
    c.circle(x,H-y,r,fill=1,stroke=int(bool(stroke)))
def txt(x,y,s,size=10,co=text,f='R',anchor='l',fit=0):
    s=str(s)
    if fit and metrics.stringWidth(s,f,size)>fit: 
        fs=size*fit/metrics.stringWidth(s,f,size)
        if fs<size*.9:print('fit',pno,s,round(fs,1))
        size=fs
    w=metrics.stringWidth(s,f,size)
    x=x-(w/2 if anchor=='c' else w if anchor=='r' else 0)
    if x<8 or x+w>W-8:print('overflow',pno,s)
    c.setFillColor(col(co)); c.setFont(f,size)
    c.drawString(x,H-y-size*.83,s)
def mid(x,y,s,size=10,co=text,f='R',fit=0):
    txt(x,y-size*.51,s,size,co,f,'c',fit)
def para(y,s,x=L,w=CW,fs=10.6,lead=17,co=text,font='R',bound=0):
    style=ParagraphStyle('body',fontName=font,fontSize=fs,leading=lead,wordWrap='CJK',
                     splitLongWords=False,textColor=col(co),spaceBefore=0,spaceAfter=0)
    par=Paragraph(escape(s),style)
    _,h=par.wrap(w,1000)
    if (bound and y+h>bound) or y+h>790:print('TOO LONG',pno,y,h,'bound',bound,s[:25])
    par.drawOn(c,x,H-y-h)
    return y+h
def section(y,title,badge=None):
    txt(L,y,title,13.5,navy,'B')
    if badge: txt(R,y+3,badge,8.8,teal,'B','r')
def note(y,s,bound=0):
    return para(y,s,fs=9.1,lead=14,co=muted,bound=bound)
def strip(y,title,s,h=64,theme=teal):
    bg=tint if theme==teal else sky if theme==blue else sand
    box(L,y,CW,h,bg)
    box(L,y,3,h,theme)
    txt(L+12,y+9,title,11,theme,'B')
    para(y+26,s,L+12,CW-23,10.05,15.1,text,bound=y+h-1)
def formula(y,eq,suffix='',h=35):
    box(L,y,CW,h,light)
    txt(L+12,y+h*.5-5.8,eq,11.3,blue,'B')
    txt(R-12,y+h*.5-4.5,suffix,9.1,muted,'R','r')
def page(chapter,title,subtitle):
    global pno
    if pno: c.showPage()
    pno+=1
    c.bookmarkPage('p'+str(pno));c.addOutlineEntry(title,'p'+str(pno))
    box(L,26,17,4,teal)
    txt(L+24,22,'RESNET-50     /     SPLIT-K     •     GARNET',8.8,navy,'NB')
    txt(R,21,chapter,9.3,teal,'B','r')
    ln(L,41,R,41)
    txt(L,56,title,22,navy,'B',fit=CW)
    para(91,subtitle,fs=11.1,lead=17.6,co=muted,bound=131)
    ln(L,798,R,798)
    txt(L,807,'现代 SoC 芯片架构设计     /     片上互连与归约放置',8.6,muted)
    txt(R,805,f'{pno:02d}   /   08',10,navy,'DB','r')
def source(s): txt(L,778,s,8.15,muted,'R',fit=CW)
def table(y,rows,widths,rh=23,hh=24,sz=9.9,high=None,emph=None,left=(),code=(),small=None):
    high=high or {}
    emph=emph or {}
    sc=CW/sum(widths)
    for i,row in enumerate(rows):
        h=hh if i==0 else rh
        tone=high.get(i)
        bg=navy if i==0 else tint if tone==teal else sand if tone==rust else sky if tone==blue else light if i%2 else white
        box(L,y,CW,h,bg)
        x=L
        for j,(s,mw) in enumerate(zip(row,widths)):
            w=mw*sc
            co=white if not i else emph.get((i,j),tone or text)
            strong=i==0 or bool(tone) or (i,j) in emph
            face=('DB' if strong else 'D') if i and j in code else ('B' if strong else 'R')
            size=sz if i else min(sz,9.5)
            if i and j in code:size+=1
            if i and small and j in small:size-=.8
            if j in left:txt(x+8,y+h/2-size*.51,s,size,co,face,fit=w-13)
            else:mid(x+w/2,y+h/2,s,size,co,face,fit=w-8)
            x+=w
        y+=h
    ln(L,y,R,y,line)
    return y
def arrow(x,y,xx,yy,co=teal,w=1.5,sz=5):
    a=math.atan2(yy-y,xx-x)
    ln(x,y,xx,yy,co,w)
    path=c.beginPath();path.moveTo(xx,H-yy)
    for da in [.53,-.53]:
        path.lineTo(xx-sz*math.cos(a+da),H-yy+sz*math.sin(a+da))
    path.close();c.setFillColor(col(co));c.drawPath(path,stroke=0,fill=1)
def circnum(n,x,y,color):
    circ(x,y,9,color);mid(x,y,n,10,white,'NB')
def heat(y,m,choice):
    x=L+48;w=76;h=26
    for b in range(4):
        mid(x+b*w+w/2,y+9,'片 '+str(b),10,muted,'B')
        mid(L+20,y+36+b*h,'C'+str(b),11,navy,'NB')
    mid(x+4*w+40,y+9,'跨度',9.5,muted,'B')
    mid(x+4*w+117,y+9,'选中归约片',9.5,muted,'B')
    for b,row in enumerate(m):
        for j,val in enumerate(row):
            selected=(str(j)==choice[b])
            bg=teal if selected else '#E1EBF3' if val>=510 else light
            box(x+j*w+1,y+b*h+23,w-2,h-2,bg)
            mid(x+j*w+w/2,y+35+b*h,val,11.4,white if selected else navy,'NB' if selected else 'N')
        mid(x+4*w+40,y+35+b*h,max(row)-min(row),11,rust if b>1 else text,'NB')
        mid(x+4*w+117,y+35+b*h,'片 '+choice[b],10.6,teal,'B')
    ln(L,y+128,R,y+128)


page('01    问题与输入','ResNet-50 Split-K 的归约放置策略','四片各算出一份部分和，哪一片应该负责收齐？本文用同一批数据演算两版时序算法，再将它们与轮转和累计总量策略比较。')
section(143,'一批结果对应 24 种放置','4 个输出块  ×  4 个 Chiplet')
para(170,'选取 ResNet-50 的 conv4_x 中一个 3×3 卷积。将 K=3×3×256=2,304 均分到四片，每片算 576 项。把 14 行输出按 3、3、4、4 行切成 C0 至 C3。每片汇总一个块，共有 4! = 24 种分配。',bound=227)
def mesh(x0,y0):
    def at(i):return (x0+22+(i%4)*45+(i%4//2)*9, y0+21+i//4*40+(i//8)*9)
    for chip in range(4):
        x=x0+99*(chip%2);y=y0+89*(chip//2)
        box(x,y,89,81,[light,sky,sky,light][chip],None,5)
    for i in range(16):
        for j in [i+1,i+4]:
            if j>15 or (j==i+1 and i%4==3):continue
            ln(*at(i),*at(j),co='#ADBFCA',w=.95)
    for a,b in [(4,5),(5,6),(6,10),(10,14),(12,13),(13,14)]:
        x,y=at(a);xx,yy=at(b)
        arrow(x,y,xx-(12 if x!=xx else 0),yy-(12 if y!=yy else 0),teal,2.1,6.4)
    for i in range(16):
        x,y=at(i)
        active=i in (4,6,12,14)
        circ(x,y,10.7,teal if i==14 else white,teal if active else '#AFBFCC',1.45 if active else .75)
        mid(x,y,i,9.7,white if i==14 else teal if active else muted,'NB')
mesh(L+6,239)
txt(L+220,240,'如何读放置码 1230',12,navy,'B')
for b,dst in enumerate('1230'):
    xx=L+248+b*66
    mid(xx,278,'C'+str(b),10,muted,'NB')
    mid(xx,302,'片 '+dst,13,teal if b==2 else navy,'B')
    if b!=3:ln(xx+32,269,xx+32,311)
para(323,'第三位是 3，表示 C2 在片 3 汇总。片 3 的节点 14 保留本地部分和。其余三片的节点 4、6、12 沿绿色路径发往 14。更换归约片，就会改变哪一份数据可以留在本地。',x=L+220,w=CW-220,fs=10.15,lead=16,bound=410)
note(423,'图 1    4×4 Mesh 中的 C2 通信。四个 2×2 区域按左上、右上、左下、右下编号为片 0 至片 3。')
section(463,'网络实际传了多少数据？')
para(488,'包数缩至 1/16 后，每份远端部分和占 42 包（小块）或 56 包（大块）。每包 64 B 数据加 8 B 头部，按 16 B 链路宽度拆成 5 个 flit（流控单元）。整批 12 条流、588 包、2,940 个 flit，无背景流。',bound=547)
section(555,'预计就绪、请求发送和实际收齐是三个时刻')
para(580,'R[b,c] 表示片 c 预计完成块 b 的时刻。第 i 包从 i=0 起，在 R[b,c] + iP 时请求发送。P 是相邻请求的间隔，主实验取 1 周期。网络排队和流控会推迟实际到达。',bound=636)
formula(631,'整批用时 = max（最晚本地就绪，最晚远端尾 flit 到达）− 全局最早就绪')
strip(683,'如何阅读后面的案例','正向 F0 中，片 c 从同编号输出块开始循环计算。反向 R0 把每片的顺序颠倒。k 是计算耗时倍率。Python 给出就绪时间，Garnet 模拟网络传输，未执行整网推理。',72)
source('实验设置    generate.py  ·  ../traffic.py  ·  ../splitk.py  ·  timing_policy.py  /  scenario()')

page('02    原时序算法','原时序策略怎样给 24 种放置打分？','原版按整包估计每一跳的等待时间。它把一批流量在 24 种放置下各推演一遍，再选预测收齐最早的一种。下面沿反向调度 R0 的一条流走完这个过程。')
section(143,'第一步　把放置码展开为通信请求','R0   /   k=1   /   P=1')
para(169,'以候选 3012 为例。C2 在片 1 的节点 6 汇总。四片的 C2 就绪周期依次是 46、74、102、9。片 1 在第 74 周期本地就绪，另外三片各发送 56 包。',bound=212)
table(215,[['来源','就绪周期','目的节点','XY 路径','请求周期'],['片 3','9','6','14 → 10 → 6','9 至 64'],['片 0','46','6','4 → 5 → 6','46 至 101'],['片 2','102','6','12 → 13 → 14 → 10 → 6','102 至 157']],[70,80,80,181,100],rh=21,hh=22,high={1:teal})
section(320,'第二步　用每条有向链路的空闲时刻计算排队')
para(345,'先按请求时刻排序。同一源每周期最多提交一个请求。把各包首跳放进事件队列，每次取最早就绪的事件，同周期按包序号处理。设 a 是本跳就绪时刻，f 是链路下次可用时刻。',bound=394)
formula(391,'开始 s = max(a, f)     等待 w = s − a     更新 f = s + 5','每包独占链路 5 周期')
para(438,'XY 路由先水平后垂直。下一跳就绪时刻为 f + 链路延迟 + 1 周期路由开销。首包从节点 14 到 10，用 9 + 5 + 1 + 1 = 16 算出片内一跳的结束时刻。再跨片到节点 6，预计在 16 + 5 + 4 + 1 = 26 周期到达。',bound=497)
def t_old():
    xx=lambda t:L+109+(t-8)*15.4
    for v in [9,14,16,19,21,26,31]:
        x=xx(v);ln(x,517,x,578,line,.6)
        mid(x,508,v,8.7,muted,'N')
    for i,(txt1,a,b) in enumerate([('14 → 10   片内',9,14),('10 → 6     跨片',16,21)]):
        y=521+30*i
        txt(L,y+4,txt1,9.6,navy,'B')
        for j in range(2):
            x=xx(a+5*j)
            box(x,y,xx(b)-xx(a)-.7,20,[teal,blue][j])
            mid((x+xx(b+5*j))/2,y+10,'包 '+str(j),9,white,'B')
    ln(xx(10),545,xx(14),545,rust,1.5);mid(xx(12),553,'等 4 周期',8.1,rust,'B')
    arrow(xx(26),561,xx(31),561,blue,1.2,4)
    mid(xx(28.5),550,'延迟 + 1',8.3,blue)
    txt(xx(31)+4,555,'到达',8.7,blue,'B')
t_old()
note(586,'图 2    原模型中的链路占用。包 1 在第 10 周期请求，到第 14 周期才可发送，预计第 31 周期到达。')
section(619,'第三步　按优先级逐项比较')
para(646,'对每个放置先取最晚本地就绪与最晚远端到达的较大值。依次最小化预测收齐时刻、单跳最大等待、所有跳的等待总和、峰值链路包数、链路包数平方和。仍并列时取编号最小者。',bound=700)
strip(701,'为什么最终选 3012？','3012 与 0312 的预测收齐时间均为 581，最大等待均为 235。累计等待分别为 90,678 和 95,214 周期，第三项决定选 3012。这里的累计等待可跨包重叠，不能当作整批耗时。',64,blue)
source('代码    ../strategy.py  /  injection_events()、predict()、choose("temporal_finish")     数据    results_s16_v1/results.csv')

page('03    改进一  /  预测模型','逐 flit 模型如何修正原来的误判？','原策略只给链路记下次空闲时刻。即使三股流从不同端口到达，接收端每周期仍只能收一个 flit。逐 flit 模型显式追踪这个限制和沿途的队列状态。')
section(143,'每个周期，模型依次处理四件事','沿用 R0   /   k=1   /   P=1')
for i,(name,detail) in enumerate([
 ('接收与返还信用','先处理返回的缓冲区空位通知（信用），再接收本周期到达的 flit。尾 flit 对应的释放通知返回后，虚通道才可重新分配。'),
 ('源端注入','在本配置中，请求提交 3 周期后可参与网络接口调度。数据网络的每个端口有 4 条虚通道，各缓冲 4 个 flit。源端轮流从有信用的队列发出一个 flit。'),
 ('争用输出端口','每个输入端先选一条能前进的虚通道，再由每个输出端轮流选一个输入。包头申请下游虚通道，后续 flit 沿用该分配，信用不足时等待。'),
 ('记录完成时刻','获准的 flit 在 1 周期路由开销和链路延迟后抵达下一跳。记录各目的端最后一次接收，结合本地就绪时间给出每个候选的收齐周期。')]):
    y=173+i*48
    circnum(i+1,L+10,y+10,teal)
    txt(L+28,y+4,name,10.4,navy,'B')
    para(y,detail,L+126,CW-126,9.95,15.2,bound=y+46)
section(376,'在节点 6，四个包怎样共享接收端？','Garnet 原始接收记录')
r=traces[1,'3012'][2]
assert r[19][0]==42 and r[20][0]==49
for t in range(23,50):
    x=L+12+(t-23)*18.6
    if t<=42:
        tick,pid,idx=r[t-23];assert tick==t
        bg=[teal,blue,'#745393','#B45527'][[9,10,13,14].index(pid)]
        box(x,421,17.8,24,bg);mid(x+8.9,433,pid,8.8,white,'NB')
    elif t<=48:box(x,421,17.8,24,light)
    else:box(x,421,17.8,24,navy);mid(x+8.9,433,r[20][1],8.8,white,'NB')
    if t in [23,27,31,35,39,43,49]:
        mid(x+9,410,t,8.8,muted,'NB')
for k in range(5):mid(L+12+(k*4+2)*18.6,458,'flit '+str(k),8.8,muted,'N')
mid(L+12+23*18.6,433,'空闲 6 周期',8.7,muted,'B')
note(477,'图 3    上方为周期，色块内为包 ID。节点 6 依次收到四个包的同序号 flit。节点 14 发来的首包（ID 9）在第 23、27、31、35、39 周期分五次到达，尾 flit 比上一页的整包估计晚了 13 周期。',bound=519)
section(523,'在相同候选中，预测的快慢顺序发生了反转')
table(549,[['放置','整包预测','逐 flit 回测','Garnet 实测','整包低估'],['3012','581','940','940','359'],['2301','654','893','893','239'],['0123','618','946','946','328']],[80,108,118,117,90],rh=21,hh=22,code=(0,),high={2:teal})
para(643,'整包预测让 3012 领先 73 周期，实测却是 2301 快 47 周期。两者都等 C2 收齐。2301 的首个 flit 晚到 7 周期，但接收空闲从 78 降到 24 周期，净省 54 − 7 = 47 周期。',bound=694)
strip(697,'回测能说明什么？','整包模型在正反向各 24 个放置上的平均绝对误差为 303.33 和 297.67 周期。逐 flit 模型在 48 次回测以及预先保存预测的 8 组 P=2、P=5 验证中均与实测吻合。',67)
source('代码与记录    flit_model.py  ·  model_v1/replay.csv  ·  pacing_v1/comparison.csv  ·  R0 / 3012 / trace.log')


page('04    改进二  /  放置决策','把最晚完成的部分和留在本地','后续主实验用就绪时间直接选择放置。先判断晚发数据是否可能拖慢收齐，再把晚完成的部分和尽量留在归约片。做这个决定时无需对 24 种放置逐 flit 仿真。')
section(143,'从计算顺序得到就绪时间','F0   /   k=8   /   P=1')
para(169,'按每 49 个输出位置耗时 32 周期估算，42 和 56 个位置向上取整分别需 28 和 37 周期。乘以 k=8 后，片 0 按 C0 至 C3 的顺序在第 224、448、744、1,040 周期完成。各片统一减去最早的 224 周期，片 0 这一列得到 0、224、520、816。',bound=228)
heat(234,foreground_ready_times(f8),'1230')
note(372,'图 4    预计就绪时刻，单位为周期。绿色表示保留在本地的部分和。每行选一次，每列也只能选一次。')
section(412,'第一步　比较大块就绪跨度和两股流的传输时间')
para(438,'大块 C2、C3 的每份远端部分和各占 56 × 5 = 280 个 flit。目的端每周期接收一个 flit，连续接收两份至少需要 560 周期。若第三份很晚才准备好，接收端可能先收完前两份，再空等最后一份。',bound=496)
formula(496,'大块跨度 D = max（C2 跨度，C3 跨度）','本例 D = 816 − 72 = 744 周期')
para(541,'当 D ≤ 560 时，沿用早期两种调度中校准得到的固定放置 2301。当 D > 560 时，进入按就绪时间分配的分支。本例 744 > 560。门槛忽略了路径与流控，只是估计值。',bound=595)
section(602,'第二步　选出四份本地部分和')
para(628,'在 24 种合法放置 p 中，最大化本地就绪时刻之和 S(p) = Σ R[b,p[b]]。若多个块最晚完成的片相同，枚举可避免把两个块都分给一片。S 并列时，先比累计流量得分，再取编号最小者。',bound=682)
strip(693,'F0 的选择为 1230','四个 816 分布在不同列，1230 得 4 × 816 = 3,264 分。2301 得 592 + 520 + 520 + 592 = 2,224 分。分数只用于排序，真实的模拟收齐周期仍需用 Garnet 验证。',70)
source('决策入口    timing_policy.py  /  scenario()、choose_timing()、choose_last()    其中 choose_endpoint() 仅作诊断')

page('05    机制  /  接收端记录','一个块快了 203 周期，整批为何只快 118？','在 F0、k=8 下，把固定参照 2301 换成 1230，C2 的归约片从片 0 变成片 3。跟踪三个来源的实际接收记录，可以看到整批时间取决于哪个块最后完成。')
section(143,'C2 的三份远端部分和来自哪里？','两种放置均接收 840 个 flit')
table(171,[['放置','本地保留','第 1 股远端流','第 2 股远端流','第 3 股远端流'],
     ['2301','片 0，520','片 2，72','片 1，296','片 3，816'],
     ['1230','片 3，816','片 2，72','片 1，296','片 0，520']],
      [63,106,114,114,114],rh=24,code=(0,),emph={(1,4):rust,(2,1):teal,(2,4):teal})
note(254,'每格列出来源片和就绪周期。更换归约片后，最后一股远端流的请求可以提前 296 周期开始。')
section(289,'相同的接收量，空闲时间不同','时间轴取自 Garnet 日志')
def stripeplot():
    xmin=L+85;xmax=R-39
    def xx(t):return xmin+(xmax-xmin)*t/1200
    for v in range(0,1201,200):
        ln(xx(v),343,xx(v),473,line,.5)
        mid(xx(v),331,f'{v:,}',8.6,muted,'N')
    for i,(p,b) in enumerate([('2301',2),('1230',2),('2301',3),('1230',3)]):
        y=350+i*31+(7 if i>1 else 0)
        evts=[v[0] for v in traces[8,p][b]]
        color=teal if p=='1230' else blue
        txt(L,y+2.5,f'C{b}   /   {p}',9.9,color,'DB')
        box(xx(evts[0]),y,xx(evts[-1]+1)-xx(evts[0]),16,'#F5D9C7')
        for _,group in groupby(enumerate(evts),lambda q:q[1]-q[0]):
            g=list(group)
            box(xx(g[0][1]),y,xx(g[-1][1]+1)-xx(g[0][1]),16,color)
        txt(xx(evts[-1])+5,y+3,f'{evts[-1]:,}',9.5,color,'NB')
    for k,(title,co) in enumerate([('2301 接收',blue),('1230 接收',teal),('首末接收间的空闲','#F5D9C7')]):
        x=L+88+k*113;box(x,488,13,8,co);txt(x+18,487,title,8.8,muted)
stripeplot()
note(509,'图 5    每个实色条段表示连续收到 flit 的周期。橙色间隙表示这一周期没有接收。最右侧标出最后接收周期。')
section(549,'用首个接收周期和空闲周期复算结果')
para(575,'C2 两次都从第 86 周期接收。首尾周期都计入，末次接收 = 首次接收 + flit 数 − 1 + 空闲周期。2301 有 269 个空闲周期，结果为 86 + 840 − 1 + 269 = 1,194。1230 只有 66 个空闲周期，结果为 991。',bound=632)
para(637,'对 2301，C2 在第 1,194 周期收齐，晚于 C3 的 1,187。换成 1230 后，C0、C1、C2、C3 分别在第 884、820、991、1,076 周期收齐，最后完成的块变为 C3。',bound=697)
strip(702,'整批只节省 1,194 − 1,076 = 118 周期','C2 提前了 203 周期，但仍需等待 C3 额外的 85 周期。此处比较的是固定 2301 与 1230。这一场景的原时序与改进时序都选了 1230。',62)
source('数据    timing_gem5_v2/audit46/endpoints.csv、flows.csv    逐周期条带    timing_gem5_v2/runs/k8_F0/ 下两份 trace.log')

page('06    两版时序策略比较','预测收齐时间和选择归约位置有什么区别？','原策略先预测再选择。逐 flit 模型让这个预测更接近网络行为。新策略直接使用就绪时刻和预先选定的回退方案，能省去决策时的逐包推演。')
section(142,'三种方法处理的信息不同')
table(170,[['比较维度','原时序策略','逐 flit 模型筛选','改进时序策略'],
 ['输入','就绪表、流量、路径','另需虚通道和信用参数','就绪表、包数、回退放置'],
 ['如何评分','模拟各包逐跳等待','逐周期计算到达时刻','比较跨度和本地就绪总和'],
 ['目标','最小预测收齐时刻','最小预测收齐时刻','跨度大时优先留住晚完成者'],
 ['计算量来源','每个候选的包与跳数','端口数、周期数和队列','查门槛或比较 24 个四项和'],
 ['局限','遗漏目的端串行接收','依赖当前网络微结构','门槛附近可能错过更快方案']],
 [72,132,148,159],rh=26,hh=25,sz=9.6,emph={(i,0):navy for i in range(1,6)})
note(339,'本文按 ResNet-50 报告命名。原时序指 temporal_finish。更早的 temporal 把最大等待放首位，在 R0、k=1 时选 3210，实测同为 940 周期。改进时序指 choose_timing，逐 flit 筛选单列。',bound=378)
section(387,'把算法放回同一场景','单元格为放置码 / 实测周期')
table(414,[['场景','原时序','逐 flit 筛选','改进时序','决策差别'],
 ['F0，k=1','2301 / 891','1302 / 889','2301 / 891','回退与原版一致'],
 ['R0，k=1','3012 / 940','2301 / 893','2301 / 893','回退省 47 周期'],
 ['F0，k=8','1230 / 1,076','1230 / 1,076','1230 / 1,076','三者选中同一放置']],
 [82,97,102,108,122],rh=24,hh=24,sz=9.6,high={2:teal})
note(523,'逐 flit 列按全部 24 个预测值回测选择，并列取编号最小者。其他并列最优包括 k=1 的 F0 下的 3102 和 R0 下的 3201。表中用时均取对应的 Garnet 记录。',bound=567)
section(573,'切换门槛也会选错','仅使用离线模型的反例')
para(600,'k=6 时，大块跨度为 558 周期，只差 2 周期就达到门槛。改进策略回退到 2301，八种调度的预测均值为 1,096.25 周期。原策略和直接保留晚完成数据的方案均为 1,039.50 周期。这次回退反而多用 56.75 周期。',bound=663)
strip(679,'预测时间不准，仍可能选对位置','F0、k=8 下，原策略预测 1230 用时 884 周期，实测 1,076，相差 192 周期，但排序仍把它放在第一位。比较算法时要分别检查时间误差和选定方案距离最优值的差距。',76,blue)
source('代码    ../strategy.py、flit_model.py、timing_policy.py    数据    timing_v2/model_grid.csv、summary.csv、timing_order_v2/optima.csv')


page('07    四种策略  /  基线与小跨度','轮转和总量策略为什么都选 0123？','轮转按块编号分配，累计总量按链路负载选择。两种策略在这个负载下恰好选到同一放置。比较两者时，需要看总量策略如何处理并列。')
section(142,'轮转放置　依次把 C0 至 C3 分给片 0 至片 3')
para(168,'程序的 round_robin 固定返回 0123。每片恰好负责一个块，既不读取预计就绪时刻，也不计算链路负载。这里的轮转指按输出块编号分配，同一批重复运行时不会改变起点。',bound=220)
section(225,'总量放置　先比较链路峰值，再看负载是否集中')
para(252,'对每个候选，沿每条流的 XY 路径把包数加到经过的有向链路上，得到 L(e)。以 0123 的 C2 为例，节点 4 和 6 各有 56 包经过 4 → 8，合计 112 包。先找最大链路包数最小的候选，再比较所有链路的包数平方和，仍相同时选编号最小的放置。',bound=315)
table(320,[['候选数','代表放置','峰值（包）','包数平方和','处理'],
 ['16','0123、1230、2301','112','117,600','并列，以编号选 0123'],
 ['8','1302、3102','112','137,200','第二项较大，淘汰']],
 [56,145,82,92,136],rh=24,hh=24,sz=9.6,high={1:teal})
para(407,'24 种放置的峰值都一样。0123 的非零链路中，8 条传 42 包，8 条传 56 包，4 条传 84 包，4 条传 112 包。平方和为 8×42² + 8×56² + 4×84² + 4×112² = 117,600。改变计算顺序不会改变这个分数。',bound=469)
section(477,'四种策略在小跨度下的表现','XY   /   k=1   /   P=1')
table(505,[['策略','正向 F0','反向 R0','平均周期','相对轮转缩短'],
 ['轮转','0123 / 966','0123 / 946','956','0%'],
 ['总量','0123 / 966','0123 / 946','956','0%'],
 ['原时序','2301 / 891','3012 / 940','915.5','4.24%'],
 ['改进时序','2301 / 891','2301 / 893','892','6.69%']],
 [95,111,111,88,106],rh=23,hh=23,sz=9.9,high={4:teal})
note(631,'两列场景均为放置码 / Garnet 实测周期。收益先对两种调度的收齐时间取等权均值，再与基线均值比较。')
strip(675,'这 2.57% 的差距来自回退方案','大块跨度为 93 周期，改进策略两次都回退到 2301。它相对原时序从 915.5 降到 892 周期。2301 是用这批历史数据校准的固定放置，这项对比不能证明动态选择带来了收益。',80)
source('口径    ../strategy.py  /  volume_score()、round_robin    数据    results_s16_v1/results.csv、evaluation.json')

page('08    四种策略  /  逐场景对照','就绪时间拉开后，两版时序策略表现相同','大块预计就绪跨度从 93 增至 744 周期。让每片的计算起点循环平移 0 至 3 位，得到正反向各四种调度。两版策略的选择随调度变化，但每次都彼此一致。')
section(142,'八种调度逐项比较','XY   /   k=8   /   P=1   /   单位为周期')
arr=[['调度','轮转 0123','总量 0123','原时序','改进时序','固定 2301','比轮转省']]
for s in tp.ORDERS:
    rec=selections[8,s]
    a,b,old,fine,new,ref=rec['values']
    arr.append([s,f'{a:,}',f'{b:,}',f"{rec['old']} / {old:,}",f"{rec['new']} / {new:,}",f'{ref:,}',f'{a-new}'])
arr.append(['均值','1,215.75','1,215.75','1,087.25','1,087.25','1,196.75','128.50'])
table(171,arr,[48,69,68,94,94,72,66],rh=21.6,hh=23,sz=9.35,high={9:teal},emph={(2,6):muted,(5,6):muted})
note(400,'时序列为放置码 / 周期。原时序按既有算法离线重算放置，再与同调度、同放置的 gem5 记录配对。相同配置共用同一条实测记录。F1 和 R0 的四种策略均选 0123。',bound=437)
section(446,'比较对象决定收益的含义')
para(472,'相对轮转或总量，两版时序平均快 128.5 周期，缩短 10.57%，6 胜 2 平。改与全部 24 种候选中的最佳固定放置 2301 比较，平均仍快 109.5 周期，缩短 9.15%。这两项都是时序放置相对固定方案的收益。',bound=528)
para(534,'逐调度最优值也可核对。192 个调度与放置组合中，114 个已有实测，另 78 个的乐观接收时间下界已经慢于各自调度的最快实测值。八次时序选择均达到该调度最优，F1 和 R0 各有两个并列最优。',bound=594)
section(604,'换成随机最短路径后，基线怎样变化？','多路径 TABLE 扩展')
para(629,'TABLE 按每跳等概率选择最短方向，总量策略按期望包数选出 0123。就绪策略若改用期望总量破除并列，八次选择也不变。在该路由下，轮转和总量平均用时均为 1,184 周期，改进时序为 996.375 周期，缩短 15.85%。这里没有计入更换路由的收益。',bound=689)
strip(700,'结论　大跨度下，两版时序策略均优于固定基线','小跨度时，改进版依赖校准过的固定放置。大跨度时，两版策略逐调度打平。改进版省去逐包推演，但实验没有测量决策开销或整网推理加速比。',65)
source('来源    timing_gem5_v2/order.csv  ·  timing_fixed_v2/rank_bounds.csv  ·  timing_order_v2/optima.csv  ·  multipath_v1/comparison_v2/paired.csv')
assert pno==8
c.showPage()
c.save()
dest.write_bytes(buf.getvalue())
print(dest.resolve(),len(buf.getvalue()))
