"""Generate the four-chiplet course note from the recorded four-chiplet experiment only."""
from pathlib import Path
import configparser,csv,io,json,sys,re,math
from statistics import mean
from reportlab.pdfgen import canvas
from reportlab.pdfbase import pdfmetrics as pm
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.lib.colors import HexColor
ROOT=Path(__file__).resolve().parent.parent
sys.path.insert(0,str(ROOT))
from timing_policy import scenario,choose_timing,foreground_ready_times,ORDERS,VOLUME,VOL_TIES
from traffic import chip,CHIPLETS
from flit_model import predict
def read(path):return json.loads(path.read_text())
def rows(path):
    with (ROOT/path).open() as f:return list(csv.DictReader(f))
runs=ROOT/'timing_gem5_v2/runs/k8_F0'
a=runs/'1230'
r=read(a/'scenario.json')
R=foreground_ready_times(r)
assert R==foreground_ready_times(scenario('F0',8))
assert choose_timing(r)=='1230' and choose_timing(scenario('F0',6))=='2301'
assert len(VOL_TIES)==16 and VOLUME['1230']==VOLUME['2301']==(112,117600)
assert [sum(R[i][int(p[i])] for i in range(4)) for p in ('1230','2301')]==[3264,2224]
assert r['workload']['gemm_MKN']==[196,2304,256] and not r['background']
assert [b['count'] for b in r['foreground_blocks']]==[42,42,56,56]
for p,expected in [('1230',1076),('2301',1194)]:
    d=read(runs/p/'scheduled_summary.json')
    assert d['foreground_batch_cycles']==predict(p,r)==expected
    assert [d[k] for k in ['foreground_packets','flits_received','flit_hops','cross_chiplet_flit_hops']]==[588,2940,7840,3920]
cfg=configparser.ConfigParser(interpolation=None,strict=False)
cfg.read(a/'config.ini')
net=cfg['system.ruby.network']
assert [net.getint(k) for k in ['num_rows','ni_flit_size','vcs_per_vnet','buffers_per_data_vc','routing_algorithm']]==[4,16,4,4,1]
assert len(net['routers'].split())==16 and all(cfg[x].getint('latency')==1 for x in net['routers'].split())
assert cfg['system.ruby.clk_domain'].getint('clock')==1000
inside=outside=0
for l in net['int_links'].split():
    link=cfg[l]
    u,v=[cfg[link[k]].getint('router_id') for k in ('src_node','dst_node')]
    delay=1 if chip(u)==chip(v) else 4
    inside+=int(delay==1);outside+=int(delay==4)
    assert all(cfg[link[k]].getint('link_latency')==delay for k in ('network_link','credit_link'))
