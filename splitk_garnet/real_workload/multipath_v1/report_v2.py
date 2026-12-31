"""Build the Chinese research note and its vector figures from comparison_v2."""
import subprocess, tempfile, io, re, sys
from pathlib import Path
from reportlab.pdfgen.canvas import Canvas
from reportlab.lib.colors import HexColor
from reportlab.pdfbase import pdfmetrics as fm
from reportlab.pdfbase.ttfonts import TTFont
from compare_stages import read, OUT, REAL, HERE, root, csvrows, gain, scenario, foreground_ready_times
from audit_run import immutable_write_text
for f,file in [('regular','msyh'),('heavy','msyhbd')]:
    fm.registerFont(TTFont(f,'/mnt/c/Windows/Fonts/'+file+'.ttc',subfontIndex=0))
def table(name):
    return csvrows(OUT/(name+'.csv'))
def must(test):
    if not test:
        raise ValueError('Results differ from the checked report. Review text before publishing.')
checks=read(OUT/'checks.json')
P={(r['stage'],r['routing']):r for r in table('policies')}
E={(r['route'],r['baseline']):r for r in table('thresholds')}
schedules=table('table_optima')
errors=table('misclassification')
ni=table('f0_receivers')
must(checks['total']==392 and checks['distinct']==372 and checks['table_rerun_hash_matches']==20)
must(checks['best_table_fixed']==['1230'] and checks['main_choices_optimal']==8)
must(all(a['winners']==a['chosen'] for a in schedules))
must([float(P[k,'table']['timing']) for k in ['main','vc2','vc8','fixed2','fixed8']]==[996.375,1351.125,953.75,1185.5,958.0])
must(float(E['table','volume']['wrong'])==1229.875 and float(E['table','best_fixed']['mean_baseline'])==1164.5)
must([(int(v['first']),int(v['last']),int(v['idle'])) for v in (ni[3],ni[6])]==[(382,1293,72),(86,979,54)])
must([r['packets'] for r in csvrows(root('main')/'F0/1230/table/rep_00/route_counts.csv') if r['source']=='3' and r['destination']=='9']==['13','5','7','7','5','5'])
ink='#142D43'; blue='#3268AC'; teal='#007D71'; rust='#BD512B'; gray='#486073'; rule='#C8D6DE'; paper='#F0F5F8'; mint='#E0F4EE'; white='#FFFFFF'
W,H=600,840
buf=io.BytesIO()
c=Canvas(buf,pagesize=(W,H),invariant=1,pageCompression=1)
title='多路径路由下的 Split-K 归约放置'
c.setTitle(title);c.setAuthor('SoC 课程项目')
md=['# '+title,'']; crops=[]
def box(x,y,w,h,col):
    c.setFillColor(HexColor(col));c.rect(x,H-y-h,w,h,stroke=0,fill=1)
def line(x,y,a,b,col=rule,w=1):
    c.setStrokeColor(HexColor(col));c.setLineWidth(w);c.line(x,H-y,a,H-b)
def dot(x,y,r,col):
    c.setFillColor(HexColor(col));c.circle(x,H-y,r,fill=1,stroke=0)
def txt(x,y,s,fs=10,col=ink,b=False,align='left',width=None):
    s=str(s);font='heavy' if b else 'regular'
    w=fm.stringWidth(s,font,fs)
    if width and w>width+.01: raise ValueError((s,w,width))
    c.setFont(font,fs);c.setFillColor(HexColor(col))
    u=x-w*{'left':0,'mid':.5,'right':1}[align]
    if u<18 or u+w>582:raise ValueError((s,u,u+w))
    c.drawString(u,H-y,s)
def para(y,s,fs=11,space=18,x=44,width=512,col=ink,asmd=True,b=False):
    if asmd:md.extend([s,''])
    row=''
    for part in re.findall(r'[a-zA-Z0-9_\.\-/%+×,]+|.',s):
        if row and fm.stringWidth(row+part,'heavy' if b else 'regular',fs)>width and part not in '，。；、）”！？':
            txt(x,y,row,fs,col,b);y+=space;row=''
        row=(row+part).lstrip()
    txt(x,y,row,fs,col,b)
    return y
def begin(page,tag,headline,deck):
    global num
    num=page
    txt(44,38,'现代 SoC 芯片架构设计    /    FINAL PROJECT',9,teal,True)
    txt(556,38,tag,9,gray,True,'right')
    line(44,50,556,50,ink,1.2)
    txt(44,89,headline,22,ink,True,width=512)
    md.extend(['## '+str(page)+'　'+headline,''])
    y=para(117,deck,11.2,18,col=gray)
    if y>137:raise ValueError(deck)
