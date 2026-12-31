"""Rebuild the technical note from audited CSV files. Use --preview for a disposable draft."""
from pathlib import Path
import csv,io,json,sys,math
from reportlab.pdfgen import canvas
from reportlab.lib.colors import HexColor
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
HERE=Path(__file__).resolve().parent
OUT=HERE/'analysis_v1'
def load(name):
    with (OUT/(name+'.csv')).open() as f:return list(csv.DictReader(f))
data=load('summary')
S={(int(r['n']),r['policy']):r for r in data if r['seed']=='all'}
B={int(r['n']):r for r in load('bounds') if r['seed']=='all'}
A=json.loads((OUT/'checks.json').read_text())
C={k:HexColor(x) for k,x in dict(ink='#17334A',teal='#007465',soft='#E9F6F1',pale='#F1F6F9',rust='#AD4929',
            gray='#506B7B',line='#CCDADE',white='#FFFFFF',violet='#65529A',sand='#FAEFE7').items()}
W,H=595,842
for key,file in [('M','msyh'),('B','msyhbd')]:
    pdfmetrics.registerFont(TTFont(key,'/mnt/c/Windows/Fonts/'+file+'.ttc'))
buffer=io.BytesIO()
c=canvas.Canvas(buffer,pagesize=(W,H),invariant=1,pageCompression=1)
c.setTitle('多路径互连下的归约放置与起点预测 | 8 与 16 chiplet')
c.setAuthor('SoC 架构课程实验')
def line(x,y,X,Y,color='line',w=.7):
    c.setStrokeColor(C[color]);c.setLineWidth(w);c.line(x,H-y,X,H-Y)
def box(x,y,w,h,color):
    c.setFillColor(C[color]);c.rect(x,H-y-h,w,h,stroke=0,fill=1)
def label(x,y,s,z=10,col='ink',bold=False,align='left',width=None):
    face='B' if bold else 'M'
    s=str(s);tw=pdfmetrics.stringWidth(s,face,z)
    if width and tw>width:z*=width/tw;tw=width
    start=x-(tw if align=='right' else tw/2 if align=='center' else 0)
    assert 0<=start<=W-tw+.02 and y<=H,(s,start,tw,y)
    c.setFillColor(C[col]);c.setFont(face,z);c.drawString(start,H-y,s)
def para(y,s,x=40,width=515,z=10.6,step=18,col='ink',limit=5):
    lines=[];cur=''
    import re
    for a in re.findall(r'[A-Za-z0-9]+(?:[×/._][A-Za-z0-9]+)*%?|.',s):
        if pdfmetrics.stringWidth(cur+a,'M',z)>width-9 and a not in '。！、，）%？':
            lines.append(cur);cur=''
        cur+=a
    if cur:lines.append(cur)
    if len(lines)>limit:raise ValueError((s,lines))
    for i,l in enumerate(lines):label(x,y+i*step,l,z,col)
    return y+len(lines)*step
def start(num,topic,title,sub):
    box(40,30,24,4,'teal')
    label(40,55,'现代 SoC 芯片架构设计   /   片上互连',9,'teal',True)
    label(555,55,topic,9,'gray',True,'right')
    label(40,99,title,23,'ink',True,width=515)
    para(126,sub,col='gray',limit=2)
    line(40,794,555,794)
    label(40,814,'gem5 25.1.0.1    /    Garnet 3.0    /    ResNet-50 卷积通信',8.5,'gray')
    label(555,814,'%02d    /    04'%num,9,'teal',True,'right')
def section(y,t):
    label(40,y,t,14,'ink',True,width=515)
def tab(y,headers,widths,rows,h=25,size=9.5,accent=()):
    assert sum(widths)==515
    for j,row in enumerate([headers]+rows):
        box(40,y,515,h,'ink' if j==0 else 'soft' if j in accent else 'pale' if j%2 else 'white')
        x=40
        for k,(s,w) in enumerate(zip(row,widths)):
            color='white' if j==0 else 'rust' if str(s).startswith('−') else 'teal' if str(s).startswith('+') else 'ink'
            label(x+7 if not k else x+w-7,y+h*.5+size*.35,s,size,color,j==0 or j in accent,
                    'left' if not k else 'right',w-13)
            x+=w
        y+=h
    line(40,y,555,y)
