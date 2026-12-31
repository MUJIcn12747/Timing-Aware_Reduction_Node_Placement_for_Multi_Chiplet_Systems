"""Rebuild the four-page ResNet-50 report from local measurements (no gem5 run).

Python 3.10+ with Pillow, reportlab and Microsoft YaHei on Windows or WSL.
From the real_workload directory: python build_resnet50_report.py
"""
from dataclasses import dataclass
import csv
import json
from pathlib import Path
from statistics import mean
from PIL import Image, ImageDraw, ImageFont

BASE = Path(__file__).resolve().parent
OUT = BASE / 'output' / 'resnet50_report'
NAME = 'resnet50_placement_timing_report'
FONTS = next((d for d in (Path('C:/Windows/Fonts'), Path('/mnt/c/Windows/Fonts'))
              if (d / 'msyh.ttc').exists()), None)
if FONTS is None:
    raise FileNotFoundError('Microsoft YaHei (msyh.ttc, msyhbd.ttc) required in Windows/Fonts')
FONT_REG, FONT_BOLD = (str(FONTS / x) for x in ('msyh.ttc', 'msyhbd.ttc'))
PHASE = {'cyclic': '正向', 'cyclic_reverse': '反向'}
NAVY, TEAL, RUST, BLUE = '#123B51', '#057466', '#B1451A', '#205EA0'
MUTED, GRID = '#466275', '#D5E2E8'


def font(size, bold=False):
    return ImageFont.truetype(FONT_BOLD if bold else FONT_REG, size)


def read_csv(name):
    with (BASE / name).open(encoding='utf-8-sig', newline='') as f:
        return list(csv.DictReader(f))


def read_json(name):
    return json.loads((BASE / name).read_text(encoding='utf-8-sig'))


def check(test, message):
    if not test:
        raise ValueError(message)


def gain(base, actual):
    return (base - actual) * 100 / base


def signed(x):
    return f'{x:+.2f}%'.replace('-', '−') if x else '0%'


@dataclass(frozen=True)
class Case:
    phase: str
    period: int
    placement: str
    base: int
    pred: int
    actual: int

    @property
    def error(self):
        return 100 * abs(self.pred - self.actual) / self.actual

    @property
    def benefit(self):
        return gain(self.base, self.actual)


@dataclass(frozen=True)
class Direction:
    fixed_id: str
    fixed: float
    selected: tuple
    right: float
    wrong: float
    joint: float

    @property
    def threshold(self):
        return (self.fixed - self.right) / (self.wrong - self.right)

    def expected(self, q):
        return self.right + (self.wrong - self.right) * q

    def benefit(self, q):
        return gain(self.fixed, self.expected(q))


