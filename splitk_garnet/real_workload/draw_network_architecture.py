"""Draw figures for the measured Garnet mesh architecture."""
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont

BASE = Path(__file__).resolve().parent
OUT = BASE / 'figures' / 'network_architecture'
OUT.mkdir(parents=True, exist_ok=True)
FONT = 'C:/Windows/Fonts/msyh.ttc'
FONT_B = 'C:/Windows/Fonts/msyhbd.ttc'
NAVY = '#17384d'
INK = '#203b4c'
MUTED = '#526c7d'
BLUE = '#5b8fb4'
BLUE_FADE = '#eaf3f8'
ORANGE = '#c96a37'
ORANGE_FADE = '#fff0e8'
TEAL = '#0d8578'
TEAL_FADE = '#e6f5f2'
GRID = '#d5e1e6'
WHITE = '#ffffff'
BG = '#f7fafb'
CHIP = ['#e9f3fb', '#eff7ed', '#f4eefb', '#fff3e9']


def font(size, bold=False):
    return ImageFont.truetype(FONT_B if bold else FONT, size)


def txt(draw, xy, s, size=24, fill=INK, bold=False, anchor='mm'):
    draw.text(xy, s, font=font(size, bold), fill=fill, anchor=anchor)


def rounded(draw, box, fill, outline=None, radius=18, width=2):
    draw.rounded_rectangle(box, radius=radius, fill=fill, outline=outline, width=width)


def arrow(draw, start, end, color, width=7, head=17):
    draw.line([start, end], fill=color, width=width)
    import math
    dx, dy = end[0]-start[0], end[1]-start[1]
    m = math.hypot(dx, dy)
    ux, uy = dx/m, dy/m
    px, py = -uy, ux
    b1 = (end[0]-head*ux+head*.58*px, end[1]-head*uy+head*.58*py)
    b2 = (end[0]-head*ux-head*.58*px, end[1]-head*uy-head*.58*py)
    draw.polygon([end, b1, b2], fill=color)


