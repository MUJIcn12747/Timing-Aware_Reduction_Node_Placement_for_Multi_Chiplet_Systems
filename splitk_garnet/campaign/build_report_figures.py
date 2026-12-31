#!/usr/bin/env python3
"""Create publication-style SVG figures from the recorded Garnet experiments."""
from collections import Counter, defaultdict
import csv
import json
from pathlib import Path
import statistics
import sys
from xml.sax.saxutils import escape


HERE = Path(__file__).resolve().parent
PROJECT = HERE.parent
FIGURES = HERE / "figures"
sys.path.insert(0, str(PROJECT))

from strategy import predict, volume_score  # noqa: E402
from sweep import CORE_FILES, digest  # noqa: E402


NAVY = "#0E2841"
BLUE = "#156082"
ORANGE = "#E97132"
GREEN = "#196B24"
CYAN = "#0F9ED5"
MAGENTA = "#A02B93"
PALE_BLUE = "#EAF2F6"
PALE_ORANGE = "#FBEDE5"
PALE_GREEN = "#EAF2E8"
PALE_GRAY = "#E8E8E8"
GRID = "#D6DEE4"
GRAY = "#64727D"
WHITE = "#FFFFFF"
FONT = "Arial, 'Microsoft YaHei', 'DengXian', sans-serif"


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8"))


def read_csv(path):
    with path.open(encoding="utf-8-sig", newline="") as stream:
        return list(csv.DictReader(stream))


def svg_start(width, height, title, subtitle=""):
    subtitle_svg = text(48, 72, subtitle, 17, GRAY) if subtitle else ""
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" '
        f'viewBox="0 0 {width} {height}" role="img" aria-label="{escape(title)}">'
        f'<rect width="100%" height="100%" fill="{WHITE}"/>'
        f'<text x="48" y="42" font-family="{FONT}" font-size="25" font-weight="700" '
        f'fill="{NAVY}">{escape(title)}</text>{subtitle_svg}'
    )


def svg_end(parts):
    return "\n".join(parts) + "\n</svg>\n"


def text(x, y, value, size=15, color=NAVY, weight="400", anchor="start", family=FONT):
    return (f'<text x="{x}" y="{y}" text-anchor="{anchor}" font-family="{family}" '
            f'font-size="{size}" font-weight="{weight}" fill="{color}">{escape(str(value))}</text>')


def rect(x, y, w, h, fill, stroke="none", sw=1, rx=0):
    return (f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="{rx}" '
            f'fill="{fill}" stroke="{stroke}" stroke-width="{sw}"/>')


def line(x1, y1, x2, y2, color=GRID, sw=1, dash=None):
    dash_attr = f' stroke-dasharray="{dash}"' if dash else ""
    return (f'<line x1="{x1}" y1="{y1}" x2="{x2}" y2="{y2}" '
            f'stroke="{color}" stroke-width="{sw}"{dash_attr}/>')


def circle(cx, cy, radius, fill, stroke="none", sw=1):
    return (f'<circle cx="{cx}" cy="{cy}" r="{radius}" fill="{fill}" '
            f'stroke="{stroke}" stroke-width="{sw}"/>')


def save(name, parts):
    path = FIGURES / name
    path.write_text(svg_end(parts), encoding="utf-8")
    return path