def load_results():
    """Pair by direction, placement and period, never by physical row number."""
    original = read_csv('results_s16_v1/results.csv')
    base = {}
    policies = []
    for phase in PHASE:
        subset = [r for r in original if r['scenario'].endswith(f'_{phase}_s16')]
        oracle = {r['placement']: int(r['batch_cycles']) for r in subset if r['role'] == 'oracle'}
        check(len(oracle) == 24, f'Incomplete P=1 measurements for {phase}')
        base[phase] = oracle
        policy = {r['policy']: r for r in subset if r['role'] == 'policy'}
        volume = policy['volume']
        old = policy['temporal_finish']
        check(volume['placement'] == policy['round_robin']['placement'] == '0123'
              and int(volume['tie_count']) == 16, 'Unexpected volume policy')
        check(oracle[old['placement']] == int(old['batch_cycles']), 'P=1 time mismatch')
        policies.append((oracle['0123'], oracle[old['placement']], min(oracle.values())))
    plan = read_json('pacing_v1/registered_plan.json')['predictions']
    paired = read_csv('pacing_v1/comparison.csv')
    measured = read_csv('pacing_v1/verified_runs/results.csv')
    key = lambda r: (r['scenario'], r['placement'])
    frozen = {key(r): r for r in plan}
    actual = {key(r): int(r['batch_cycles']) for r in measured}
    check(len(plan) == len(paired) == len(measured) == 8
          and set(frozen) == set(actual) == set(map(key, paired)) and len(actual) == 8,
          'Missing, duplicate or unregistered validation case')
    rows = []
    for r in paired:
        k = key(r)
        p = frozen[k]
        phase, period, pid = p['phase'], int(p['period']), p['placement']
        case = Case(phase, period, pid, base[phase][pid], int(p['model_cycles']), actual[k])
        check((r['phase'], int(r['period'])) == (phase, period)
              and case.actual > 0 and case.base > 0 and case.base == p['measured_p1']
              and (case.base, case.pred, case.actual, abs(case.pred-case.actual))
              == tuple(int(r[n]) for n in ('measured_p1', 'model_cycles', 'gem5_cycles', 'absolute_error')),
              f'Inconsistent prediction, baseline or timing for {k}')
        check(all(int(r[n]) == 0 for n in ('mismatched_source_head_slots','mismatched_receive_slots',
                                             'mismatched_flow_finishes')), f'Event mismatch for {k}')
        check(tuple(int(r[n]) for n in ('source_head_slots','receive_slots','flow_count'))
              == (588,2940,12), f'Unexpected traffic for {k}')
        rows.append(case)
    rows.sort(key=lambda c: (c.period, c.phase, c.placement))
    # This text and layout describe a particular frozen dataset. Refuse stale conclusions.
    check(all(c.error == 0 for c in rows), 'Nonzero timing errors found. Revisit the frozen-set conclusions.')
    check([(c.phase,c.period,c.placement) for c in rows] ==
          [(s,2,p) for s in PHASE for p in ('0123','0132','0312')] +
          [('cyclic',5,'0132'), ('cyclic',5,'1302')], 'Unexpected validation set')

    # Choose using frozen predictions only. Evaluate using measured durations.
    p2 = {(c.phase,c.placement): c for c in rows if c.period == 2}
    def choose(phase, period=None):
        return min((c for c in rows if c.phase == phase and (not period or c.period == period)),
                   key=lambda c: (c.pred, c.placement, c.period))
    selected = tuple(choose(s,2).placement for s in PHASE)
    fixed_id = min(('0123','0132','0312'), key=lambda p: mean(p2[s,p].actual for s in PHASE))
    d = Direction(fixed_id, mean(p2[s,fixed_id].actual for s in PHASE), selected,
                  mean(p2[s,p].actual for s,p in zip(PHASE,selected)),
                  mean(p2[s,p].actual for s,p in zip(PHASE,reversed(selected))),
                  mean(choose(s).actual for s in PHASE))
    check(d.selected == ('0132','0123') and d.fixed_id == '0312'
          and d.right < d.fixed < d.wrong, 'P=2 policy or crossing changed')
    check((d.right,d.fixed,d.joint) == (872,886,870.5)
          and policies == [(966,891,889),(946,940,893)], 'Source changed. Review the report text.')
    check(sum(r['runs'] for r in read_json('model_v1/replay.json')['groups'].values()
              if r['mae'] == 0) == 54, 'Inconsistent replay summary')
    return rows, d, policies


def save_data(rows, d):
    with (OUT/'validation_gain.csv').open('w', newline='', encoding='utf-8-sig') as f:
        w = csv.writer(f)
        w.writerow(['phase','placement','period','p1_cycles','predicted_cycles',
                    'measured_cycles','absolute_relative_error_pct','gain_vs_matched_p1_pct'])
        for c in rows:
            w.writerow([c.phase,c.placement,c.period,c.base,c.pred,c.actual,c.error,c.benefit])
    with (OUT/'direction_gain.csv').open('w', newline='', encoding='utf-8-sig') as f:
        w = csv.writer(f)
        w.writerow(['direction_misclassification_pct','expected_cycles','fixed_0312_cycles',
                    'expected_gain_pct','source'])
        for q in sorted(set([i / 100 for i in range(101)] + [d.threshold])):
            w.writerow([round(q*100,10), d.expected(q), d.fixed, d.benefit(q), 'weighted_P2'])