def fmt(x):return ('%+.2f%%'%float(x)).replace('-','−') if abs(float(x))>1e-7 else '0.00%'
def t(x):return f'{float(x):,.1f}'
def note(y,s):para(y,s,z=9.1,col='gray',step=15,limit=3)
def info(y,height,s,sub):
    box(40,y,515,height,'soft');box(40,y,3,height,'teal')
    label(54,y+22,s,11,'teal',True,width=475)
    para(y+43,sub,x=54,width=486,z=10,step=16,limit=3)
names={'volume':'总量','matched':'最晚本地化','prior':'三次投票','improved':'七次筛选','fixed':'固定放置','lookup':'分调度查表'}
order=['volume','matched','prior','improved','fixed','lookup']
start(1,'01   /   核心结果','多路径互连下，预测归约时序能省多少时间？',
    '用 8 片和 16 片的 Split-K 归约流量，比较总量、固定放置与时序选择。下表只使用三组新的路由随机序列，所有决策在复测前冻结。')
section(181,'预测正确时，各策略收齐一批部分和需要多久？')
rows=[]
for n in (8,16):
    for k in order:
        r=S[n,k]
        rows.append([str(n)+' 片    '+names[k],t(r['accurate']),fmt(r['gain_vs_volume']),fmt(r['gain_vs_fixed']),
                     fmt(r['gain_vs_blind']) if k not in ('volume','fixed') else '—',r['completed']+'/24'])
tab(196,['规模与策略','平均周期','相对总量','相对固定','相对随机猜测','完成数'],[122,78,78,77,93,67],rows,23,9.5,(5,11))
note(516,f"每种规模有 8 种调度 × 3 个种子。计算周期只用五种放置都收齐的组合，8 片有 {B[8]['common']} 组，16 片有 {B[16]['common']} 组。完成数使用全部 24 组，和时间均值的分母不同。正值代表相对该列基准节省时间。")
section(575,'如何区分放置收益与预测收益')
para(600,'相对总量一列衡量整套策略的效果。相对固定一列用首轮数据选出的单一位置作为对照，检验逐批切换的价值。相对随机猜测一列保留同一算法和已知调度方向，只将起点改为均匀猜测，衡量知道正确起点的增量。',limit=3)
info(665,94,'固定放置已经获得大部分收益','8 片查表比固定放置平均快 0.41%，但三组种子中有一组变慢。16 片固定放置在共同样本上平均最快，完成 22/24 组。七次筛选多完成一组，平均慢 0.56%。现有数据不足以说明时序选择稳定优于固定放置。')
note(777,'数据来自 route_seeds/analysis_v1 下的 summary.csv、checks.json 与 by_case.csv。')
c.showPage()
start(2,'02   /   实验方法','固定通信量，在同一组位置中选择归约片',
    '模拟 ResNet-50 的一层 3×3 卷积。将 K = 2304 平分给各片，输出 14×14×256 按 3、3、4、4 行切成四块。每片产生四份部分和，每块只需其余 N−1 片发包。')
section(181,'每个网格单元是一片，每片内部有 2×2 个路由器')
def mesh(x,y,n):
    w=36;rows=n//4
    for i in range(n):
        col=i%4;row=i//4;central=col in (1,2) and row in (rows//2-1,rows//2)
        a=x+col*w;b=y+row*w
        if col<3:line(a+w/2,b+w/2,a+w*1.5,b+w/2,'gray',1.6)
        if row<rows-1:line(a+w/2,b+w/2,a+w/2,b+w*1.5,'gray',1.6)
    for i in range(n):
        col=i%4;row=i//4;central=col in (1,2) and row in (rows//2-1,rows//2)
        a=x+col*w;b=y+row*w
        box(a+3,b+3,30,30,'teal' if central else 'pale')
        label(a+18,b+21,i,10,'white' if central else 'gray',True,'center')