def draw_architecture():
    width, height = 1280, 650
    p = [svg_start(width, height, "实验平台与 Split-K 通信模型",
                   "gem5 25.1.0.1 · Garnet 3.0 · Garnet_standalone · XY routing")]
    p += [text(58, 115, "4×4 mesh，每个 2×2 区域为一个 chiplet", 18, NAVY, "700")]
    x0, y0, cell = 76, 150, 112
    fills = [PALE_BLUE, PALE_ORANGE, PALE_GREEN, "#F2EAF3"]
    colors = [BLUE, ORANGE, GREEN, MAGENTA]
    for cy in range(2):
        for cx in range(2):
            idx = cy * 2 + cx
            xx = x0 + cx * 2 * cell
            yy = y0 + cy * 2 * cell
            p.append(rect(xx, yy, 2 * cell, 2 * cell, fills[idx], colors[idx], 2, 10))
            p.append(text(xx + 10, yy + 22, f"Chiplet {idx}", 14, colors[idx], "700"))
    # mesh links
    for row in range(4):
        for col in range(3):
            x1 = x0 + col * cell + 40
            x2 = x0 + (col + 1) * cell + 40
            yy = y0 + row * cell + 58
            p.append(line(x1, yy, x2, yy, "#8D9AA3", 2))
    for col in range(4):
        for row in range(3):
            xx = x0 + col * cell + 40
            y1 = y0 + row * cell + 58
            y2 = y0 + (row + 1) * cell + 58
            p.append(line(xx, y1, xx, y2, "#8D9AA3", 2))
    for node in range(16):
        row, col = divmod(node, 4)
        xx, yy = x0 + col * cell + 40, y0 + row * cell + 58
        p.append(circle(xx, yy, 22, WHITE, NAVY, 2))
        p.append(text(xx, yy + 5, f"{node}", 16, NAVY, "700", "middle"))
    # Chiplet seams and XY annotation
    seam_x = x0 + 2 * cell
    seam_y = y0 + 2 * cell
    p += [line(seam_x, y0, seam_x, y0 + 4 * cell, WHITE, 6),
          line(x0, seam_y, x0 + 4 * cell, seam_y, WHITE, 6)]
    p += [line(seam_x, y0, seam_x, y0 + 4 * cell, NAVY, 1, "7 6"),
          line(x0, seam_y, x0 + 4 * cell, seam_y, NAVY, 1, "7 6")]
    p.append(text(x0, y0 + 4 * cell + 38, "水平优先，再垂直（XY）", 14, GRAY))

    # right side: reduction flow
    rx0 = 620
    p.append(text(rx0, 130, "每个输出块的规约通信", 18, NAVY, "700"))
    for i in range(4):
        yy = 162 + i * 78
        p.append(text(rx0, yy + 25, f"块 {i}", 16, NAVY, "700"))
        for j in range(4):
            xx = rx0 + 72 + j * 82
            p.append(rect(xx, yy, 64, 42, fills[j], colors[j], 1.5, 6))
            p.append(text(xx + 32, yy + 26, f"P{j},{i}", 14, colors[j], "700", "middle"))
        p.append(text(rx0 + 430, yy + 26, "→", 23, GRAY, "700", "middle"))
        p.append(rect(rx0 + 456, yy, 120, 42, PALE_BLUE, BLUE, 1.5, 6))
        p.append(text(rx0 + 516, yy + 26, f"Reduce C{i}", 14, BLUE, "700", "middle"))
    p.append(text(rx0, 500, "每块 4 份部分和 · 1 份本地保留 · 3 份网络发送", 15, NAVY))
    p.append(text(rx0, 530, "全批 12 个前景包；每包 5 flits（64 B 数据 + 8 B 头）", 15, NAVY))
    p.append(text(rx0, 560, "片内链路 1 周期 · 跨 chiplet 链路 4 周期", 15, GRAY))
    return save("fig01_architecture.svg", p)