def end(source):
    line(44,783,556,783)
    txt(44,802,source,8.4,gray,width=473)
    txt(556,802,'%02d / 06'%num,9,teal,True,'right')
    md.extend(['数据来源　'+source,''])
    c.showPage()
def h(y,s):
    txt(44,y,s,13,ink,True)
    md.extend(['### '+s,''])
def note(y,s,ht=65):
    box(44,y,512,ht,mint);box(44,y,3,ht,teal)
    bottom=para(y+21,s,10.6,16.5,57,482,teal,b=True)
    if bottom>y+ht-7:raise ValueError(s)
def tab(y,cols,rs,widths,em=(),dy=25,fs=10):
    assert sum(widths)==512
    md.extend(['| '+' | '.join(cols)+' |','| '+' | '.join(['---']*len(cols))+' |'])
    for i,row in enumerate([cols]+rs):
        if i:md.append('| '+' | '.join(map(str,row))+' |')
        box(44,y,512,dy,ink if not i else (paper if i%2==1 else white))
        x=44
        for j,(w,s) in enumerate(zip(widths,row)):
            txt(x+w/2,y+dy/2+fs*.36,s,fs,white if not i else teal if j in em else ink,not i or j in em,'mid',w-5)
            x+=w
        y+=dy
    line(44,y,556,y);md.append('')
    return y
def fig(name,top,bot,caption):
    crops.append((num,top,bot,name))
    md.extend([f'![{caption}](figures/{name}.png)','',caption,''])
    txt(44,bot+12,caption,9,gray,width=512)
def pct(v):return f'{float(v):.2f}%'
def fmt(v):return f'{float(v):.3f}'.rstrip('0').rstrip('.')
def dotkey(x,y,color,s):
    dot(x,y-3,3.4,color);txt(x+9,y,s,9.5,color,True)

begin(1,'研究结论    /    ResNet-50',title,
      '同样一批部分和，按预计就绪时间选择归约位置能节省多少时间？在 4 个虚拟通道的多路径配置下，8 种调度平均缩短 15.85%，相对事后选出的最佳固定放置仍缩短 14.44%。')
h(175,'把选放置的收益和换路由的收益分开')
dotkey(74,205,gray,'总量 0123');dotkey(230,205,blue,'固定 2301');dotkey(385,205,teal,'时序放置')
for t in (0,300,600,900,1200):
    x=110+t*.314;line(x,219,x,385,rule,.6);txt(x,400,t,9,gray,False,'mid')
txt(555,400,'周期',9,gray,False,'right')
for i,rt in enumerate(['xy','table']):
    yy=227+89*i;txt(44,yy+34,rt.upper(),12,ink,True)
    for j,(key,color) in enumerate([('volume',gray),('ref',blue),('timing',teal)]):
        v=float(P['main',rt][key]);y=yy+j*23
        box(110,y,v*.314,15,color);txt(116+v*.314,y+11,fmt(v),9.3,color,True)
fig('means',189,409,'图 1   八种调度等权平均，越短越快。两种路由的时序策略逐调度选择相同放置。')
tab(442,['路由','总量均值','时序均值','平均缩短','胜 / 平 / 负'],
    [[rt.upper(),fmt(P['main',rt]['volume']),fmt(P['main',rt]['timing']),pct(P['main',rt]['gain_vs_volume']),
      P['main',rt]['wtl_volume'].replace('/',' / ')] for rt in ('xy','table')],[83,112,108,102,107],(3,),27)
para(555,'固定路由后比较放置。XY 下每批平均节省 128.5 周期，多路径 TABLE 下节省 187.625 周期。两组各有两次平局，因为 F1 和 R0 的时序策略恰好也选 0123。')
para(616,'固定时序放置后比较路由。由 XY 改为 TABLE，均值从 1087.25 降到 996.375 周期，另外缩短 8.36%。这组比较只更换路由，不能与 15.85% 直接相加。')
para(663,'把每种放置固定用于全部 8 个调度，在 TABLE 下取平均周期最小者，得到 1230，均值为 1164.5 周期。相对它，时序放置平均节省 168.125 周期，即 14.44%。',10.6,16)
note(704,'从首份部分和就绪计时，到最后一个远端包的尾 flit 到达为止。收益 = 100% × (基线平均周期 − 时序平均周期) / 基线平均周期。',57)
end('comparison_v2/policies.csv、paired.csv、table_fixed.csv  |  主实验 40 项，另有 TABLE 全枚举')