assert (inside,outside)==(32,16)
times=[]
with (a/'trace.log').open() as fh:
    for l in fh:
        if 'PacketId=1 Id=0 ' in l and (' Consuming:' in l or 'Recieved flit:' in l):
            times.append(int(l.split(':',1)[0])//1000)
            if len(times)==4:break
assert times==[5,7,12,14]
audit=read(ROOT/'timing_gem5_v2/audit_final/audit.json')
assert audit['total_distinct_traces']==184 and audit['measured_receive_slots']==540960 and audit['mismatched_receive_slots']==0
pairs=rows('multipath_v1/comparison_v2/paired.csv')
thresholds=rows('multipath_v1/comparison_v2/thresholds.csv')
table=[]
for name in ('xy','table'):
    cases=[z for z in pairs if z['stage']=='main' and z['routing']==name]
    assert len(cases)==8 and all(choose_timing(scenario(z['order'],8))==z['choice'] for z in cases)
    b,x=[mean(float(z[k]) for z in cases) for k in ('volume','timing')]
    ref=next(z for z in thresholds if z['route']==name and z['baseline']=='best_fixed')
    f=float(ref['mean_baseline'])
    assert x==float(ref['correct'])
    table.append([name.upper(),f'{b:,.2f}',f"{ref['placement']}  /  {f:,.2f}",f'{x:,.3f}',f'{(1-x/b)*100:.2f}%',f'{(1-x/f)*100:.2f}%'])
assert round((1196.75-1087.25)/(1266+5/6-1087.25)*100,2)==60.97
print('checked input, decision, config, trace, timing, averages',inside,outside,table)
for f,kind in [('msyh','R'),('msyhbd','B')]:
    pm.registerFont(TTFont(kind,'/mnt/c/Windows/Fonts/'+f+'.ttc'))
W,H=595.28,841.89
B=io.BytesIO()
c=canvas.Canvas(B,pagesize=(W,H),invariant=1,pageCompression=1)
c.setTitle('四片 Split-K 归约放置 | 时序预测与 Garnet 实验设置')
c.setAuthor('现代 SoC 芯片架构设计 · 课程项目')
ink='#122E43';teal='#007564';sea='#E3F3EF';slate='#486376';muted='#D4E0E6';pale='#F0F5F8';red='#A64021';sand='#FBEDE3';white='#FFFFFF';blue='#235F94';gold='#FFDE99'
def line(x,y,X,Y,col=muted,w=.65):
    c.setLineWidth(w);c.setStrokeColor(HexColor(col));c.line(x,H-y,X,H-Y)
def rect(x,y,w,h,col):
    c.setFillColor(HexColor(col));c.rect(x,H-y-h,w,h,stroke=0,fill=1)
def dot(x,y,r,col):
    c.setFillColor(HexColor(col));c.circle(x,H-y,r,stroke=0,fill=1)
def arrow(x,y,X,Y,col=slate,w=1.4,h=5):
    line(x,y,X,Y,col,w)
    a=math.atan2(Y-y,X-x)
    p=c.beginPath();p.moveTo(X,H-Y)
    for t in (a-.55,a+.55):p.lineTo(X-h*math.cos(t),H-Y+h*math.sin(t))
    p.close();c.setFillColor(HexColor(col));c.drawPath(p,fill=1,stroke=0)
def text(x,y,s,z=10,col=ink,b=0,align='l',width=None):
    s=str(s);face='B' if b else 'R';size=pm.stringWidth(s,face,z)
    if width and size>width:
        z*=width/size;size=width
        if z<8:print('small text',round(z,1),s)
    left=x-(size/2 if align=='c' else size if align=='r' else 0)
    assert left>=0 and left+size<W and y<H,(s,left,size,y)
    c.setFont(face,z);c.setFillColor(HexColor(col));c.drawString(left,H-y,s)
def desc(y,s,x=40,w=515,z=10.7,lh=18,col=ink,limit=3):
    ls=[];cur=''
    for t in re.findall(r'[a-zA-Z0-9]+(?:[×/._,][a-zA-Z0-9]+)*%?|.',s):
        if pm.stringWidth(cur+t,'R',z)>w-8 and t not in '。，、！）%？》':
            ls.append(cur.rstrip());cur=''
        cur+=t
    if cur:ls.append(cur.rstrip())
    if len(ls)>limit:print('check height',page,y,len(ls),ls)
    for i,l in enumerate(ls):text(x,y+i*lh,l,z,col,width=w)
def note(y,s,limit=2):desc(y,s,z=9.3,lh=15.5,col=slate,limit=limit)
def sec(y,n,s):
    text(40,y,n,11,teal,1);text(68,y,s,14,ink,1,width=487)
def head(i,topic,title,summary):
    global page
    page=i
    c.bookmarkPage('p'+str(i));c.addOutlineEntry(title,'p'+str(i))
    rect(40,30,19,4,teal)
    text(40,54,'现代 SoC 芯片架构设计    /    课程项目补充报告',9,teal,1)
    text(555,54,topic,9,slate,1,'r')
    text(40,99,title,23,ink,1,width=515)
    desc(127,summary,z=11.1,lh=19,col=slate,limit=2)
def footer(src):
    line(40,790,555,790);text(40,809,src,8.3,slate,width=458)
    text(555,810,'0%d  /  05'%page,9.5,teal,1,'r')
    c.showPage()
def block(y,h,title,s):
    rect(40,y,515,h,sea);rect(40,y,3,h,teal)
    text(54,y+22,title,11.5,teal,1,width=486)
    desc(y+43,s,54,486,10.35,16,ink,math.floor((h-49)/16)+1)
def grid(y,header,widths,body,h=26,z=10,center=False):
    assert sum(widths)==515
    for i,row in enumerate([header]+body):
        rect(40,y,515,h,ink if i==0 else pale if i%2 else white)
        x=40
        for k,(s,w) in enumerate(zip(row,widths)):
            loc='l' if k==0 else 'c' if center else 'r'
            xx=x+(8 if loc=='l' else w/2 if loc=='c' else w-8)
            text(xx,y+h*.5+z*.36,s,z,white if not i else teal if k==0 else ink,k==0 or not i,loc,w-13)
            x+=w
        y+=h
    line(40,y,555,y)
head(1,'实验模型与设置   /   问题 2','四片 Split-K 归约的时序预测与仿真',
     '四个 Chiplet 各算一份部分和，选其中一片汇总。能否利用预计完成顺序，把最晚算完的那份留在本地，让其余数据提早传输？')
sec(182,'01','计划决定放置，实际发包决定收齐时间')
for x,t,s1,s2 in [(40,'负载生成','卷积形状与分块','四片的计算顺序'),(176,'预测与决策','预计就绪表','归约片排列 p'),(312,'Garnet 仿真','实际就绪表','12 股远端流'),(448,'统计与核验','尾 flit 到达时刻','本地部分和就绪')]:
    rect(x,204,107,78,sea if x==176 else pale)
    text(x+53.5,224,t,10.7,teal if x==176 else ink,1,'c')
    text(x+53.5,247,s1,9.4,slate,0,'c')
    text(x+53.5,265,s2,9.4,slate,0,'c')
    if x!=448:arrow(x+112,243,x+131,243,teal,1.7,6)
desc(308,'仿真按单层卷积形状生成通信流量，不执行整网推理。放置码按 C0 至 C3 记录归约片，如 2301 表示四块依次交给片 2、3、0、1。起点误判只改变选址所用的计划，实际发包调度保持不变。',limit=2)
sec(367,'02','怎样比较三种放置方法')
for j,(h,s) in enumerate([
 ('总量基线','逐个计算 24 种合法放置的链路包数，先减小最大值，再减小平方和。XY 下有 16 种并列，按编号选 0123。TABLE 用逐跳期望包数，也选 0123。'),
 ('最佳固定','同一放置用于全部八种调度，比较平均收齐时间。XY 的 2301 由前期实验选定，再用实测与下界验证排名。TABLE 的 1230 由事后全枚举选出。'),
 ('时序策略','根据预计就绪时间逐批选择归约片。保持计算任务、包长、注入规则和实际调度一致，在同一路由下比较收齐时间。')]):
    y=397+54*j
    text(40,y,h,10.8,teal,1)
    desc(y,s,115,440,10.1,16.8,ink,2)
    line(40,y+31,555,y+31)
sec(574,'03','八种调度等权平均，单位为周期')
grid(590,['路由','总量基线','最佳固定及均值','时序均值','较总量缩短','较固定缩短'],[66,78,119,83,84,85],table,26,9.55)
note(688,'收益率 = 1 − 时序平均周期 / 对照平均周期。XY 和 TABLE 分别计算。前者先横后纵，后者在等权最短下一跳中随机选择。两者都固定四个归约片，改变的是各片负责的输出块。')
desc(738,'测量范围从最早一份部分和就绪，到全部远端包抵达且本地部分和就绪。未计入求和、结果再分发或策略计算开销，表内收益只代表通信收齐阶段。',limit=2)
footer('数据依据    multipath_v1/comparison_v2/paired.csv、thresholds.csv 与 timing_fixed_v2/rank_bounds.csv')
head(2,'ResNet-50 分块映射   /   问题 5','卷积如何划分成四片上的 12 股远端流？',
     '以 conv4_x 中一层步长为 1 的 3×3 卷积为例。批大小为 1，输入和输出均为 256 通道、14×14 个空间位置。这里用矩阵展开说明依赖关系。')
sec(182,'01','沿规约维度切四份，每片都算全部输出块')
text(40,210,'A  [196 × 2304]',10,slate,1)
text(240,210,'B  [2304 × 256]',10,slate,1)
text(401,210,'C  [196 × 256]',10,slate,1)
cols=[teal,blue,'#7A5790',red]
for j in range(4):
    rect(40+40*j,224,38.5,94,cols[j])
    text(59+j*40,262,'片 '+str(j),10,white,1,'c')
    text(59+j*40,283,'576',9.5,white,0,'c')
    rect(240,224+23.5*j,119,22,cols[j])
    text(299.5,239+23.5*j,f'片 {j}   ·   576 行',9.2,white,1,'c')
text(219,278,'×',18,slate,1,'c');text(380,278,'=',18,slate,1,'c')
y=224
for j,n in enumerate([3,3,4,4]):
    h=94*n/14
    rect(401,y,154,h-1.4,sea if j%2==0 else pale)
    text(478,y+h/2+3,'C%d     %d × 256'%(j,n*14),9.8,ink,1,'c')
    y+=h
desc(345,'M = 14 × 14 = 196 个输出位置，K = 3 × 3 × 256 = 2304 项乘加，N = 256 个输出通道。每片 c 取 A 中连续 576 列和 B 中对应的 576 行，对输出块 b 产生一份部分和 P(b,c)。',limit=2)
desc(393,'每个输出块满足 Cb = P(b,0) + P(b,1) + P(b,2) + P(b,3)。归约片将自己的一份留在本地，另外三片各发一股流。每块三股，共 4 × 3 = 12 股。',limit=2)
sec(454,'02','按空间行分块，将每份部分和换算为包数')
grid(471,['输出块','输出行号','位置数','每源字节数','原始包数','仿真包数'],[79,89,75,104,85,83],
     [['C0','0 至 2','42','43,008','672','42'],['C1','3 至 5','42','43,008','672','42'],
      ['C2','6 至 9','56','57,344','896','56'],['C3','10 至 13','56','57,344','896','56']],23,9.7)
desc(610,'每个累加值按 4 B 计。以 C2 为例，每源 4 × 14 × 256 × 4 = 57,344 B，按每包 64 B 得 896 包。仿真统一将包数缩至 1/16，因此只发 56 包。',limit=2)
block(660,96,'每批 588 包，合计 2940 个 flit',
      '每个仿真包携带 64 B 数据和 8 B 头部，链路宽 16 B，向上取整需 5 个 flit。每批发 3 × (42 + 42 + 56 + 56) = 588 包。单个大块接收 3 × 56 × 5 = 840 个 flit。缩放改变了排队程度，不能将收齐时间乘 16 还原整层时延。')
footer('负载依据    generate.py / build_spec 与 timing_gem5_v2/runs/k8_F0/1230/scenario.json')
head(3,'网络与时延   /   问题 2、3','片内与片间链路如何分别建模？',
     '在 gem5 25.1.0.1 的 Garnet 3.0 中运行 Garnet_standalone。四片共享一张 4×4 Mesh，每个 2×2 区域代表一个 Chiplet。跨过区域边界时链路延迟由 1 周期增至 4 周期。')
sec(182,'01','拓扑、收发端口与流控参数')
def node(i):return (67+(i%4)*45+(i%4//2)*17,229+i//4*45+(i//4//2)*17)
for j in range(4):
    x,y=node(CHIPLETS[j][0])
    rect(x-23,y-26,91,91,sea if j in (0,3) else pale)
    text(x+22.5,y-13,'片 '+str(j),8.7,slate,1,'c')
for i in range(16):
    x,y=node(i)
    for d in (1,4):
        j=i+d
        if j>=16 or d==1 and j%4==0:continue
        X,Y=node(j)
        line(x,y,X,Y,teal if chip(i)==chip(j) else red,1.65 if chip(i)==chip(j) else 2.8)
for i in range(16):
    x,y=node(i)
    dot(x,y,10.3,ink);text(x,y+3.3,i,9,white,1,'c')
for x,col,v in [(43,teal,'片内 1 周期'),(157,red,'片间 4 周期')]:
    line(x,421,x+16,421,col,2.5);text(x+22,424,v,9,col,1)
for j,(h,s) in enumerate([
    ('时钟与端口','1 GHz，每周期 1000 tick。16 个路由器各接一个发送端和接收端，路由器延迟 1 周期。'),
    ('物理链路','内部有 48 条有向链路，32 条片内、16 条片间。均为 128 bit，每方向每周期最多通过 1 个 flit。'),
    ('缓冲与信用','数据使用虚拟网络 2。每个虚拟网络有 4 个虚拟通道，每个数据通道缓存 4 个 flit。信用沿原路返回。'),
    ('流量注入','每源请求间隔 P = 1 周期，无背景流。实际发送受串行化、信用与仲裁限制。')]):
    y=212+56*j
    text(275,y,h,10.4,teal,1)
    desc(y+17,s,275,280,9.45,14.5,ink,2)
note(454,'各片内部的左上、右上、左下、右下端口依次对应 C0 至 C3。例如在放置 1230 下，片 0 的 C0 从路由器 0 发往片 1 的路由器 2。')
sec(510,'02','从实测轨迹读出一跳的代价')
for i,(x,s,t) in enumerate([(53,'发包请求','0'),(142,'源接口','3'),(224,'路由器 0','5'),(316,'路由器 1','7'),(430,'路由器 2','12'),(535,'目的接口','14')]):
    if i:
        color=red if i==4 else teal if i==3 else slate
        arrow(last+9,563,x-9,563,color,1.6,5)
        text((last+x)/2,555,['','+3','+2','+2','+5','+2'][i],9.2,color,1,'c')
    dot(x,563,4,ink);text(x,539,s,9.3,ink,0,'c')
    text(x,583,t,10.5,ink,1,'c');last=x
desc(613,'图中为 F0 第一批请求中 PacketId 1 的头 flit。路由器 0 到 1 用 1 + 1 = 2 周期，路由器 1 到 2 用 1 + 4 = 5 周期。加上请求和接口开销 7 周期，第 14 周期到达。',limit=2)
block(664,96,'片间增加的是传播延迟，链路宽度和峰值吞吐保持一致',
      '数据链路和信用链路都按所在区域设为 1 或 4 周期。跨片时，信用返回也更晚，可能延长上游等待。该数值是仿真假设，未做真实封装标定。现有结果没有单独扫描片间延迟，无法量化仅改变该参数的净收益。')
footer('配置与轨迹    splitk.py、k8_F0/1230/config.ini、trace.log 中 PacketId=1、Id=0 的逐跳时间')
head(4,'时序预测算法   /   问题 1','如何从计算计划选出归约片？',
     '算法先估计每份部分和的就绪周期，再选择每块的归约片。它利用已知的分块大小和调度顺序，无需读取本批 gem5 的实测结果。以下沿用主实验的 F0 调度。')
sec(179,'01','由块大小和执行顺序生成就绪表')
desc(204,'设块 b 含 S 个位置，以 49 个位置耗时 32 周期为假设。预计块时长为 k × ceil(32S / 49)，先向上取整再乘倍率 k。主实验取 k = 8，四块耗时依次为 224、224、296、296 周期。',limit=2)
for i in range(4):
    x=99
    text(40,266+24*i,'片 '+str(i),10,ink,1)
    for j in range(4):
        b=(i+j)%4
        w=[224,224,296,296][b]*.436
        rect(x,251+24*i,w-1,20,cols[b])
        text(x+w/2,265+24*i,'C'+str(b),9.7,white,1,'c')
        x+=w
text(99,362,'0',8.8,slate,0,'c');text(99+.436*224,362,'224',8.8,teal,1,'c')
text(552,362,'1040 周期',8.8,slate,0,'r')
note(383,'图中为从计算启动算起的 F0。各片把时长累加到指定块，再统一减去最早完成的 224 周期。例如片 1 最后算 C0，其预计就绪时刻为 1040 − 224 = 816。')
desc(430,'正向 Fr 令片 c 从编号 (c + r) mod 4 的块开始循环。反向 Rr 将整条顺序倒置。r 取 0 至 3，得到八种调度。就绪时刻由受控计划生成，未对实际加速器做计时标定。',limit=2)
sec(492,'02','用两份大块的接收时间设定经验门槛')
desc(520,'R(b,c) 为块 b 在片 c 上的预计就绪周期。每行最大值减最小值得到跨度 Δb。大块的两份早到数据需 2 × 56 × 5 = 560 周期连续接收。若第三份迟迟未到，端口可能空闲。',limit=2)
rect(40,565,202,57,pale);rect(252,565,303,57,sea)
text(141,586,'C2、C3 跨度都 ≤ 560',10.4,slate,1,'c');text(141,608,'沿用固定放置 2301',10.5,ink,1,'c')
text(403.5,586,'至少一个大块跨度 > 560',10.4,teal,1,'c')
text(403.5,608,'枚举 4! = 24 种一一分配',10.5,ink,1,'c')
sec(658,'03','选择本地就绪时刻之和最大的放置')
text(40,688,'评分  J(p) = R(0,p0) + R(1,p1) + R(2,p2) + R(3,p3)',12.1,teal,1)
desc(713,'p 的第 b 位表示块 b 的归约片。最大化 J 可让较晚完成的部分和尽量留在本地。若同分，依次选择 XY 最大有向链路包数较小、链路包数平方和较小、编号较小的放置。J 只用于排序，无法直接给出批次收齐时间。',limit=3)
footer('算法依据    generate.py / build_spec 与 timing_policy.py / scenario、choose_timing、choose_last')
head(5,'预测验证与误差   /   问题 1、2','一次决策如何在 Garnet 中得到验证？',
     '在 F0 调度中，C2 与 C3 的就绪跨度都为 816 − 72 = 744 周期，超过 560 周期。下面从预计就绪表选位置，再用真实到达记录计算批次时间。')
sec(177,'01','四个最晚就绪位置互不重复，选出 1230')
y=195;ww=[85,80,80,80,80,110];hh=23
for i,row in enumerate([['块','片 0','片 1','片 2','片 3','就绪跨度']]+[['C'+str(j)]+list(rr)+[max(rr)-min(rr)] for j,rr in enumerate(R)]):
    x=40
    for j,(s,w) in enumerate(zip(row,ww)):
        marked=(i and j in range(1,5) and s==816)
        rect(x,y,w,hh,ink if not i else teal if marked else pale if i%2 else white)
        text(x+w/2,y+15,s,10,white if marked or not i else ink,marked or not i,'c')
        x+=w
    y+=hh
line(40,y,555,y)
desc(336,'绿色标记各块最晚就绪的片。1230 的得分为 4 × 816 = 3264。固定 2301 的得分为 592 + 520 + 520 + 592 = 2224。两者都转发 7840 个 flit-hop，其中跨片 3920 个。',limit=2)
sec(396,'02','用最晚到达与本地就绪时间计算收齐周期')
text(40,421,'T = max(最后一个远端尾 flit 到达时刻，最晚本地就绪时刻) − 最早就绪时刻',10.6,teal,1,width=515)
for i,(p,remote,local,color) in enumerate([('2301',1194,592,slate),('1230',1076,816,teal)]):
    y=440+i*34
    text(40,y+14,p,10.6,ink,1)
    rect(96,y,.33*remote,19,color)
    X=96+.33*local
    line(X,y-2,X,y+21,gold,3.2)
    text(X-8,y+13,'本地 '+str(local),9.1,white,1,'r')
    text(96+.33*remote+8,y+14,str(remote),10.5,color,1)
note(518,'最早就绪为 0。2301 最晚收到 C2，1230 最晚收到 C3。后者节省 118 周期，约 9.88%。两者总跳数相等，逐条链路的累计流量仍可不同。')
sec(572,'03','逐 flit 模型只做独立校验')
desc(597,'独立模型把包拆成 5 个 flit，逐周期更新虚拟通道队列和可用信用。输入端轮转提出请求，输出端轮转授予端口。下游取出 flit 后返回信用，尾 flit 释放通道。选择放置时不调用该模型。',limit=3)
note(653,'首批 184 份 XY 轨迹中，模型与实测的 540,960 个 flit 到达时刻逐项一致。该验证限于相同的确定性网络和输入，无法证明真实计算就绪时间也能准确预测。')
block(697,78,'若轮转起点猜错，XY 下的收益何时消失？',
      '已知方向，设起点错误概率为 q，错时其余三种等概率。实测加权均值为 1087.25 × (1 − q) + 1266.83 × q。与固定 2301 的 1196.75 周期相等时，q 约为 60.97%。')
footer('数据依据    k8_F0 下的 scheduled_summary.json、flit_model.py、audit_final/audit.json 与 thresholds.csv')
c.save()
p=ROOT/('tmp/pdfs/four_chiplet_note/draft.pdf' if '--preview' in sys.argv else 'output/pdf/four_chiplet_model_and_prediction.pdf')
p.parent.mkdir(parents=True,exist_ok=True)
doc=B.getvalue()
if '--preview' in sys.argv:p.write_bytes(doc)
elif p.exists():
    if p.read_bytes()!=doc:raise FileExistsError(p)
else:
    with p.open('xb') as f:f.write(doc)
print(p)