def make_strategy_figure(rows, d, policies):
    """Use a common time axis. Points show measured times or equal-weight means."""
    im = Image.new('RGB',(1800,935),'white')
    draw = ImageDraw.Draw(im)
    def label(x,y,text,size=30,col=NAVY,bold=False,anchor='lm'):
        draw.text((x,y),text,font=font(size,bold),fill=col,anchor=anchor)
    def x(v):
        return round(540+(v-850)*9)
    label(22,45,'整批部分和收齐时间（周期）',36,NAVY,True)
    label(1755,45,'用时越短越好',30,MUTED,False,'rm')
    for value in range(860,981,20):
        draw.line((x(value),149,x(value),903),fill=GRID,width=2)
        label(x(value),111,str(value),28,MUTED,False,'mm')
    for j,(name,vals) in enumerate([
        ('正向   P=1',policies[0]),
        ('反向   P=1',policies[1]),
        ('正反向均值',(d.fixed,d.right,d.joint)),
        ('正向对照',(rows[-2].base,rows[-2].actual,rows[-1].actual))]):
        yy = 154 + j*191
        if j:
            draw.line((20,yy-7,1760,yy-7),fill=GRID,width=2)
        label(22,yy+83,name,31,NAVY,True)
        labels = (['轮转 / 总量','原时序策略','事后最优'] if j < 2 else
                  ['固定 0312，P=2','按方向选放置，P=2','联合调整放置和 P'] if j == 2 else
                  ['0132 对照，P=1','0132，P=5','1302，P=5'])
        for i,(title,val,col) in enumerate(zip(labels,vals,(TEAL,BLUE,RUST))):
            cy=yy+28+i*55
            label(249,cy,title,28)
            draw.ellipse((x(val)-13,cy-13,x(val)+13,cy+13),fill=col)
            draw.rectangle((x(val)+21,cy-19,x(val)+115,cy+19),fill='white')
            label(x(val)+28,cy,f'{val:g}',30,col,True)
    path = OUT/'strategy_comparison.png'
    im.save(path)
    return path


def make_error_gain_figure(rows):
    """Plot matched gains by category. All eight errors lie exactly on y=0."""
    im = Image.new('RGB', (1800, 712), 'white')
    draw = ImageDraw.Draw(im)
    def label(x,y,text,size=29,color=NAVY,bold=False,anchor='mm'):
        draw.text((x,y),text,font=font(size,bold),fill=color,anchor=anchor)
    left,right = 144,1760
    dx = (right-left)/len(rows)
    y = lambda v: round(149+(10-v)*26)
    x = lambda i: round(left+(i+.5)*dx)
    label(32,42,'相对同调度、同放置 P=1 的收益',34,NAVY,True,'lm')
    draw.rectangle((914,29,946,56),fill=TEAL)
    label(962,42,'缩短',28,NAVY,False,'lm')
    draw.rectangle((1108,29,1140,56),fill=RUST)
    label(1156,42,'延长',28,NAVY,False,'lm')
    draw.line((1308,42,1390,42),fill=BLUE,width=5)
    draw.ellipse((1338,31,1360,53),fill='white',outline=BLUE,width=5)
    label(1410,42,'收齐时间预测误差率',28,NAVY,False,'lm')
    for i,j in [(0,3),(3,6),(6,8)]:
        col = BLUE if i == 3 else NAVY
        xpos = left+i*dx
        if i:
            draw.line((xpos,96,xpos,682),fill='#B2C9D2',width=3)
        label(left+(i+j)*dx/2,666,f'{PHASE[rows[i].phase]}调度   P={rows[i].period}',32,col,True)
    for tick in [-6,-4,-2,0,2,4,6,8,10]:
        yp = y(tick)
        draw.line((left,yp,right,yp),fill=GRID if tick else NAVY,width=2 if tick else 3)
        label(left-24,yp,f'{tick}%'.replace('-','−'),27,MUTED,False,'rm')
    for i,c in enumerate(rows):
        xp = x(i)
        val = c.benefit
        yp = y(val)
        col = TEAL if val >= 0 else RUST
        draw.rectangle((xp-45,min(yp,y(0)),xp+45,max(yp,y(0))),fill=col)
        ty = yp+(-29 if val>=0 else 29)
        box = draw.textbbox((xp,ty), signed(val), font=font(30,True), anchor='mm')
        draw.rectangle((box[0]-6,box[1]-3,box[2]+6,box[3]+3), fill='white')
        label(xp,ty,signed(val),30,col,True)
        label(xp,609,c.placement,31,NAVY,True)
    points = [(x(i),y(c.error)) for i,c in enumerate(rows)]
    draw.line(points, fill=BLUE, width=5)
    for xp,yp in points:
        draw.ellipse((xp-10,yp-10,xp+10,yp+10),fill='white',outline=BLUE,width=5)
    label(left+dx*1.5, y(-3),'8 组收齐时间预测误差率均为 0%',30,BLUE,True)
    path = OUT / 'prediction_error_gain.png'
    im.save(path)
    return path