mesh(72,246,8);mesh(340,210,16)
label(144,374,'8 片   /   4×8 路由器',10,'ink',True,'center')
label(412,374,'16 片   /   8×8 路由器',10,'ink',True,'center')
note(398,'绿色为四个归约片。每包 64 字节数据加 8 字节开销，在 16 字节宽的链路上传输需 5 flit。流量按 1/16 缩放，四块每源分别发 42、42、56、56 包。片内链路延迟 1 周期，跨片 4 周期。TABLE 在等权最短路径中逐跳随机选路。')
section(457,'六种策略怎样选位置')
for j,(k,s) in enumerate([
 ('总量','局部搜索，先减小有向链路期望累计包数峰值，再减小负载平方和。'),
 ('最晚本地化','让每块在四个中央片中预计最晚就绪的那一份留在本地。'),
 ('三次投票','用三组路径估计排队，至少两组预测节省 1% 才从总量切换至本地化。'),
 ('七次筛选','先选模型未排空次数较少者，平手时要求配对收益中位数达到 1%。'),
 ('固定放置','首轮七个完整调度中选平均最快的放置，复测时始终沿用。'),
 ('分调度查表','按首轮每个调度的实测结果，较固定方案快至少 1% 才切换。')]):
    y=486+29*j
    label(40,y,k,10.3,'teal',True)
    label(135,y,s,10.2,width=420)
    line(40,y+10,555,y+10)
info(662,91,'每个实际调度只测五个位置组合','总量候选加四种预测起点对应的本地化候选，去重后为五个。8 片和 16 片的全网 flit-hop 分别为 23520、62720。各条边的累计流量可随放置和路由改变。实验测量从最早就绪到整批收齐的网络阶段，不含离线选择开销。')
note(777,'负载与网络见 design.py、scale_config.py。候选与策略见 phase_check/run.py、route_seeds/repeat.py。')
c.showPage()
start(3,'03   /   误差与收益','预测起点错误，收益会消失吗？',
    '已知正向或逆向的计算顺序，只预测四个轮转起点。若误判，其余三个起点等概率。图中每条线由同一批实测结果加权得到，纵轴是相对总量策略节省的时间。')
sweep=load('sweep')
keys=[('prior','teal'),('improved','rust'),('lookup','violet'),('fixed','gray')]
for i,(k,color) in enumerate(keys):
    x=42+132*i;line(x,181,x+21,181,color,2.4);label(x+28,185,names[k],9.7,color,True)
ymx=max(float(r['vs_volume']) for r in sweep if r['policy'] in dict(keys))
ymn=min(float(r['vs_volume']) for r in sweep if r['policy'] in dict(keys))
lo=min(0,math.floor(ymn));hi=max(1,math.ceil(ymx+.2))
for i,n in enumerate((8,16)):
    x=66+269*i
    fx=lambda q:x+2.05*q
    fy=lambda val:407-167*(val-lo)/(hi-lo)
    label(x,218,str(n)+' 片',12,'ink',True)
    for val in range(lo,hi+1,max(1,math.ceil((hi-lo)/6))):
        line(x,fy(val),x+205,fy(val),'line' if val else 'gray')
        label(x-7,fy(val)+3,str(val)+'%',8.3,'gray',False,'right')
    for q in (0,25,50,75,100):
        label(fx(q),423,str(q)+'%',8.3,'gray',q==75,'center')
    c.setDash(3,3);line(fx(75),240,fx(75),407,'gray',.8);c.setDash()
    for k,color in keys:
        pts=[r for r in sweep if int(r['n'])==n and r['policy']==k and int(r['error_pct']) in (0,75,100)]
        y=[fy(float(r['vs_volume'])) for r in pts]
        line(x,y[0],x+205,y[2],color,1.8)
        c.setFillColor(C[color])
        for j,q in enumerate((0,75,100)):c.circle(fx(q),H-y[j],2.2,fill=1,stroke=0)
    label(x+102,446,'起点误判率 q',9,'gray',True,'center')
tab(468,['规模与策略','预测准确','随机猜测','每次猜错','相对总量过零点'],[131,85,85,86,128],[
    [str(n)+' 片    '+names[k],fmt(r['gain_vs_volume']),fmt(r['gain_blind_vs_volume']),fmt(r['gain_wrong_vs_volume']),
     ('%.1f%%'%float(r['cross_vs_volume'])) if r['cross_vs_volume'] else '未观察到']
    for n in (8,16) for k in ('prior','improved','lookup') for r in [S[n,k]]],23,9.5)