def draw_initial_sweep():
    data = read_json(PROJECT / "sweeps" / "all_placements" / "results.json")
    groups = defaultdict(Counter)
    for row in data:
        groups[int(row["peak_directed_link_flits"])][int(row["batch_cycles"])] += 1
    width, height = 1180, 520
    p = [svg_start(width, height, "256 种汇聚放置的静态通信结果",
                   "每种放置运行 1 次 · 每批 12 包 / 60 flits / 160 flit-hops")]
    chart_x, chart_y, chart_w, chart_h = 230, 150, 740, 275
    max_count = 144
    for tick in (0, 36, 72, 108, 144):
        yy = chart_y + chart_h - tick / max_count * chart_h
        p += [line(chart_x, yy, chart_x + chart_w, yy, GRID, 1),
              text(chart_x - 18, yy + 5, tick, 13, GRAY, anchor="end")]
    group_positions = {10: chart_x + 175, 20: chart_x + 540}
    cycle_colors = {31: BLUE, 32: CYAN, 33: ORANGE}
    for peak in (10, 20):
        x = group_positions[peak]
        y_cursor = chart_y + chart_h
        for cycle in sorted(groups[peak]):
            count = groups[peak][cycle]
            h = count / max_count * chart_h
            y_cursor -= h
            p.append(rect(x, y_cursor, 150, h, cycle_colors[cycle]))
            p.append(text(x + 75, y_cursor + h / 2 + 6,
                          f"{cycle} 周期 · {count} 种", 15, WHITE, "700", "middle"))
        p.append(text(x + 75, chart_y + chart_h + 32,
                      f"峰值 {peak} flits", 16, NAVY, "700", "middle"))
        total = sum(groups[peak].values())
        p.append(text(x + 75, chart_y + chart_h + 57,
                      f"{total} 种放置", 14, GRAY, anchor="middle"))
    p.append(text(48, chart_y + chart_h / 2, "放置数", 14, GRAY))
    # Legend
    lx, ly = 440, 468
    for idx, (cycle, color) in enumerate(sorted(cycle_colors.items())):
        x = lx + idx * 150
        p.append(rect(x, ly - 13, 18, 18, color))
        p.append(text(x + 28, ly + 1, f"{cycle} 周期", 14, NAVY))
    p.append(rect(90, 190, 150, 90, PALE_ORANGE, ORANGE, 1.5, 8))
    p.append(text(105, 220, "0000", 15, ORANGE, "700"))
    p.append(text(105, 246, "峰值 20 · 33 周期", 13, NAVY))
    p.append(rect(90, 300, 150, 90, PALE_BLUE, BLUE, 1.5, 8))
    p.append(text(105, 330, "0123", 15, BLUE, "700"))
    p.append(text(105, 356, "峰值 10 · 31 周期", 13, NAVY))
    p.append(text(1000, 190, "峰值可排除 112 个慢放置", 15, NAVY, "700"))
    p.append(text(1000, 228, "峰值为 10 的 144 个放置中", 14, GRAY))
    p.append(text(1000, 255, "仅 36 个达到 31 周期", 14, BLUE, "700"))
    p.append(text(1000, 310, "同一峰值仍有 1 周期差异", 14, ORANGE, "700"))
    return save("fig02_initial_sweep.svg", p)


def campaign_means():
    overlap = read_csv(HERE / "overlap" / "results.csv")
    error = read_csv(HERE / "error" / "results.csv")
    policies = ("round_robin", "volume", "temporal")
    gap_values = (0, 2, 4, 8, 12, 16, 24, 32)
    err_values = (0, 1, 2, 4, 8, 16)
    out = {"overlap": {}, "error": {}}
    for gap in gap_values:
        key_prefix = f"overlap_{gap:02d}_"
        group = [r for r in overlap if r["scenario"].startswith(key_prefix)]
        out["overlap"][str(gap)] = {
            policy: statistics.mean(float(r["batch_cycles"]) for r in group
                                    if r["policy"] == policy)
            for policy in policies
        }
    for amplitude in err_values:
        key_prefix = f"error_{amplitude:02d}_"
        group = [r for r in error if r["scenario"].startswith(key_prefix)]
        out["error"][str(amplitude)] = {
            policy: statistics.mean(float(r["batch_cycles"]) for r in group
                                    if r["policy"] == policy)
            for policy in policies
        }
    return out