def topology():
    im = Image.new('RGB', (1700, 1120), WHITE)
    d = ImageDraw.Draw(im)
    txt(d, (70, 55), '实验中的片上互连：四片芯粒组成的 4 × 4 Mesh', 39, NAVY, True, 'lm')
    txt(d, (72, 108), '路由器按行优先编号。每个 2 × 2 区域代表一个 Chiplet，彩色粗线标出 XY 路径。', 23, MUTED, False, 'lm')

    xs = [180, 330, 480, 630]
    ys = [205, 345, 485, 625]
    colors = CHIP
    # Four logical chiplet regions, with modest gaps to make boundaries visible.
    for chip in range(4):
        row, col = divmod(chip, 2)
        x0, x1 = xs[col*2]-69, xs[col*2+1]+69
        y0, y1 = ys[row*2]-67, ys[row*2+1]+67
        rounded(d, (x0, y0, x1, y1), colors[chip], '#b9cbd5', 23, 2)
        txt(d, (x0+15, y0+4), f'Chiplet {chip}', 20, NAVY, True, 'la')

    # Each undirected neighbor pair is drawn once. There are two directed links per pair.
    for r in range(4):
        for c in range(4):
            n = 4*r+c
            if c < 3:
                m = n+1
                is_cross = (c == 1)
                d.line((xs[c]+34, ys[r], xs[c+1]-34, ys[r]), fill=ORANGE if is_cross else BLUE, width=9)
            if r < 3:
                m = n+4
                is_cross = (r == 1)
                d.line((xs[c], ys[r]+34, xs[c], ys[r+1]-34), fill=ORANGE if is_cross else BLUE, width=9)

    # Example 1 -> 14, XY means move horizontally to column 2, then vertically.
    path = [1, 2, 6, 10, 14]
    centers = {4*r+c: (xs[c], ys[r]) for r in range(4) for c in range(4)}
    for a, b in zip(path, path[1:]):
        p, q = centers[a], centers[b]
        import math
        dx, dy = q[0]-p[0], q[1]-p[1]
        m = math.hypot(dx, dy)
        q1 = (q[0]-40*dx/m, q[1]-40*dy/m)
        p1 = (p[0]+40*dx/m, p[1]+40*dy/m)
        arrow(d, p1, q1, TEAL, 8, 20)

    chiplet_nodes = ((0, 1, 4, 5), (2, 3, 6, 7), (8, 9, 12, 13), (10, 11, 14, 15))
    block_for_router = {node: block for group in chiplet_nodes for block, node in enumerate(group)}
    for n, (x, y) in centers.items():
        if n in path:
            d.ellipse((x-37, y-37, x+37, y+37), fill=TEAL, outline=WHITE, width=4)
            fg = WHITE
        else:
            d.ellipse((x-34, y-34, x+34, y+34), fill=WHITE, outline=NAVY, width=4)
            fg = NAVY
        txt(d, (x, y-7), str(n), 24, fg, True)
        txt(d, (x, y+20), f'C{block_for_router[n]}', 15, fg, True)

    # XY coordinates.
    for r, y in enumerate(ys):
        txt(d, (93, y), f'y={r}', 16, MUTED, False, 'rm')

    # Right-hand explanation panel.
    rounded(d, (825, 155, 1645, 730), BG, '#d8e4e8', 24, 2)
    txt(d, (865, 195), '拓扑与路由', 28, NAVY, True, 'lm')
    details = [
        '16 个路由器，按 4 行 × 4 列排列',
        '24 对相邻路由器连接，每对双向独立',
        '合计 48 条单向内部链路',
        '每个 Chiplet 占 2 × 2 个路由器',
        '片内相邻链路 1 周期，跨片边界 4 周期',
        '每条方向链路宽 128 bit，即 16 B / cycle',
    ]
    y = 250
    for s in details:
        d.ellipse((870, y-7, 884, y+7), fill=TEAL)
        txt(d, (905, y), s, 20, INK, False, 'lm')
        y += 46
    d.line((860, 540, 1608, 540), fill=GRID, width=2)
    txt(d, (865, 574), '示例：router 1 → router 14', 23, NAVY, True, 'lm')
    txt(d, (865, 615), '1 → 2 → 6 → 10 → 14', 24, TEAL, True, 'lm')
    txt(d, (865, 657), '先沿 X 轴到目标列，再沿 Y 轴到目标行。', 19, MUTED, False, 'lm')
    txt(d, (865, 695), '示例链路延迟依次为 4、1、4、1 周期。', 19, MUTED, False, 'lm')

    # Endpoint note and legend.
    rounded(d, (825, 760, 1645, 1002), '#f2f6f8', '#d8e4e8', 20, 2)
    txt(d, (862, 797), '路由器周边连接', 24, NAVY, True, 'lm')
    txt(d, (862, 840), '每个路由器接一个 L1 侧控制器 / Sequencer 和一个目录控制器。', 19, INK, False, 'lm')
    txt(d, (862, 878), 'Garnet 配置共 32 条控制器—路由器外部连接，外链延迟 1 周期。', 19, INK, False, 'lm')
    # Legend samples.
    d.line((870, 930, 925, 930), fill=BLUE, width=9)
    txt(d, (940, 930), '片内链路：1 周期', 17, MUTED, False, 'lm')
    d.line((1190, 930, 1245, 930), fill=ORANGE, width=9)
    txt(d, (1260, 930), '跨片链路：4 周期', 17, MUTED, False, 'lm')
    arrow(d, (870, 971), (925, 971), TEAL, 7, 16)
    txt(d, (940, 971), '示例数据路径；每条相邻连接实际含两个方向', 17, MUTED, False, 'lm')
    txt(d, (825, 1050), 'Chiplet 分区是本实验对 Mesh 的逻辑映射，跨片延迟用链路参数表示。', 17, MUTED, False, 'lm')
    im.save(OUT/'mesh_topology.png', optimize=True)