def make_sensitivity_figure(d):
    """Expected gain from reweighting six P=2 runs. No noisy run is implied."""
    im = Image.new('RGB',(1800,800),'white')
    draw = ImageDraw.Draw(im)
    def label(x,y,text,size=30,col=NAVY,bold=False,anchor='mm'):
        draw.text((x,y),text,font=font(size,bold),fill=col,anchor=anchor)
    l,r,t,b = 158,1710,130,650
    x = lambda q: round(l + q * (r-l))
    y = lambda pct: round(t + (2-pct)*(b-t)/5)
    label(42,49,'期望收益（相对固定 0312，P=2）',36,NAVY,True,'lm')
    label(1750,49,'正反向等权  /  6 组实测加权推算',29,MUTED,False,'rm')
    for v in (2,1,0,-1,-2,-3):
        draw.line((l,y(v),r,y(v)),fill=GRID if v else NAVY,width=2 if v else 4)
        label(l-27,y(v),f'{v}%'.replace('-','−'),29,MUTED,False,'rm')
    for i in range(11):
        xx = x(i/10)
        draw.line((xx,b,xx,b+10),fill=MUTED,width=3)
        label(xx,b+42,f'{i*10}%',28,MUTED)
    label((l+r)/2,761,'调度方向误判率 q',33,NAVY,True)
    q0 = d.threshold
    for yy in range(y(0)+8,b,20):
        draw.line((x(q0),yy,x(q0),yy+10),fill='#6C8390',width=3)
    for a,z,col in [(0,q0,TEAL),(q0,1,RUST)]:
        draw.line([(x(q),y(d.benefit(q))) for q in (a,z)],fill=col,width=8)
    for q,col in [(0,TEAL),(q0,NAVY),(.5,RUST),(1,RUST)]:
        xx,yy = x(q),y(d.benefit(q))
        draw.ellipse((xx-13,yy-13,xx+13,yy+13),fill='white',outline=col,width=6)
    label(l+36,y(d.benefit(0))-16,signed(d.benefit(0)),34,TEAL,True,'lm')
    label(x(q0)+36,y(0)-54,f'误判率 {q0:.2%} 时，收益为 0',33,NAVY,True,'lm')
    label(x(.5)+38,y(d.benefit(.5))-22,f'等概率猜测   {signed(d.benefit(.5))}',30,RUST,True,'lm')
    label(r-20,y(d.benefit(1))-66,signed(d.benefit(1)),34,RUST,True,'rm')
    path = OUT/'direction_error_gain.png'
    im.save(path)
    return path