def draw_line_panel(parts, x, y, w, h, title, xvals, series, x_label, y_min, y_max,
                    x_labels=None):
    parts.append(text(x, y - 18, title, 17, NAVY, "700"))
    left, top = x + 62, y + 30
    cw, ch = w - 82, h - 90
    for value in range(int(y_min / 10) * 10, int(y_max / 10 + 1) * 10, 10):
        if not y_min <= value <= y_max:
            continue
        yy = top + ch - (value - y_min) / (y_max - y_min) * ch
        parts += [line(left, yy, left + cw, yy, GRID, 1),
                  text(left - 10, yy + 5, value, 12, GRAY, anchor="end")]
    colors = {"round_robin": ORANGE, "volume": BLUE, "temporal": MAGENTA}
    labels = {"round_robin": "轮转", "volume": "总量", "temporal": "时序"}
    xs = [left + i * cw / max(1, len(xvals) - 1) for i in range(len(xvals))]
    for idx, (policy, vals) in enumerate(series.items()):
        points = []
        for xx, val in zip(xs, vals):
            yy = top + ch - (val - y_min) / (y_max - y_min) * ch
            points.append((xx, yy))
        path = " ".join(f"{a},{b}" for a, b in points)
        parts.append(f'<polyline points="{path}" fill="none" stroke="{colors[policy]}" '
                     f'stroke-width="3" stroke-linecap="round" stroke-linejoin="round"/>')
        for xx, yy in points:
            parts.append(circle(xx, yy, 5, WHITE, colors[policy], 3))
        ly = y + h - 28
        lx = x + 75 + idx * 105
        parts += [line(lx, ly - 5, lx + 23, ly - 5, colors[policy], 3),
                  text(lx + 30, ly, labels[policy], 13, NAVY)]
    for i, xx in enumerate(xs):
        label = x_labels[i] if x_labels else xvals[i]
        parts.append(text(xx, top + ch + 23, label, 12, GRAY, anchor="middle"))
    parts.append(text(left + cw / 2, y + h - 2, x_label, 13, GRAY, anchor="middle"))


def draw_sweeps():
    data = campaign_means()
    width, height = 1260, 590
    p = [svg_start(width, height, "定时背景负载扫描的实测收齐时间",
                   "每个点为配对场景均值；更低表示前景批次更早收齐")]
    gap_x = [0, 2, 4, 8, 12, 16, 24, 32]
    gap_series = {k: [data["overlap"][str(x)][k] for x in gap_x]
                  for k in ("round_robin", "volume", "temporal")}
    draw_line_panel(p, 55, 125, 560, 410, "(a) 背景流开始时间差", gap_x,
                    gap_series, "两股背景流起始时间差（周期）", 70, 100)
    err_x = [0, 1, 2, 4, 8, 16]
    err_series = {k: [data["error"][str(x)][k] for x in err_x]
                  for k in ("round_robin", "volume", "temporal")}
    draw_line_panel(p, 650, 125, 560, 410, "(b) 预测误差幅度", err_x,
                    err_series, "实际启动时间扰动范围 ±e（周期）", 70, 100,
                    ["0", "1", "2", "4", "8", "16"])
    p.append(text(55, 570, "时序策略在误差为 0 时也未胜过总量策略；曲线尚不能用于估计收益消失阈值。", 14, NAVY, "700"))
    return save("fig03_timing_sweeps.svg", p), data


def draw_oracle():
    rows = read_csv(HERE / "oracle_4pkt_gap8" / "results.csv")
    values = defaultdict(dict)
    for row in rows:
        if row["role"] == "policy":
            values[row["scenario"]][row["policy"]] = (row["placement"], float(row["batch_cycles"]))
    all_oracle = defaultdict(list)
    for row in rows:
        if row["role"] == "oracle":
            all_oracle[row["scenario"]].append((float(row["batch_cycles"]), row["placement"]))
    width, height = 1180, 600
    p = [svg_start(width, height, "匹配主负载的 24 种放置实测参照",
                   "每个场景：4 包/前景流 · 48 个前景包 · 8 个背景包 · 每场景 27 次仿真")]
    policies = [("round_robin", "轮转", ORANGE), ("volume", "总量", BLUE),
                ("temporal", "时序", MAGENTA)]
    ybase = {"A": 235, "B": 465}
    bar_left = 310
    scale = 7.0
    for scen in ("A", "B"):
        best = min(x[0] for x in all_oracle[scen])
        winners = [pl for val, pl in all_oracle[scen] if val == best]
        p.append(text(62, ybase[scen] - 128, f"场景 {scen}", 20, NAVY, "700"))
        p.append(text(62, ybase[scen] - 96, f"24 种放置最优 {best:g} 周期", 15, GREEN, "700"))
        p.append(text(62, ybase[scen] - 69, "最优放置 " + ", ".join(winners), 13, GRAY))
        for i, (policy, label, color) in enumerate(policies):
            placement, cyc = values[scen][policy]
            yy = ybase[scen] - i * 54
            width_bar = cyc * scale
            p += [text(220, yy + 18, label, 15, color, "700", "end"),
                  rect(bar_left, yy, width_bar, 25, color, rx=3),
                  text(bar_left + width_bar + 12, yy + 18,
                       f"{cyc:g} 周期 · {placement} · 后悔 {cyc - best:g}", 14, NAVY)]
        best_x = bar_left + best * scale
        p.append(line(best_x, ybase[scen] - 18, best_x, ybase[scen] + 30, GREEN, 2, "4 4"))
    p.append(text(65, 565, "后悔值 = 策略收齐时间 − 同负载 24 种放置的最短实测时间", 14, GRAY))
    return save("fig04_matched_oracle.svg", p)