def router_and_packet():
    im = Image.new('RGB', (1700, 1110), WHITE)
    d = ImageDraw.Draw(im)
    txt(d, (70, 55), '一个数据包怎样穿过 Garnet 网络', 39, NAVY, True, 'lm')
    txt(d, (72, 108), '从合成流量端点注入，拆成 Flit，在 Mesh 路由器中转发，并由信用信号约束缓冲占用。', 23, MUTED, False, 'lm')

    # End-to-end path.
    stages = [
        (55, 170, 290, 265, '#eaf3fb', '流量发生器', '16 个 GarnetSyntheticTraffic\n按实验计划发包'),
        (350, 170, 590, 265, '#eff7ed', 'Ruby L1 端点', 'Tester 接入 Sequencer\n并进入 Garnet 网络接口'),
        (650, 170, 900, 265, '#f2eefb', '4 × 4 Mesh', '16 个路由器\nXY 确定性路由'),
        (960, 170, 1200, 265, '#fff3e9', '目标目录端点', '消息从目标路由器\n送至目录控制器'),
        (1260, 170, 1645, 265, '#f4f7f8', '实验测量范围', '记录 Flit 到达与整批收齐\n不模拟完整推理程序'),
    ]
    for x0,y0,x1,y1,fc,title,desc in stages:
        rounded(d,(x0,y0,x1,y1),fc,'#c8d9e0',18,2)
        txt(d,((x0+x1)//2,y0+28),title,21,NAVY,True)
        for i,line in enumerate(desc.split('\n')):
            txt(d,((x0+x1)//2,y0+65+i*26),line,16,INK)
    for x0,x1 in [(292,346),(592,646),(902,956),(1202,1256)]:
        arrow(d,(x0,217),(x1,217),TEAL,5,14)
    txt(d,(520,282),'外部链路 1 cycle',15,MUTED)
    txt(d,(825,282),'内部 Mesh links',15,MUTED)
    txt(d,(1080,282),'外部链路 1 cycle',15,MUTED)

    # Router detailed function.
    rounded(d,(55,335,1645,760),'#f8fbfc','#ccdce2',22,2)
    txt(d,(85,370),'路由器内部：分组、仲裁与转发',26,NAVY,True,'lm')
    # Input buffer bank.
    rounded(d,(90,420,405,670),BLUE_FADE,'#9dbaca',18,2)
    txt(d,(247,450),'输入端口缓冲',22,NAVY,True)
    txt(d,(247,482),'3 vnet × 4 VC = 12 / port',16,MUTED)
    for i in range(4):
        rounded(d,(128,510+i*34,366,536+i*34),WHITE,'#bfd0d9',8,1)
        txt(d,(247,523+i*34),f'VC {i}',16,INK,False)
    txt(d,(247,652),'data VC 深度 4；ctrl VC 深度 1',15,MUTED)

    # Router functions grouped, with note that they are modeled stages, not all a cycle.
    funcs=[
        (455,430,660,635,'路由计算','依据目标坐标\n选下一方向'),
        (715,430,920,635,'VC / 交换仲裁','选择可用 VC\n协调多个输入'),
        (975,430,1180,635,'Crossbar','把获准 Flit\n接到输出端口'),
        (1235,430,1470,635,'输出端口','等待下游信用\n再发送 Flit'),
    ]
    for x0,y0,x1,y1,title,desc in funcs:
        rounded(d,(x0,y0,x1,y1),TEAL_FADE,'#98c9c1',17,2)
        txt(d,((x0+x1)//2,y0+50),title,21,NAVY,True)
        for i,line in enumerate(desc.split('\n')):
            txt(d,((x0+x1)//2,y0+103+i*29),line,17,INK)
    for a,b in [(405,455),(660,715),(920,975),(1180,1235)]:
        arrow(d,(a,535),(b,535),TEAL,5,14)
    # Credit feedback path.
    d.line([(1370,635),(1370,710),(820,710),(820,638)],fill=ORANGE,width=5)
    arrow(d,(820,710),(820,638),ORANGE,5,14)
    rounded(d,(675,682,1485,738),ORANGE_FADE,None,12,1)
    txt(d,(1080,710),'下游缓冲释放后返还 credit，更新本 router 的输出 VC',17,ORANGE,True)
    txt(d,(1550,450),'本配置',18,NAVY,True)
    txt(d,(1550,488),'router latency',17,NAVY,True)
    txt(d,(1550,522),'= 1 cycle',18,NAVY,True)
    txt(d,(1550,590),'路由、VC 选择与仲裁',14,MUTED)
    txt(d,(1550,615),'按 Garnet 模型流水',14,MUTED)

    # Packet layout.
    rounded(d,(55,805,1645,1040),'#f4f7f9','#d8e2e6',20,2)
    txt(d,(90,840),'本实验数据包',24,NAVY,True,'lm')
    txt(d,(90,885),'64 B 载荷 + 8 B 头部 = 72 B；每 Flit 16 B',18,INK,False,'lm')
    txt(d,(90,924),'ceil(72 / 16) = 5 Flit',20,TEAL,True,'lm')
    labels=['Head','Body','Body','Body','Tail']
    x0=620
    for i,name in enumerate(labels):
        x=x0+i*178
        rounded(d,(x,875,x+160,945),TEAL if i in (0,4) else BLUE_FADE,
                TEAL if i in (0,4) else '#a8c1cf',12,2)
        txt(d,(x+80,910),name,18,WHITE if i in (0,4) else NAVY,True)
        txt(d,(x+80,967),'16 B',15,MUTED)
    txt(d,(620,1010),'一个方向链路每周期至多传一个 16 B Flit；1 / 4 周期表示链路延迟，不是带宽倍率。',17,MUTED,False,'lm')
    im.save(OUT/'packet_and_router.png', optimize=True)


if __name__ == '__main__':
    topology()
    router_and_packet()
    print(OUT)
