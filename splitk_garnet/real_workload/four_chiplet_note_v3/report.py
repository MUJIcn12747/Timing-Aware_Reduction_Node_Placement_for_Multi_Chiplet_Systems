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
sys.path.insert(0,str(ROOT/'four_chiplet_note_v2'))
from example import inspect as inspect_plan, measured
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
c.setTitle('四片 Split-K 归约放置 | 时序算法、实验设置、链路时延与卷积分块')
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
    text(40,y,n,11,teal,1);text(70,y,s,14,ink,1,width=485)
def head(i,topic,title,summary):
    global page
    page=i
    section=(1,1,1,2,3,4)[i-1]
    key='p'+str(i)
    c.bookmarkPage(key)
    if i not in (2,3):
        c.addOutlineEntry('第'+'一二三四'[section-1]+'部分  '+title,key,level=0,closed=False)
    else:
        c.addOutlineEntry(title,key,level=1)
    rect(40,30,19,4,teal)
    text(40,54,'现代 SoC 芯片架构设计    /    四片 Split-K 归约放置',9,teal,1)
    text(555,54,'第'+'一二三四'[section-1]+'部分    /    '+topic,9,teal,1,'r')
    text(40,99,title,23,ink,1,width=515)
    desc(127,summary,z=11.1,lh=19,col=slate,limit=2)
def footer(src):
    line(40,790,555,790);text(40,809,src,8.3,slate,width=458)
    text(555,810,'0%d  /  06'%page,9.5,teal,1,'r')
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
cols=[teal,blue,'#7A5790',red]
plan=inspect_plan(r,r)
slower=inspect_plan(scenario('F0',6),scenario('F0',6))
wrong=inspect_plan(scenario('F1',8),r)
assert (plan['max_large_span'],slower['max_large_span'],wrong['chosen'])==(744,558,'0123')
assert [measured(p) for p in ['1230','2301','0123']]==[1076,1194,1294]
assert [(f['src'],f['dst'],f['start']) for f in plan['flows'] if f['block']==0]==[(0,2,0),(8,2,592),(10,2,296)]
head(1,'时序预测算法    1 / 3','时序预测算法的输入、输出是什么，如何实现？',
     '四片分别为 C0 至 C3 计算部分和。每批调用一次 choose_timing，输入 16 份部分和的预计就绪周期和各块包数，输出每块的归约片编号。目标是让晚完成的数据尽量留在本地。')
sec(183,'01','先将计算计划换算成就绪周期')
desc(210,'生成就绪表需要块的空间位置数 S、执行顺序、倍率 k 和各片预计启动偏移。以 49 个位置耗时 32 周期为假设，每块耗时为 k × ceil(32S / 49)。本例 k = 8，四片的启动偏移均为 0。',limit=2)
for i in range(4):
    x=99
    text(40,268+24*i,'片 '+str(i),10,ink,1)
    for j in range(4):
        b=(i+j)%4
        duration=(224,224,296,296)[b]
        w=duration*.436
        rect(x,253+24*i,w-1,20,cols[b])
        text(x+w/2,267+24*i,f'C{b}   ·   {duration}',9.5,white,1,'c')
        x+=w
text(99,366,'0',8.8,slate,0,'c');text(99+.436*224,366,'224',8.8,teal,1,'c')
text(552,366,'1040 周期',8.8,slate,0,'r')
note(389,'图为 F0。正向 Fr 中，片 c 从编号 (c + r) mod 4 的块开始循环。反向 Rr 将整条顺序倒置。r 取 0 至 3，共八种调度。色块内数字为计算时长，单位为周期。')
desc(437,'每片按顺序累加计算时长，统一减去最早完成时刻，再加该片启动偏移。以片 1 的 C0 为例，它排在最后，预计就绪周期 R(0,1) = 224 + 296 + 296 + 224 − 224 = 816。',limit=2)
sec(497,'02','放置函数只从计划中读取两类数据')
for j,(h,s) in enumerate([
 ('就绪矩阵 R','4 行对应 C0 至 C3，4 列对应片 0 至 3。R(b,c) 是块 b 在片 c 上的预计就绪周期，来自字段 start_by_chiplet。下一页给出完整矩阵。'),
 ('包数向量 Q','每块读取 count，得到 [42, 42, 56, 56]。每个数表示该块一份远端部分和的包数。算法据此找到大块并确定切换门槛。')]):
    y=525+54*j
    text(40,y,h,10.5,teal,1);desc(y,s,131,424,10.2,16.9,ink,2)
    line(40,y+31,555,y+31)
note(632,'此外，程序预设每包 5 个 flit、固定方案 2301 和按 XY 路由预计算的链路评分。选址时不读取实际到达时间、实时队列长度或 gem5 统计结果。')
block(686,86,'输出是四位放置码 p，每片恰好归约一个块',
      '例如，返回字符串 1230 表示 C0 交给片 1，C1 交给片 2，C2 交给片 3，C3 交给片 0。放置函数只返回这个排列。Garnet 决定各包的路径，仿真结束后再统计收齐时间。')