def draw_predictor_mismatch():
    spec = read_json(HERE / "oracle_4pkt_gap8" / "scenarios" / "A" / "actual.json")
    candidates = ["0132", "0231"]
    preds = {pl: predict(pl, spec) for pl in candidates}
    actual_rows = read_csv(HERE / "oracle_4pkt_gap8" / "results.csv")
    actual = defaultdict(dict)
    for row in actual_rows:
        if row["role"] == "oracle" and row["placement"] in candidates:
            actual[row["scenario"]][row["placement"]] = float(row["batch_cycles"])
    # Scores are predicted in absolute cycles, so normalize by the foreground request start.
    fg_start = int(spec["foreground_start"])
    width, height = 1260, 620
    p = [svg_start(width, height, "时序评分的优先级与完成时间目标不一致",
                   "A/B 两个场景的策略候选 · A/B 背景只交换相位")]
    p.append(text(68, 132, "当前选择键：最大预测等待优先，其次才是预测前景完成周期", 17, NAVY, "700"))
    # score rows
    x = 260
    cols = [("放置", 0), ("最大预测等待", 160), ("预测完成（相对前景起点）", 360),
            ("A 实测", 690), ("B 实测", 850)]
    for title, offset in cols:
        p.append(text(x + offset, 178, title, 14, GRAY, "700"))
    data = {
        "0132": {"wait": preds["0132"][0], "finish": preds["0132"][1] - fg_start,
                 "A": actual["A"]["0132"], "B": actual["B"]["0132"]},
        "0231": {"wait": preds["0231"][0], "finish": preds["0231"][1] - fg_start,
                 "A": actual["A"]["0231"], "B": actual["B"]["0231"]},
    }
    for i, placement in enumerate(candidates):
        yy = 225 + i * 90
        color = BLUE if placement == "0132" else MAGENTA
        p.append(rect(245, yy - 23, 850, 58, PALE_BLUE if placement == "0132" else "#F3EBF3", rx=6))
        p += [text(x, yy + 10, placement, 16, color, "700"),
              text(x + 160, yy + 10, data[placement]["wait"], 16, NAVY),
              text(x + 360, yy + 10, data[placement]["finish"], 16, NAVY),
              text(x + 690, yy + 10, data[placement]["A"], 16, NAVY),
              text(x + 850, yy + 10, data[placement]["B"], 16, NAVY)]
    p.append(text(270, 420, "时序规则先看到 0231 的最大等待更低（13 < 28），因此选 0231。", 15, MAGENTA, "700"))
    p.append(text(270, 452, "但同一预测器估计 0132 的完成更早、总等待更少；gem5 实测也显示 0132 更快。", 15, BLUE, "700"))
    p.append(text(270, 484, "A：75 对 84 周期   ·   B：74 对 76 周期", 15, NAVY))
    p.append(text(68, 555, "优先级应与研究指标一致：先最小化预测前景收齐周期，再以峰值等待/总量分布破同分。", 14, NAVY))
    return save("fig05_predictor_mismatch.svg", p), data


