"""Two static SVG figures for the project notes. Only the standard library is needed."""
import csv
from pathlib import Path
from xml.etree import ElementTree as ET

HERE = Path(__file__).resolve().parent
ink, subdued, grid = '#113247','#465E6E','#DCE6EB'
blue,orange = '#10678C','#BB4B1F'


def table(path):
    with (HERE/path).open(encoding='utf-8',newline='') as f:
        return list(csv.DictReader(f))


def start(title, subtitle):
    svg=ET.Element('svg',xmlns='http://www.w3.org/2000/svg',viewBox='0 0 980 435',
                   width='980',height='435',role='img')
    ET.SubElement(svg,'title').text=title
    ET.SubElement(svg,'rect',width='980',height='435',fill='white')
    label(svg,38,40,title,24,weight='bold')
    label(svg,38,72,subtitle,16,subdued)
    return svg


def label(svg,x,y,text,size=15,color=ink,anchor='start',weight='normal'):
    ET.SubElement(svg,'text',x=str(x),y=str(y),fill=color,
                  **{'text-anchor':anchor,'font-size':str(size),'font-weight':weight,
                     'font-family':'Arial, Microsoft YaHei, Noto Sans CJK SC, sans-serif'}).text=str(text)


def line(svg,pts,color,width=1):
    ET.SubElement(svg,'polyline',points=' '.join(f'{x:.2f},{y:.2f}' for x,y in pts),
                  stroke=color,fill='none',**{'stroke-width':str(width),'stroke-linejoin':'round'})


def axes(svg,xs,ys,x,y,xtitle,ytitle):
    for v in ys:
        line(svg,[(90,y(v)),(844,y(v))],grid)
        label(svg,76,y(v)+5,v,14,subdued,'end')
    for v in xs:
        label(svg,x(v),376,v,14,subdued,'middle')
    label(svg,465,410,xtitle,16,ink,'middle')
    label(svg,38,108,ytitle,14,subdued)


def save(svg,name):
    ET.ElementTree(svg).write(HERE/name,encoding='utf-8',xml_declaration=True)
    ET.parse(HERE/name)


def gaps():
    svg=start('实测  |  三源汇聚时，接收空隙出现的时间不同',
              '每个来源发 56 包，目的节点共接收 840 个 flit。只累计首次到末次接收之间的空闲周期。')
    data=table('calibration_v1/receive_cycles.csv')
    x,y=lambda n:90+(n-14)*754/911,lambda n:350-n*2.8
    axes(svg,[14,150,300,450,600,750,925],[0,20,40,60,80],x,y,'仿真周期','累计空闲周期')
    for period,color,offset in [(1,blue,-3),(16,orange,10)]:
        rows=[r for r in data if r['scenario']=='cal_three_sources_p'+str(period) and int(r['cycle'])>=14]
        pts=[]
        count=0
        for r in rows:
            count+=1-int(r['received_flits'])
            pts.append((x(int(r['cycle'])),y(count)))
        line(svg,pts,color,2.8)
        label(svg,857,y(count)+offset,f'P={period}  ·  {count}',15,color,weight='bold')
    label(svg,x(614)-15,329,'第 614 周期出现第一次空隙',14,blue,'end')
    line(svg,[(x(614)-12,332),(x(614),348)],blue)
    save(svg,'calibration_v1/gaps.svg')


def reversal():
    svg=start('模型预测  |  正向调度中，两种放置的快慢顺序随发包间隔反转',
              'P=1 的两点已由 gem5 实测。其他间隔为模型预测，折线只连接离散候选，尚待新仿真验证。')
    rows=table('model_v1/pacing_predictions.csv')
    x,y=lambda n:90+(n-1)*754/15,lambda n:350-(n-850)*1.32
    axes(svg,list(range(1,17)),[850,890,930,970,1010],x,y,
         '每源发包间隔 P（周期）','整批收齐周期')
    for p,color in [('0132',blue),('1302',orange)]:
        pts=[(x(int(r['period'])),y(int(r['model_cycles']))) for r in rows
             if r['phase']=='cyclic' and r['placement']==p]
        line(svg,pts,color,2.5)
        for i,(a,b) in enumerate(pts):
            ET.SubElement(svg,'circle',cx=str(a),cy=str(b),r='4',stroke=color,fill=color if i==0 else 'white',
                          **{'stroke-width':'2'})
            if i in (0,4):
                label(svg,a+9,b-10,round(850+(350-b)/1.32),15,color,weight='bold')
        label(svg,858,pts[-1][1]+(14 if p=='0132' else 0),p,16,color,weight='bold')
    save(svg,'model_v1/reversal.svg')


if __name__=='__main__':
    gaps()
    reversal()