def document(rows, d, policies, strategy, error, curve):
    """One shared document structure for the Markdown and the PDF."""
    def table(data, widths):
        return ('table', data, widths)

    def fig(path, title, width=171):
        return ('figure',path,title,width)

    def h1(s): return ('h1',s)
    def h2(s): return ('h2',s)
    def note(s): return ('note',s)
    def p(s): return ('body',s)

    part1 = [['调度','轮转 / 总量','原时序策略','事后最优','时序收益','最优收益']]
    for name, (a,b,c) in zip(['正向','反向','等权平均'], [*policies,tuple(map(mean,zip(*policies)))]):
        part1.append([name, str(a),str(b),str(c),f'{gain(a,b):.2f}%',f'{gain(a,c):.2f}%'])
    part2 = [['调度','放置','P','P=1 实测','冻结预测','新实测','误差率','实测收益']]
    for c in rows:
        part2.append([PHASE[c.phase],c.placement,str(c.period),str(c.base),str(c.pred),
                      str(c.actual),f'{c.error:g}%',signed(c.benefit)])
    lo,hi = (f(rows,key=lambda c:c.benefit) for f in (min,max))
    fwd,rev = d.selected
    m = {(r.phase,r.placement):r.actual for r in rows if r.period == 2}
    def fmt(phase,pid):
        return f'{pid} / {m[phase,pid]}'
    def pair(name,a,b,avg):
        return [name,fmt('cyclic',a),fmt('cyclic_reverse',b),f'{avg:g}',signed(gain(d.fixed,avg))]
    choice = [['方向判断','正向放置 / 周期','反向放置 / 周期','平均周期','相对固定收益'],
              pair('固定参照',d.fixed_id,d.fixed_id,d.fixed),
              pair('判断正确',fwd,rev,d.right),
              pair('判断错误',rev,fwd,d.wrong)]
    delta = d.wrong-d.right
    return [
        ('title','ResNet-50 Split-K 负载下的归约放置与时序策略报告'),
        ('sub','gem5 Garnet 片上互连实验  /  conv4_x 单层卷积'),
        h2('按调度选择归约位置，能缩短多少收齐时间？'),
        p('在 4×4 Mesh 上，四个芯片分别计算部分和。实验固定跨片通信量，改变归约位置和每个来源的请求间隔 P，比较整批结果的收齐时间。'),
        p('正向调度时，芯片 c 从输出块 Cc 开始，按编号循环计算四个块。反向调度把每片的计算顺序颠倒。例如芯片 0 按 C0、C1、C2、C3 计算，反向时从 C3 算到 C0。两种调度等权，改变的是部分和的就绪顺序。'),
        p('当 P=1 时，原时序策略将均值从轮转放置的 956 周期降至 915.5 周期，缩短 4.24%。若固定采用两种调度下平均最快的 2301 或 3201，均值为 892 周期，原时序策略反而多用 23.5 周期。'),
        fig(strategy,'图 1　各方案实测时间。前两组比较 P=1 的放置策略，第三组比较等权均值，末组列出正向调度的三个配置。'),
        h2('预测准确时，拉大发包间隔仍可能变慢'),
        p(f'先用逐 flit 模型预测 8 组配置的收齐时间，再用 gem5 验证。8 组预测均与实测吻合。相对同一调度、同一放置的 P=1 基线，收益从 {signed(lo.benefit)} 到 {signed(hi.benefit)}。正向 P=5 时，0132 节省 89 周期，1302 却多用 37 周期。'),
        p(f'固定 P=2 时，在三个已验证的放置中按方向选择，均值从 {d.fixed:g} 降至 {d.right:g} 周期。若两个方向等概率出现、误判概率相同，方向误判率达到 {d.threshold:.2%} 时，这项期望收益降至零。'),
        note('通信流按 ResNet-50 张量尺寸构造，包数缩至 1/16。实验仅测部分和收齐时间，未计入求和、决策或整网推理开销。'),
        ('break',),
        h1('1. 负载、网络和指标'),
        p('负载取自 ResNet-50 conv4_x 的 3×3 卷积，输入和输出均为 1×256×14×14。展开为矩阵乘法后，M=196，K=2,304，N=256。四片均分 K，每片负责 576 项。每个输出块在归约片保留一份部分和，接收另外三片的部分和。'),
        p('输出按 3、3、4、4 行分块。每个远端来源为小块发送 42 包，为大块发送 56 包。共 12 条远端流、588 包。每包有 64 字节载荷和 8 字节头部，按每 flit 16 字节折算为 5 个 flit。整批共 2,940 个 flit，总转发量 7,840 flit-hop，其中跨片 3,920 flit-hop。'),
        fig(BASE/'figures'/'02_split.png','图 2　以输出块 C3 为例，节点 13 收齐三个远端来源的部分和。',162),
        p('4×4 Mesh 的四个 2×2 区域分别代表四片。XY 路由先水平后垂直，片内链路延迟 1 周期，跨片数据和信用链路延迟 4 周期。收齐时间从最早部分和就绪起算，到全部本地部分和就绪且最后一个远端尾 flit 抵达为止。'),
        h1('2. 四类放置策略'),
        p('轮转放置　用四位编号记录 C0 至 C3 各自的归约片。轮转固定使用 0123，即四个输出块依次由片 0、1、2、3 负责。每片负责一个块，共有 24 种放置。'),
        p('累计通信量放置　先最小化最繁忙有向链路的总包数，再最小化所有链路包数的平方和。16 个最低评分放置并列，按编号选出 0123。'),
        p('时序放置　若块 j 在片 c 的就绪时间为 R(j,c)，第 i 包的请求时刻为 R(j,c)+iP，i 从 0 起算。原模型按整包估算等待，新模型逐 flit 模拟信用、仲裁与接收。两者都选预测收齐时间最短的放置。'),
        p('事后最优　P=1 下逐一仿真 24 种放置，以最短实测时间衡量可优化空间。'),
        fig(BASE/'figures'/'03_mesh.png','图 3　两种放置下 C2 和 C3 的路径。放置 1302 中两块共享部分同向链路。',160),
        ('break',),
        h1('3. 放置策略与发包间隔的实测比较'),
        h2('3.1　P=1 的全枚举'),
        p('表中时间单位为周期。两列收益均相对轮转与总量策略共同选出的 0123 计算。平均行先对周期取等权均值，再计算时间缩短比例。'),
        table(part1,[25,31,32,27,27,28]),
        p('正向调度时，原时序策略选 2301，比事后最优慢 2 周期。反向调度时选 3012，比并列最优的 2301、3201 慢 47 周期。固定使用 2301 和逐调度选最优的均值只差 1 周期。'),
        h2('3.2　P=2 与 P=5 的八组配对验证'),
        p('先保存逐 flit 模型的预测，再运行 gem5 验证。每一行均与同方向、同放置的 P=1 实测值配对。收益为（P=1 实测值 − 新实测值）÷ P=1 实测值。误差率为预测与新实测值之差的绝对值除以新实测值。两者均以百分数表示。'),
        table(part2,[17,19,12,26,25,22,21,28]),
        fig(error,'图 4　横轴按调度方向、请求间隔和放置分组。蓝线表示收齐时间预测误差率，柱子表示实测收益。'),
        p(f'正向 P=5 时，{hi.placement} 从 {hi.base} 降到 {hi.actual} 周期，{lo.placement} 从 {lo.base} 增至 {lo.actual} 周期。后者的收益为 {signed(lo.benefit)}。模型准确预测了这次变慢。8 个误差率均为 0%，无法据此拟合收益随收齐时间预测误差率变化的曲线。'),
        ('break',),
        h1('4. 预测误差率与收益'),
        h2('4.1　模型能否预测指定配置的收齐时间？'),
        p('8 组冻结验证各核对 588 个包头时刻、2,940 个 flit 接收时刻和 12 条流的完成时刻。逐 flit 模型的收齐时间平均绝对误差与最大绝对误差均为 0 周期。另有 48 次 P=1 回测和 6 次微基准回测，收齐时间也全部吻合。原整包模型在正反向 P=1 下的平均绝对误差分别为 303.33 和 297.67 周期。'),
        h2('4.2　如果预测错了调度方向，收益如何变化？'),
        p(f'取图 4 中 P=2 的六组实测。三个候选里，固定 {d.fixed_id} 的两方向均值最小。按预测方向选择时，正向用 {fwd}，反向用 {rev}。方向判断错误时，策略会使用另一方向的放置。'),
        table(choice,[29,40,40,26,35]),
        p(f'设正反向等权，两方向误判概率同为 q。按实测值加权，期望时间为 {d.right:g} × (1 − q) + {d.wrong:g} × q = {d.right:g} + {delta:g}q 周期。相对固定 {d.fixed_id} 的期望收益为 ({d.fixed-d.right:g} − {delta:g}q) ÷ {d.fixed:g} × 100%。'),
        fig(curve,f'图 5　方向误判率与期望收益。折线由表中实测周期加权推算。没有新增带噪声的仿真。'),
        p(f'当 q = {d.fixed-d.right:g}/{delta:g} ≈ {d.threshold:.2%} 时，两种方案平均用时相同。若等概率猜测方向，q=50%，期望用时为 {d.expected(.5):g} 周期，收益为 {signed(d.benefit(.5))}。这一交点仅适用于上述方向误判假设。'),
        h1('5. 结论与限制'),
        p(f'在已测组合中，固定 P=2、按方向调整放置，平均耗时减少 {d.fixed-d.right:g} 周期（{d.benefit(0):.2f}%）。联合调整放置与间隔，均值为 {d.joint:g} 周期，相对固定方案缩短 {gain(d.fixed,d.joint):.2f}%，较只调整放置再省 {d.right-d.joint:g} 周期（{gain(d.right,d.joint):.2f}%）。'),
        p('8 组验证只覆盖选定组合。方向误判率衡量选错调度的概率，收齐时间误差率衡量指定配置的预测偏差。前者的收益归零点不能用作后者的容许误差。'),
        note('数据来源　results_s16_v1/results.csv、pacing_v1/registered_plan.json、pacing_v1/comparison.csv、pacing_v1/verified_runs/results.csv、model_v1/replay.json。'),
    ]