def draw_source_serialization():
    root = HERE / "oracle_4pkt_gap8"
    cases = [("A", "8->5", 8), ("B", "1->15", 8)]
    counts = {}
    for scen, pair, req in cases:
        counter = Counter()
        for run in (root / scen / "oracle").iterdir():
            summary_path = run / "scheduled_summary.json"
            if not summary_path.exists():
                continue
            summary = read_json(summary_path)
            first_hop = summary.get("actual_first_hop_cycles", {}).get(pair)
            if first_hop:
                counter[int(first_hop[0]) - req] += 1
        counts[scen] = counter
    width, height = 1050, 520
    p = [svg_start(width, height, "全枚举中的背景首跳延迟存在源端竞争",
                   "首跳时刻减去背景计划开始周期 · 每个场景统计 24 种放置")]
    chart_x, chart_y, chart_h = 240, 155, 240
    max_count = 24
    for tick in (0, 6, 12, 18, 24):
        yy = chart_y + chart_h - tick / max_count * chart_h
        p += [line(chart_x, yy, 800, yy, GRID, 1),
              text(chart_x - 12, yy + 5, tick, 12, GRAY, anchor="end")]
    p.append(text(360, chart_y - 12, "A · 背景流 8→5", 13, NAVY, "700", "middle"))
    p.append(text(660, chart_y - 12, "B · 背景流 1→15", 13, NAVY, "700", "middle"))
    bars = [("A · 背景 8→5", "A", 5, BLUE), ("A · 背景 8→5", "A", 22, ORANGE),
            ("B · 背景 1→15", "B", 5, BLUE), ("B · 背景 1→15", "B", 22, ORANGE)]
    xs = [305, 415, 605, 715]
    for xx, (label, scen, delay, color) in zip(xs, bars):
        count = counts[scen][delay]
        bh = count / max_count * chart_h
        yy = chart_y + chart_h - bh
        p.append(rect(xx, yy, 62, bh, color, rx=3))
        p.append(text(xx + 31, yy - 10, count, 14, NAVY, "700", "middle"))
        p.append(text(xx + 31, chart_y + chart_h + 24, f"+{delay}", 14, GRAY, anchor="middle"))
    p += [text(48, chart_y + 20, "放置数", 14, GRAY),
          text(345, 455, "A：18/24 个放置下，背景流 8→5 首跳晚 22 周期", 14, ORANGE, "700"),
          text(345, 485, "B：18/24 个放置下，背景流 1→15 首跳晚 22 周期", 14, ORANGE, "700")]
    p.append(text(820, 180, "原因", 15, NAVY, "700"))
    p.append(text(820, 210, "背景与前景有共享源节点。", 13, GRAY))
    p.append(text(820, 238, "Tester 每个源串行发包，", 13, GRAY))
    p.append(text(820, 266, "导致计划时刻不等于实际", 13, GRAY))
    p.append(text(820, 294, "进入网络的时刻。", 13, GRAY))
    p.append(text(820, 355, "影响", 15, NAVY, "700"))
    p.append(text(820, 385, "全枚举 oracle 含源端排队", 13, GRAY))
    p.append(text(820, 413, "成分，不能全归因于链路。", 13, GRAY))
    p.append(text(820, 460, "所选策略对照中的 0132/0231", 12, BLUE))
    p.append(text(820, 483, "背景首跳相同，9/2 周期差仍在。", 12, BLUE))
    return save("fig06_source_serialization.svg", p), counts


def main():
    FIGURES.mkdir(parents=True, exist_ok=True)
    paths = [draw_architecture(), draw_initial_sweep()]
    paths.append(draw_sweeps()[0])
    paths.append(draw_oracle())
    paths.append(draw_predictor_mismatch()[0])
    paths.append(draw_source_serialization()[0])
    manifest = read_json(PROJECT / "sweeps" / "all_placements" / "manifest.json")
    current_hashes = {name: digest(PROJECT / name) for name in CORE_FILES}
    recorded_hashes = manifest["sources_sha256"]
    summary = {
        "generated_figures": [p.name for p in paths],
        "initial_placement_sweep": read_json(PROJECT / "sweeps" / "all_placements" / "analysis.json"),
        "initial_sweep_source_audit": {
            "matches_manifest": current_hashes == recorded_hashes,
            "mismatched_files": [name for name in CORE_FILES
                                 if current_hashes[name] != recorded_hashes[name]],
            "recorded_sha256": recorded_hashes,
            "current_sha256": current_hashes,
        },
        "campaign_integrity": read_json(HERE / "completeness.json"),
        "matched_oracle_integrity": read_json(HERE / "oracle_4pkt_gap8" / "completeness.json"),
    }
    (HERE / "final_report_data.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print("Generated", len(paths), "figures in", FIGURES)


if __name__ == "__main__":
    main()