note(652,'均匀猜测四个起点时，误判率为 75%。T(q) = (1 − q) × T准 + q × T错，其中 T错 为三个错误起点的平均周期。表中所有策略在 0 到 100% 的范围内均快于总量基线。')
info(692,72,'换成固定放置作基准，8 片查表在误判率约 21% 时失去优势','查表的期望周期为 2128.63 + 41.94q，固定放置为 2137.42 周期。这个交点来自三组种子合并的均值，单独看各组时差异较大。16 片查表在准确预测时已落后于固定放置。')
note(780,'来源为 sweep.csv 与 summary.csv。各点采用相同的完整组合。未完成的权重另计入完成率。')
c.showPage()
start(4,'04   /   异常与边界','一次慢 821 周期的选择，换条路径会怎样？',
    '在 16 片 F0 中，仅交换 C0 和 C2 的归约位置。总量放置为 [5,6,9,10]，本地化放置为 [9,6,5,10]。下表各行的负载、就绪时刻和候选相同。')
section(180,'相同调度的路由复测')
rows=[['首轮','4,403','5,224','慢 821 周期']]
for r in sorted(load('by_case'),key=lambda r:r['seed']):
    if r['n']!='16' or r['order']!='F0':continue
    v=int(r['volume']);m=int(r['matched']) if r['matched'] else None
    rows.append([r['seed'],f'{v:,}',f'{m:,}' if m else '未收齐',('快 ' if v>m else '慢 ')+str(abs(m-v))+' 周期' if m else '不计算'])
tab(197,['路由种子','总量周期','本地化周期','本地化相对总量'],[103,120,122,170],rows,24,10)
section(350,'首轮差距来自 C2 接收过程中的空隙')
para(374,'C2 需接收 15 × 56 × 5 = 4200 个 flit。每周期至多接收一个，因此末次抵达周期等于首次抵达周期加 4199，再加两者之间没有收到 flit 的周期数。',limit=2)
for j,(k,first,idle,finish) in enumerate([('总量',137,40,4376),('本地化',144,881,5224)]):
    x=114;y=419+32*j
    label(40,y+14,k,10,'ink',True)
    for a,b,color in [(0,first,'gray'),(first,4199,'teal'),(first+4199,idle,'rust')]:
        box(x+a*.072,y,b*.072,18,color)
    label(555,y+14,f'{finish:,}',10,'ink',True,'right')
for j,(txt,clr) in enumerate([('首次抵达','gray'),('连续接收所需周期','teal'),('中间空闲周期','rust')]):
    x=114+j*133;box(x,485,9,9,clr);label(x+15,493,txt,8.8,'gray')
note(516,'色段按时长分解，空闲并非集中出现在末尾。C2 的空闲从 40 增至 881 周期，末次抵达晚 848 周期。原来最慢的是 C3，放置变更后是 C2，因此整批晚 821 周期。')
section(577,'只测五个候选，收益边界在哪里？')
tab(594,['规模','总量周期','五选一周期','物理下界','五选一收益','理论上限'],[65,88,98,84,94,86],
    [[str(n)+' 片',t(b['volume']),t(b['best_of_five']),t(b['physical_floor']),fmt(b['best_of_five_gain']),
    fmt(b['max_possible_gain'])] for n,b in B.items()],24,9.6)
note(687,'五选一是假设事后知道每组最快的位置。物理下界按最短传播时间与每端口每周期最多一个 flit 推导，放宽了排队和归约位置互异约束。实际全局最优的收益在两列之间。')
para(738,f"复测共 {A['total']} 项，{A['completed']} 项完成，{A['incomplete']} 项未收齐。路由变化可以使策略排名反转。结论限于同一层卷积的八种调度和本次随机序列，无法据此保证 TABLE 无死锁或推断整网加速。",z=10.3,step=17,limit=3)
note(780,'来源为首轮 result.json 和复测 by_case.csv、bounds.csv、incomplete.csv。')
c.showPage()
c.save()
target=HERE/('tmp/pdfs/draft.pdf' if '--preview' in sys.argv else 'output/pdf/placement_route_validation.pdf')
target.parent.mkdir(exist_ok=True,parents=True)
b=buffer.getvalue()
if '--preview' in sys.argv:
    target.write_bytes(b)
elif target.exists():
    if target.read_bytes()!=b:raise FileExistsError(target)
else:
    with target.open('xb') as f:f.write(b)
print(target)
