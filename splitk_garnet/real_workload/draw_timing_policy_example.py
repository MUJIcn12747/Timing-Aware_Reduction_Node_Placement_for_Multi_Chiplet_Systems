"""Draw the F0 k=8 timing-placement example using recorded schedule values."""
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont

BASE = Path(__file__).resolve().parent
OUT = BASE / 'figures' / 'timing_policy'
OUT.mkdir(parents=True, exist_ok=True)
FONT_REGULAR = Path('C:/Windows/Fonts/msyh.ttc')
FONT_BOLD = Path('C:/Windows/Fonts/msyhbd.ttc')
if not FONT_REGULAR.exists():
    FONT_REGULAR = Path('C:/Windows/Fonts/msyh.ttf')
if not FONT_BOLD.exists():
    FONT_BOLD = FONT_REGULAR

S = 2
W, H = 1500, 1010
NAVY = '#102F42'
TEXT = '#294A5B'
MUTED = '#607B89'
TEAL = '#087968'
BLUE = '#176C9B'
ORANGE = '#B44C15'
PALE = '#F1F6F8'
GRID = '#D3E0E5'
WHITE = '#FFFFFF'
im = Image.new('RGB', (W*S, H*S), WHITE)
d = ImageDraw.Draw(im)


def font(size, bold=False):
    return ImageFont.truetype(str(FONT_BOLD if bold else FONT_REGULAR), size*S)


def text(x, y, value, size=22, color=TEXT, bold=False, anchor='la'):
    d.text((x*S, y*S), value, fill=color, font=font(size, bold), anchor=anchor)


def box(x, y, w, h, fill=PALE, radius=16, outline=None, width=1):
    d.rounded_rectangle((x*S, y*S, (x+w)*S, (y+h)*S), radius*S,
                        fill=fill, outline=outline, width=width*S)


def line(x1, y1, x2, y2, fill=GRID, width=2):
    d.line((x1*S, y1*S, x2*S, y2*S), fill=fill, width=width*S)


def arrow(x1, y1, x2, y2, fill=TEAL, width=4):
    line(x1, y1, x2, y2, fill, width)
    d.polygon([(x2*S, y2*S), ((x2-13)*S, (y2-7)*S), ((x2-13)*S, (y2+7)*S)], fill=fill)


# Header
text(54, 42, 'F0 / k=8：时序放置如何得到 1230', 34, NAVY, True)
text(56, 91, '输入是四个输出块在四个 Chiplet 上的计划就绪周期', 20, MUTED)

# Readiness matrix
box(45, 130, 1410, 344, WHITE, 14, GRID, 1)
text(74, 164, '1  计算就绪跨度', 25, NAVY, True)
text(1408, 164, '单位：周期', 17, MUTED, anchor='ra')
headers = ['输出块', 'Chiplet 0', 'Chiplet 1', 'Chiplet 2', 'Chiplet 3', '跨度 Δ', '最晚就绪']
xs = [105, 315, 505, 695, 885, 1100, 1300]
for x, h in zip(xs, headers):
    text(x, 211, h, 18, MUTED, True, 'mm')
line(72, 233, 1425, 233, GRID, 2)
values = [
    ('C0', [0, 816, 592, 296], 816, '片 1'),
    ('C1', [224, 0, 816, 520], 816, '片 2'),
    ('C2', [520, 296, 72, 816], 744, '片 3'),
    ('C3', [816, 592, 368, 72], 744, '片 0'),
]
for ri, (block, row, span, latest) in enumerate(values):
    y = 271 + ri*47
    if ri % 2 == 0:
        box(70, y-22, 1358, 42, PALE, 8)
    text(xs[0], y, block, 20, NAVY, True, 'mm')
    for c, value in enumerate(row):
        color = TEAL if value == max(row) else TEXT
        text(xs[c+1], y, str(value), 20, color, value == max(row), 'mm')
    text(xs[5], y, str(span), 20, ORANGE if span > 560 else TEXT, span > 560, 'mm')
    text(xs[6], y, latest, 19, TEAL, True, 'mm')

# Trigger step
box(45, 505, 1410, 136, '#EAF5F2', 14)
text(74, 544, '2  判断时间差是否足够大', 25, NAVY, True)
text(75, 591, '最大块包数 Smax = 56，单包 F = 5 Flit', 19, TEXT)
text(755, 562, 'T = 2 × F × Smax = 560 周期', 24, TEAL, True, 'mm')
text(1408, 593, 'max(744, 744) > 560  →  进入时序分支', 20, ORANGE, True, 'ra')

# Two candidate results
text(70, 699, '3  枚举 24 种一一分配，尽量把晚就绪部分和留在本地', 25, NAVY, True)
box(45, 732, 685, 225, '#EAF5F2', 14)
box(770, 732, 685, 225, '#F4F6F7', 14)
text(78, 774, '时序选择  1230', 25, TEAL, True)
text(78, 816, 'C0→1   C1→2   C2→3   C3→0', 21, TEXT, True)
text(78, 856, '本地就绪：816、816、816、816', 20, TEXT)
text(78, 904, '预测 / gem5 收齐：1,076 周期', 21, TEAL, True)
text(803, 774, '静态回退  2301', 25, NAVY, True)
text(803, 816, 'C0→2   C1→3   C2→0   C3→1', 21, TEXT, True)
text(803, 856, '本地就绪：592、520、520、592', 20, TEXT)
text(803, 904, '预测 / gem5 收齐：1,194 周期', 21, ORANGE, True)
text(750, 965, '差值 118 周期。就绪时间和用于决策，收齐周期来自独立网络模型与 Garnet 实测。', 18, MUTED, anchor='mm')

im.save(OUT / 'f0_timing_policy.png', optimize=True)
print(OUT / 'f0_timing_policy.png')