def make_markdown(blocks):
    chunks = []
    for tag,*values in blocks:
        if tag == 'table':
            data = values[0]
            separator = ['---'] + ['---:']*(len(data[0])-1)
            chunks.append('\n'.join('| '+' | '.join(row)+' |' for row in [data[0],separator,*data[1:]]))
        elif tag == 'figure':
            path, caption, width = values
            chunks.append(f'![{caption}]({path.relative_to(BASE).as_posix()})\n\n*{caption}*')
        elif tag != 'break':
            chunks.append({'title':'# ', 'h1':'## ', 'h2':'### '}.get(tag,'')+values[0])
    path = BASE / (NAME+'.md')
    path.write_text('\n\n'.join(chunks)+'\n', encoding='utf-8')
    return path


def build_pdf(blocks):
    """Create a readable CJK PDF with the same conclusions and embedded figures."""
    from reportlab.lib import colors
    from reportlab.lib.enums import TA_CENTER
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
    from reportlab.lib.units import mm
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont
    from reportlab.platypus import (BaseDocTemplate, Frame, Image as RLImage,
                                    PageTemplate, Paragraph, Spacer, Table, TableStyle,
                                    PageBreak, KeepTogether)
    from reportlab.lib.colors import HexColor

    pdf_dir = BASE / 'output' / 'pdf'
    pdf_dir.mkdir(parents=True, exist_ok=True)
    pdf_path = pdf_dir / 'resnet50_placement_timing_report.pdf'
    pdfmetrics.registerFont(TTFont('CJK', FONT_REG))
    pdfmetrics.registerFont(TTFont('CJKB', FONT_BOLD))
    pdfmetrics.registerFontFamily('CJK', normal='CJK', bold='CJKB')
    styles = getSampleStyleSheet()
    body = ParagraphStyle('body', parent=styles['BodyText'], fontName='CJK', fontSize=9.6, wordWrap='CJK',
                          leading=15, textColor=HexColor('#224153'), spaceAfter=6)
    h1 = ParagraphStyle('h1', parent=styles['Heading1'], fontName='CJKB', fontSize=18,
                        leading=23, textColor=HexColor('#123B51'), spaceBefore=10, spaceAfter=8)
    h2 = ParagraphStyle('h2', parent=styles['Heading2'], fontName='CJKB', fontSize=13,
                        leading=17, textColor=HexColor('#087968'), spaceBefore=8, spaceAfter=5)
    title_style = ParagraphStyle('title', parent=h1, fontSize=21, leading=29, alignment=TA_CENTER,
                                 spaceAfter=12)
    small = ParagraphStyle('small', parent=body, fontSize=8.3, leading=12, textColor=HexColor('#4C6574'))

    def para(txt, style=body):
        safe = txt.replace('&', '&amp;').replace('<', '&lt;').replace('>', '&gt;')
        safe = safe.replace('&lt;b&gt;', '<b>').replace('&lt;/b&gt;', '</b>')
        return Paragraph(safe.replace('\n', '<br/>'), style)

    def image(path, width=170*mm):
        with Image.open(path) as im:
            ratio = im.height / im.width
        return RLImage(str(path), width=width, height=width*ratio)

    def table(data, widths=None):
        cell = ParagraphStyle('cell',parent=small,alignment=TA_CENTER,fontSize=8.5,
                              textColor=HexColor(NAVY), spaceAfter=0)
        th = ParagraphStyle('th',parent=cell,fontName='CJKB',textColor=colors.white)
        t = Table([[para(str(x),cell if i else th) for x in row]
                   for i, row in enumerate(data)], colWidths=widths, repeatRows=1)
        t.setStyle(TableStyle([
            ('BACKGROUND', (0,0), (-1,0), HexColor('#123B51')),
            ('TEXTCOLOR', (0,0), (-1,0), colors.white),
            ('BACKGROUND', (0,1), (-1,-1), HexColor('#F4F8FA')),
            ('ROWBACKGROUNDS', (0,1), (-1,-1), [HexColor('#F4F8FA'), colors.white]),
            ('GRID', (0,0), (-1,-1), .35, HexColor('#D6E3E8')),
            ('VALIGN', (0,0), (-1,-1), 'MIDDLE'),
            ('LEFTPADDING', (0,0), (-1,-1), 5), ('RIGHTPADDING', (0,0), (-1,-1), 5),
            ('TOPPADDING', (0,0), (-1,-1), 4), ('BOTTOMPADDING', (0,0), (-1,-1), 4),
        ]))
        return t

    doc = BaseDocTemplate(str(pdf_path), pagesize=A4, rightMargin=16*mm, leftMargin=16*mm,
                          topMargin=15*mm, bottomMargin=15*mm, title='ResNet-50 Split-K placement and timing report')
    frame = Frame(doc.leftMargin, doc.bottomMargin, doc.width, doc.height, id='normal')
    def header_footer(canvas, doc):
        canvas.saveState()
        canvas.setStrokeColor(HexColor('#D6E3E8'))
        canvas.line(doc.leftMargin, A4[1]-11*mm, A4[0]-doc.rightMargin, A4[1]-11*mm)
        canvas.setFont('CJK', 7.5)
        canvas.setFillColor(HexColor('#4C6574'))
        canvas.drawString(doc.leftMargin, 8*mm, 'gem5 25.1.0.1 / Garnet / ResNet-50 Split-K')
        canvas.drawRightString(A4[0]-doc.rightMargin, 8*mm, str(doc.page))
        canvas.restoreState()
    doc.addPageTemplates([PageTemplate(id='main', frames=frame, onPage=header_footer)])

    sub = ParagraphStyle('sub',parent=body,alignment=TA_CENTER,textColor=HexColor(TEAL),spaceAfter=12)
    lookup = {'title':title_style,'sub':sub,'h1':h1,'h2':h2,'body':body,'note':small}
    story = [Spacer(1, 7*mm)]
    for tag,*values in blocks:
        if tag == 'break':
            story.append(PageBreak())
        elif tag == 'table':
            story.extend([table(values[0],[width*mm for width in values[1]]),Spacer(1,7)])
        elif tag == 'figure':
            path,caption,width = values
            story.append(KeepTogether([image(path,width*mm), Spacer(1,3),para(caption,small)]))
        elif tag == 'title':
            story.append(para(values[0].replace('Split-K ', 'Split-K\n'),title_style))
        else:
            story.append(para(values[0],lookup[tag]))
    doc.build(story)
    return pdf_path


def main():
    rows,d,policies = load_results()
    OUT.mkdir(parents=True,exist_ok=True)
    figures = (make_strategy_figure(rows,d,policies),make_error_gain_figure(rows),
               make_sensitivity_figure(d))
    save_data(rows,d)
    blocks = document(rows,d,policies,*figures)
    print('Matched validation cases:',len(rows))
    print('Direction error break-even:',f'{d.threshold:.4%}')
    print('PDF:',build_pdf(blocks))
    print('Markdown:',make_markdown(blocks))
    print('Figures and CSV:',OUT)


if __name__ == '__main__':
    main()