footer('输入与输出    timing_policy.py / scenario、choose_timing 与 traffic.py / foreground_ready_times')
head(2,'时序预测算法    2 / 3','放置决策的实现与评分示例',
     '晚完成的部分和若仍要跨片发送，可能拖延整批收齐。算法先判断时间差是否足够大，再决定是否调整归约片。下表是 F0 的输入矩阵，绿色标出每行最晚的片。')
y=170;ww=[76,69,69,69,69,82,81];hh=23
for i,row in enumerate([['输出块','片 0','片 1','片 2','片 3','跨度 Δ','每源包数']]+[['C'+str(j)]+list(rr)+[max(rr)-min(rr),plan['packets'][j]] for j,rr in enumerate(R)]):
    x=40
    for j,(s,w) in enumerate(zip(row,ww)):
        marked=(i and j in range(1,5) and s==816)
        rect(x,y,w,hh,ink if not i else teal if marked else pale if i%2 else white)
        text(x+w/2,y+15,s,10,white if marked or not i else ink,marked or not i,'c')
        x+=w
    y+=hh
line(40,y,555,y)
sec(318,'03','只检查包数最多的块，判断是否切换')
desc(345,'每行最大值减最小值得到跨度 Δ。C2 和 C3 每份各有 56 包，接收端连续接收两份至少需要 2 × 56 × 5 = 560 周期。若第三份迟迟未到，接收端可能空闲。因此取 560 为经验门槛。',limit=2)
rect(40,390,247,58,pale);rect(297,390,258,58,sea)
text(163.5,410,'大块的最大跨度 ≤ 560',10.3,slate,1,'c')
text(163.5,432,'k = 6 时为 558，直接返回 2301',10,ink,1,'c')
text(426,410,'大块的最大跨度 > 560',10.3,teal,1,'c')
text(426,432,'k = 8 时为 816 − 72 = 744，继续选址',10,ink,1,'c')
sec(481,'04','对全部 24 种合法排列评分')
text(40,508,'J(p) = R(0,p0) + R(1,p1) + R(2,p2) + R(3,p3)',12,teal,1)
desc(533,'p 的第 b 位指定块 b 的归约片。最大化四份本地数据的预计就绪时刻之和，可以优先让晚完成的数据留在本地。即使多行最晚的位置在同一片，枚举排列也能保证一片只归约一块。',limit=2)
rect(40,578,515,102,pale)
text(54,597,'与代码等价的伪代码',9.7,teal,1)
for i,s in enumerate(['若大块的最大跨度 ≤ 2 × 5 × max(Q)，返回 2301',
    '对片号 0、1、2、3 的每个排列 p，计算 J(p)',
    '按 (−J(p)，最大链路包数，链路包数平方和，放置码) 依次升序比较',
    '返回排在第一位的放置码 p']):
    text(54,616+i*17,str(i+1),9.5,slate,1);text(76,616+i*17,s,10,ink,0,width=460)
desc(704,'本例各行最晚的片依次为 1、2、3、0。1230 得 4 × 816 = 3264 分，达到四行最大值之和。2301 得 592 + 520 + 520 + 592 = 2224 分。两者的 XY 链路评分相同。',limit=2)
text(40,756,'J 仅用于排列候选方案。1230 的得分为 3264，Garnet 实测收齐时间为 1076 周期。',10.4,teal,1,width=515)
footer('实现依据    timing_policy.py / choose_timing、choose_last、volume_table 与 strategy.py / volume_score')
head(3,'时序预测算法    3 / 3','从放置码生成发包任务并验证预测',
     '放置码确定每块的目的片。仿真再用实际就绪时间安排发包请求。将两份输入分开，就能保持实际计算计划不变，单独观察选错归约位置的代价。')
sec(181,'05','以 1230 的第一位为例，C0 归约到片 1')
desc(207,'四片的 C0 端口依次连接路由器 0、2、8、10，见第 5 页拓扑图。片 1 的部分和留在本地，另三片按实际 F0 调度发往片 1 的路由器 2。',limit=2)
grid(249,['来源','路由器起点至终点','实际就绪周期','请求周期范围','包数'],
     [80,140,105,110,80],[['片 0','0 → 2','0','0 至 41','42'],['片 1','2，本地保留','816','无需发包','0'],
      ['片 2','8 → 2','592','592 至 633','42'],['片 3','10 → 2','296','296 至 337','42']],22.5,9.7)
note(385,'第 i 包的请求周期为实际就绪周期 + i × P，i 从 0 开始，P = 1。四块合计 12 股远端流、588 包。实际注入受信用和仲裁限制，发包请求周期与抵达周期分别记录。')
sec(435,'06','同一实际调度下，比较三种选择的 XY 实测时间')
text(40,461,'T = max(最后一个远端尾 flit 到达时刻，最晚本地就绪时刻) − 最早就绪时刻',10.5,teal,1,width=515)
for i,(label,code,local,color) in enumerate([('准确预测 F0','1230',816,teal),('固定放置','2301',592,slate),('误判为 F1','0123',72,red)]):
    y=477+i*28
    t=measured(code)
    text(40,y+14,label,9.8,ink,1);text(116,y+14,code,9.8,ink,1)
    rect(157,y,.26*t,18,color)
    text(157+.26*t+8,y+13,str(t)+' 周期',9.4,color,1)
