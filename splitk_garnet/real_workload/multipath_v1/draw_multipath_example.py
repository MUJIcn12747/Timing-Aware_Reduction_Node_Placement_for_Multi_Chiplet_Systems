"""Draw two equal-cost shortest routes on the existing 4x4 Mesh_XY."""
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont

HERE = Path(__file__).resolve().parent
OUT = HERE/'figures'
OUT.mkdir(exist_ok=True)
S = 2
W, H = 1250, 820
im = Image.new('RGB', (W*S, H*S), '#FFFFFF')
d = ImageDraw.Draw(im)
regular = Path('C:/Windows/Fonts/msyh.ttc')
bold = Path('C:/Windows/Fonts/msyhbd.ttc')
if not regular.exists():
    regular = Path('C:/Windows/Fonts/msyh.ttf')
if not bold.exists():
    bold = regular


def f(size, strong=False):
    return ImageFont.truetype(str(bold if strong else regular), size*S)


def text(x, y, value, size=22, color='#294A5B', strong=False, anchor='mm'):
    d.text((x*S,y*S), value, fill=color, font=f(size,strong), anchor=anchor)


def line(a,b,color,width=4):
    d.line((a[0]*S,a[1]*S,b[0]*S,b[1]*S), fill=color, width=width*S)


text(625,45,'同一源目对的两条最短路径',34,'#102F42',True)
text(625,92,'TABLE 路由可在距离目的地仍最短的下一跳中选择',20,'#607B89')

origin_x, origin_y, gap = 365, 155, 140
nodes={}
for y in range(4):
    for x in range(4):
        rid=4*y+x
        nodes[rid]=(origin_x+x*gap,origin_y+y*gap)
        if x<3: line(nodes.get(rid,(origin_x+x*gap,origin_y+y*gap)),
                     (origin_x+(x+1)*gap,origin_y+y*gap),'#D3E0E5',2)
        if y<3: line((origin_x+x*gap,origin_y+y*gap),
                     (origin_x+x*gap,origin_y+(y+1)*gap),'#D3E0E5',2)

route_x_then_y=[0,1,2,6,10]
route_y_then_x=[0,4,8,9,10]
colors=['#176C9B','#B44C15']
for route,color in zip((route_x_then_y,route_y_then_x),colors):
    for a,b in zip(route,route[1:]):
        line(nodes[a],nodes[b],color,6)

for rid,(x,y) in nodes.items():
    if rid in (0,10):
        d.ellipse(((x-30)*S,(y-30)*S,(x+30)*S,(y+30)*S),fill='#087968',outline='#FFFFFF',width=3*S)
        text(x,y,str(rid),20,'#FFFFFF',True)
    else:
        d.ellipse(((x-24)*S,(y-24)*S,(x+24)*S,(y+24)*S),fill='#FFFFFF',outline='#8299A5',width=2*S)
        text(x,y,str(rid),17,'#294A5B')

text(850,208,'源 router 0  →  目的 router 10',22,'#102F42',True,'la')
text(850,267,'路径 A：0 → 1 → 2 → 6 → 10',20,colors[0],True,'la')
text(850,310,'X 后 Y，共 4 跳',18,'#607B89',False,'la')
text(850,382,'路径 B：0 → 4 → 8 → 9 → 10',20,colors[1],True,'la')
text(850,425,'Y 后 X，共 4 跳',18,'#607B89',False,'la')
text(850,522,'每条路径代价均为',18,'#607B89',False,'la')
text(850,570,'2 × 1 + 2 × 2 = 6',24,'#102F42',True,'la')
text(625,720,'图中加粗路径用于展示。实际 TABLE 路由可产生更多交错的最短路径。',18,'#607B89')
text(625,763,'每个 Flit 仍走单一路径；多路径指不同数据包可以选到不同路径。',18,'#607B89')

path=OUT/'mesh_xy_equal_cost_routes.png'
im.save(path,optimize=True)
print(path)