begin(2,'方法    /    工作负载与路由','同一批数据如何走过 4 个 chiplet',
      '从 ResNet-50 的 conv4_x 取一层 3×3 卷积，按张量形状合成通信。实验只在 gem5 中运行网络，计算就绪时刻由受控调度生成，未执行整网推理。')
h(170,'从卷积形状得到 588 个数据包')
para(195,'输出为 14×14×256。把 K = 3×3×256 = 2304 等分给 4 片，每片负责 576 项。输出按高度切成 3、3、4、4 行的 C0 至 C3。每块有 4 份 FP32 部分和，归约片留 1 份，其余 3 份跨片。')
tab(256,['输出块','每片字节数','每片原始包','缩放后每源包','每块远端 flit'],
    [['C0、C1','43,008','672','42','630'],['C2、C3','57,344','896','56','840']],
    [91,110,100,109,102],(3,),24)
para(354,'以 C0 为例，3×14×256×4 = 43,008 B，按 64 B 切成 672 包，再按 1/16 缩放为 42 包。每包 64 B 数据加 8 B 包头，在 16 B 链路上占 5 个 flit。全批 3×(42+42+56+56) = 588 包，共 2,940 个 flit。')
h(430,'XY 固定先水平后垂直，TABLE 逐跳选择最短方向')
for i in range(4):
    box(52+(i%2)*97,455+(i//2)*97,87,87,mint if i in (0,3) else paper)
def node(n):
    return 74+(n%4)*47+(n%4//2)*3,476+(n//4)*47+(n//8)*3
for n in range(16):
    for step in (1,4):
        if (step==1 and n%4==3) or n+step>=16:continue
        line(*node(n),*node(n+step),'#B0C6CE',1.3)
for path,col in [([3,2,1,5,9],blue),([3,7,11,10,9],rust)]:
    for a,b in zip(path,path[1:]):
        line(*node(a),*node(b),col,3.5)
for n in range(16):
    x,y=node(n);dot(x,y,10,ink if n in (3,9) else white)
    txt(x,y+3.2,n,9,white if n in (3,9) else ink,True,'mid')
dotkey(262,471,blue,'3 → 2 → 1 → 5 → 9');dotkey(262,494,rust,'3 → 7 → 11 → 10 → 9')
para(523,'每个 2×2 区域是一片，按左上、右上、左下、右下编号。路由器 1 周期，片内链路 1 周期，跨片 4 周期。TABLE 的 48 条有向链路同权，遇到两个可选方向时等概率选其一。',10.2,16,255,299,ink,False)
para(603,'F0 / 1230 中，从 3 发往 9 的 42 包走了 6 条路径，包数依次为 13、5、7、7、5、5。图中蓝线分到 13 包，橙线分到 5 包。',10.2,16,255,299,ink,False)
fig('mesh',446,650,'图 2   TABLE 的两条实际路径。每批 12 对源目中，4 对可分流，8 对只沿一条路径。')
note(690,'总量控制到哪一级？每批实测均为 7,840 flit-hop，其中 3,920 跨片。固定放置的 XY 只改调度时，各边总量不变。TABLE 的实际选路会改变各边包数，跨放置也只保证全网总量相同。',73)
end('scenario.json、config.ini、route_counts.csv、summary.json  |  图中示例取自主实验 F0 / 1230 / TABLE')

begin(3,'算法    /    F0 示例','时序策略为什么把 C0 留在编号为 1 的片上',
      '放置码按 C0 至 C3 顺序写入归约片编号。每片只负责一个块，共有 4! = 24 种放置。策略在发包前使用计划就绪时刻，不读取 gem5 的完成时间。')
h(167,'先明确各策略能看到什么')
para(193,'轮转始终用 0123。总量策略对 24 个候选计算每条有向边的包数，先最小化峰值，再最小化各边包数平方和，最后按编号决定。XY 有 16 个同分候选，按编号选 0123。')
para(255,'TABLE 按每一跳的选择概率累加期望包数。最低峰值 84 包有 3 个候选，平方和最小的 0123 得分为 90,503。固定 2301 来自早期 XY 标定，本轮单列作参照。')
h(318,'用 F0 的就绪矩阵决定哪些部分和留在本地')
para(344,'每片从不同输出块起步，F 为正序，R 为反序，数字 0 至 3 表示起点轮换。块耗时按面积设为 8 × 向上取整(高度 × 14 × 32 / 49)，得到 224、224、296、296 周期。累加后减去全局最早就绪时刻。')
R=foreground_ready_times(scenario('F0',8))
for j,label in enumerate(('块','片 0','片 1','片 2','片 3')):
    txt(65+j*55,411,label,9.6,gray,True,'mid')
for i,row in enumerate(R):
    y=420+i*28
    txt(65,y+17,'C'+str(i),10,ink,True,'mid')
    for j,x in enumerate(row):
        active=x==max(row)
        box(95+55*j,y,51,24,teal if active else paper)
        txt(120+55*j,y+16,x,10,white if active else ink,active,'mid')
para(423,'取最大块的就绪跨度。C2 和 C3 都是 816 − 72 = 744 周期。两股远端流占用接收端 2 × 56 × 5 = 560 周期。',10.4,16,331,223,ink,False)
para(495,'744 > 560，启用时序选择。深色格对应四个最晚的本地部分和，正好分属不同片。',10.4,16,331,223,teal,False,True)
fig('ready',394,544,'图 3   F0 计划就绪周期。每行选一个格，每列也只能选一次，得到放置 1230。')
para(590,'跨度超过阈值时，在 24 种放置中最大化本地就绪时刻之和 S(p) = Σ R[b, p(b)]。F0 的 1230 得到 4 × 816 = 3264，0123 只有 144。把晚完成的部分和留在本地，较早完成的部分和可以提前进入网络。')
para(656,'若 S 并列，依次比较总量得分和编号。换成 TABLE 期望总量破并列，八次选择都没有改变。跨度不超过 560 则回退 2301，本次八组均未触发回退。')
note(709,'560 周期来自接收端每周期接收 1 个 flit 的服务能力。该规则用于筛选放置，未逐周期预测拥塞，也不能保证任意调度都最优。',58)
end('generate.py、timing_policy.py、multipath_v1/common.py、comparison_v2/table_fixed.csv')

begin(4,'证据    /    实测与枚举','最忙链路多传了 40 个 flit，整批仍快了 314 周期',
      'F0 的 TABLE 路由下，总量放置 0123 的最忙链路累计 445 个 flit，时序放置 1230 为 485 个。决定整批完成时间的是最后收齐的输出块。')
h(168,'跟踪每个接收端从首个 flit 到最后一个 flit 的时间')
dotkey(69,197,blue,'0123 总量');dotkey(216,197,teal,'1230 时序');txt(550,197,'横轴为周期',9,gray,False,'right')
def xx(t):return 92+t*.319
for x in (0,250,500,750,1000,1250):
    line(xx(x),210,xx(x),363,rule,.65);txt(xx(x),378,x,9,gray,False,'mid')
for b in range(4):
    y=221+38*b;txt(48,y+9,'C'+str(b),10,ink,True)
    for j,col in enumerate((blue,teal)):
        f=ni[b+4*j];a,z=map(int,(f['first'],f['last']));v=y+13*j
        line(xx(a),v,xx(z),v,col,3.6);dot(xx(a),v,2.4,col);dot(xx(z),v,3.3,col)
        txt(xx(z)+7,v+3,z,9.3,col,True)
fig('recv',185,384,'图 4   线段表示首末接收时刻之间的跨度，包含空闲周期。终点标注该块的收齐时间。')
para(424,'0123 最后收齐的是 C3，首个 flit 在 382 周期到达，收到 840 个 flit，中间空闲 72 周期，最后到达为 382 + 840 − 1 + 72 = 1293。1230 的关键块变成 C2，终点为 86 + 840 − 1 + 54 = 979。')
para(484,'两个关键接收端各收到 840 个 flit。时序放置让首个 flit 提前 296 周期到达，接收区间内的空闲时间又少了 18 周期，合计节省 314 周期。',10.6,16)
h(534,'逐调度枚举 24 个候选，检验时序策略是否漏掉更快的放置')
tab(550,['调度','时序选择','总量周期','时序周期','枚举最小','次低周期','差距'],
    [[a['order'],a['chosen'],fmt(a['volume']),fmt(a['timing']),fmt(a['minimum']),fmt(a['runner_up']),fmt(a['gap'])] for a in schedules],
    [50,82,82,82,78,78,60],(1,3,6),20,9.5)
para(752,'差距为时序周期减枚举最小值。全部 8 组差距为零，且各自只有 1 个最优放置。',10,15,col=teal,b=True)
end('comparison_v2/f0_receivers.csv、table_optima.csv  |  4 VC，TABLE，8 × 24 = 192 项实测')

begin(5,'鲁棒性    /    起点误判','误判率达到多少时，时序收益会消失',
      '把任务顺序的方向视为已知，8 种计划等权。以概率 q 选错轮转起点，出错后等概率偏移 1、2 或 3 位。按计划选放置，在实际调度下查找对应的 gem5 周期。')
h(166,'用同一批实测结果计算不同误判率下的期望收益')
tab(181,['路由','正确','偏移 1 位','偏移 2 位','偏移 3 位','错时均值'],
    [[rt.upper()]+[fmt(r['cycles']) for r in table('shifts') if r['route']==rt]+[f"{float(E[rt,'volume']['wrong']):.3f}"] for rt in ('xy','table')],
    [77,86,85,85,85,94],(1,5),24,9.6)
para(278,'T(q) = (1 − q) × T正确 + q × T错。TABLE 代入后为 996.375 + 233.5q 周期。令 T(q) 等于固定基线的平均周期 B，得到临界误判率 q* = (B − T正确) / (T错 − T正确)。',10.8,17)
dotkey(82,333,blue,'XY 对最佳固定 2301');dotkey(296,333,teal,'TABLE 对最佳固定 1230')
def gx(q):return 88+4.35*q
def gy(g):return 463-g*7.2
for g in (-5,0,5,10,15):
    line(gx(0),gy(g),gx(100),gy(g),gray if g==0 else rule,1 if g==0 else .55)
    txt(78,gy(g)+3,str(g)+'%',9,gray,False,'right')
for q in (0,25,50,75,100):
    line(gx(q),gy(15),gx(q),gy(-7),rule,.5)
    txt(gx(q),531,str(q)+'%',9,gray,False,'mid')
for rt,col,offset,alignment in [('xy',blue,33,'right'),('table',teal,-28,'left')]:
    pts=[(gx(int(r['q_pct'])),gy(float(r['gain_pct']))) for r in errors if r['route']==rt and r['baseline']=='best_fixed']
    line(*pts[0],*pts[-1],col,2.1)
    for i in range(0,101,25):dot(*pts[i],2.9,col)
    q=float(E[rt,'best_fixed']['break_even_pct'])
    dot(gx(q),gy(0),4.4,col)
    line(gx(q),gy(0),gx(q),gy(0)+offset-4,col,.75)
    txt(gx(q)+(-5 if rt=='xy' else 5),gy(0)+offset,pct(q),9.5,col,True,alignment)
fig('error',318,539,'图 5   横轴为起点误判率，纵轴为相对最佳固定放置的收益。负值表示时序策略更慢。')
tab(569,['比较基线','XY 临界误判率','TABLE 临界误判率'],
    [[title1,pct(E['xy',label]['break_even_pct']),pct(E['table',label]['break_even_pct'])] for label,title1 in
     [('volume','总量 0123'),('reference','历史固定 2301'),('best_fixed','各路由最佳固定')]], [188,155,169],(2,),21,9.7)
para(678,'完全随机猜起点时 q = 75%。TABLE 的期望时间为 1171.5 周期，仍比总量快 1.06%，却比最佳固定 1230 慢 0.60%。若误判率接近这一水平，固定 1230 更合适。',10.4,16)
note(712,'此图对实测组合重新加权，未逐个 q 重跑。q 只描述起点误判。逐 flit 重放模型的拟合误差、发包时刻的绝对误差和起点误判率是三种不同指标。',56)
end('comparison_v2/shift_pairs.csv、thresholds.csv、misclassification.csv  |  XY 复用 timing_gem5_v2/order.csv')

begin(6,'架构对照    /    虚拟通道','把更多虚拟通道和更深缓冲拆开比较',
      '多路径改变包经过哪些链路。虚拟通道 VC 让不同包在同一物理端口使用不同队列，仍共享链路带宽。本页只改变每个虚拟网络的 VC 数和每个数据 VC 的深度。')
h(167,'固定数据缓冲为每输入端口 16 个 flit 槽位')
dotkey(88,198,blue,'XY 时序放置');dotkey(289,198,teal,'TABLE 时序放置')
for cyc in range(900,1401,100):
    y=359-(cyc-900)*.275
    line(92,y,532,y,rule,.6);txt(82,y+3,cyc,9,gray,False,'right')
for i,stage in enumerate(('fixed2','main','fixed8')):
    x=152+i*156
    txt(x,380,('2 VC × 8','4 VC × 4','8 VC × 2')[i],10,ink,True,'mid')
    for j,(rt,col) in enumerate((('xy',blue),('table',teal))):
        val=float(P[stage,rt]['timing']);y=359-(val-900)*.275
        if i:line(*last[rt],x,y,col,2)
        if i==0 and j==0:last={}
        last[rt]=(x,y)
        dot(x,y,4.3,col)
        txt(x,y+(-10 if not j else 16),fmt(val),9.7,col,True,'mid')
fig('vc',182,388,'图 6   纵轴为收齐周期。TABLE 从 2 VC 到 4 VC 缩短 15.95%，从 4 VC 到 8 VC 缩短 3.85%。')
h(435,'五组配置下，时序放置相对总量放置的收益')
def row_v(s):
    x,t=P[s,'xy'],P[s,'table']
    return [x['vcs']+' × '+x['depth'],x['slots'],fmt(x['timing']),pct(x['gain_vs_volume']),
            fmt(t['volume']),fmt(t['timing']),pct(t['gain_vs_volume'])]
tab(451,['VC × 深度','槽位','XY 时序','XY 收益','TABLE 总量','TABLE 时序','收益'],
    [row_v(s) for s in ('vc2','fixed2','main','fixed8','vc8')],[73,44,74,72,88,91,70],(6,),22,9.4)
para(605,'固定每个 VC 深度为 4 时，2、4、8 VC 同时改变了总槽位。固定 8 VC 后，深度从 2 加到 4，TABLE 时序均值仅从 958 降至 953.75 周期。固定数据槽位的对照仍未控制仲裁电路、控制队列和面积。',10.5,16)
para(668,'平均改善不能保证每组都更快。XY 的 2 VC × 4 配置在 F2 和 R3 都慢 102 周期。相同配置换成 TABLE 后，这两组分别快 55 和 99 周期。',10.5,16)
note(705,'6 个阶段合计 392 条运行记录，去除交叉复测后为 372 个不同组合。20 次 TABLE 复测与主实验的轨迹哈希全部一致。它们检验了复现性，未提供独立随机种子的统计证据。',61)
end('comparison_v2/runs.csv、checks.json、policies.csv  |  gem5 25.1.0.1，Garnet standalone，1 GHz')
c.save()
def once(path,content):
    path.parent.mkdir(exist_ok=True,parents=True)
    try:
        with path.open('xb') as f:f.write(content)
    except FileExistsError:
        if path.read_bytes()!=content:raise RuntimeError('Preserved earlier version: '+str(path))
pdf=buf.getvalue()
if '--preview' in sys.argv:
    folder=REAL.parents[2]/'tmp/pdfs'
    folder.mkdir(exist_ok=True,parents=True)
    folder=Path(tempfile.mkdtemp(prefix='multi-',dir=str(folder)))
    (folder/'proof.pdf').write_bytes(pdf)
    subprocess.run(['pdftoppm','-png','-r','82',str(folder/'proof.pdf'),str(folder/'p')],check=True)
    print(folder)
else:
    pdfpath=REAL/'output/pdf/resnet50_multipath_v2.pdf'
    once(pdfpath,pdf)
    for page,top,bot,name in crops:
        png=subprocess.check_output(['pdftoppm','-png','-r','216','-f',str(page),'-l',str(page),
                 '-singlefile','-x','114','-y',str(top*3),'-W',str(524*3),'-H',str((bot-top)*3),str(pdfpath)])
        must(png.startswith(b'\x89PNG'))
        once(OUT/'figures'/(name+'.png'),png)
    md.extend(['## 复现和检查','',
        '脚本和数据路径均相对 real_workload。使用 WSL 运行以下命令。已有结果只读复核，汇总内容冲突时保留旧文件并报错。','',
        '~~~bash','cd splitk_garnet/real_workload',
        'bash multipath_v1/run_step7_report.sh','~~~','',
        '完整流程见 [多路径实验说明](../README.md)。[各阶段逐项路径及校验值](runs.csv)可追溯到配置、统计和逐包轨迹。',''])
    immutable_write_text(OUT/'report.md','\n'.join(md))
    print(pdfpath, OUT/'report.md')