desc(584,'预测准确时，片 1 在第 816 周期就绪的 C0 留在本地。若误判为 F1，片 1 从第 816 周期起才请求远传 C0。四块归约位置同时变化，整批从 1076 增至 1294 周期，晚了 218 周期。',limit=2)
note(630,'逐 flit 模型独立模拟缓冲、信用返回和轮转仲裁，不参与放置评分。首批 184 份 XY 轨迹中，540,960 个 flit 到达时刻与模型逐项一致。该结果只验证给定就绪表后的网络时序。')
block(687,86,'八种调度等权时，起点误判率达到多少会抵消收益？',
      '方向已知，设起点错误概率为 q，错时其余三种等概率。按实测结果加权，平均周期为 1087.25 × (1 − q) + 1266.83 × q。令其等于固定 2301 的 1196.75 周期，得到 q 约为 60.97%。这一交点取决于上述误差分布。')
footer('数据依据    traffic.py / source_schedules、splitk.py、k8_F0 各放置的 scheduled_summary.json 与 thresholds.csv')
head(4,'Model & Setup','实验采用什么模型，如何设置仿真环境？',
     '实验用 ResNet-50 单层卷积形状生成通信流量，在 gem5 25.1.0.1 的 Garnet 3.0 中运行 Garnet_standalone。计算时间由计划给定，仿真只测部分和收齐阶段。')
sec(182,'01','计划决定放置，实际发包决定收齐时间')
for x,t,s1,s2 in [(40,'负载生成','卷积形状与分块','四片的计算顺序'),(176,'预测与决策','预计就绪表','归约片排列 p'),(312,'Garnet 仿真','实际就绪表','12 股远端流'),(448,'统计与核验','尾 flit 到达时刻','本地部分和就绪')]:
    rect(x,204,107,78,sea if x==176 else pale)
    text(x+53.5,224,t,10.7,teal if x==176 else ink,1,'c')
    text(x+53.5,247,s1,9.4,slate,0,'c')
    text(x+53.5,265,s2,9.4,slate,0,'c')
    if x!=448:arrow(x+112,243,x+131,243,teal,1.7,6)
desc(308,'四片共用 4×4 Mesh，时钟 1 GHz。每个虚拟网络有 4 个虚拟通道，每个数据通道深度为 4 个 flit。每批 588 包，每包 5 个 flit，每源请求间隔 1 周期，无背景流。',limit=2)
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
note(688,'收益率 = 1 − 时序平均周期 / 对照平均周期。XY 先横后纵，TABLE 从等权最短下一跳中随机选择。表中两种路由均采用 k = 8 且预测准确的八种调度，收益在同一路由内计算。')
desc(738,'测量范围从最早一份部分和就绪，到全部远端包抵达且本地部分和就绪。未计入求和、结果再分发或策略计算开销，表内收益只代表通信收齐阶段。',limit=2)
footer('数据依据    multipath_v1/comparison_v2/paired.csv、thresholds.csv 与 timing_fixed_v2/rank_bounds.csv')
head(5,'链路延迟  Latency','如何区分 Chiplet 片内与片间的链路延迟？',
     '每个 2×2 路由器区域代表一个 Chiplet。配置程序逐条检查链路两端的归属。同片设为 1 周期，跨片设为 4 周期，数据与信用返回链路采用相同设置。')
sec(182,'01','从拓扑边界识别片内链路和跨片链路')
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
      '跨片每跳多用 3 周期，信用返回也更晚。若发送端用尽下游缓冲位，就要等到信用返回才能继续发送。该数值是仿真假设，未做真实封装标定。现有结果没有单独扫描片间延迟，无法量化仅改变该参数的净收益。')
footer('配置与轨迹    splitk.py、k8_F0/1230/config.ini、trace.log 中 PacketId=1、Id=0 的逐跳时间')
head(6,'分块映射  Tiling','ResNet-50 如何分块并映射到四个 Chiplet？',
     '选取 conv4_x 中一层步长为 1 的 3×3 卷积。批大小为 1，输入和输出各含 256 通道、14×14 个空间位置。先沿 K 分配计算，再沿输出行划分归约任务。')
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

c.save()
p=ROOT/('tmp/pdfs/four_chiplet_note_v3/draft.pdf' if '--preview' in sys.argv else 'output/pdf/four_chiplet_model_and_prediction_v3.pdf')
p.parent.mkdir(parents=True,exist_ok=True)
doc=B.getvalue()
if '--preview' in sys.argv:p.write_bytes(doc)
elif p.exists():
    if p.read_bytes()!=doc:raise FileExistsError(p)
else:
    with p.open('xb') as f:f.write(doc)
print(p)
