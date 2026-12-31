"""Static screening for scheduled Split-K scenarios; this is not a Garnet timing model."""
from collections import Counter
from itertools import permutations
import json
from pathlib import Path

from traffic import chip, route, workload

HERE = Path(__file__).resolve().parent
PERMUTATIONS = ["".join(p) for p in permutations("0123")]
BACKGROUND = ((1, 15, 2), (8, 5, 2))


def link_counts(placement, background=BACKGROUND):
    counts = Counter()
    for src, dst in workload(placement).items():
        counts.update(zip(route(src, dst), route(src, dst)[1:]))
    for src, dst, packets in background:
        path = route(src, dst)
        for _ in range(packets):
            counts.update(zip(path, path[1:]))
    return counts


def score(placement):
    counts = link_counts(placement)
    return max(counts.values()), sum(value * value for value in counts.values())


def main():
    rows = []
    for placement in PERMUTATIONS:
        counts = link_counts(placement)
        rows.append({
            "placement": placement,
            "max_link_packets": max(counts.values()),
            "sum_squared_link_packets": sum(value * value for value in counts.values()),
            "background_cross_chiplet_edges": [
                f"{a}->{b}"
                for src, dst, _ in BACKGROUND
                for a, b in zip(route(src, dst), route(src, dst)[1:])
                if chip(a) != chip(b)
            ],
        })
    groups = Counter((row["max_link_packets"], row["sum_squared_link_packets"]) for row in rows)
    report = {
        "status": "static screening only; no time or congestion prediction",
        "placement_count": len(rows),
        "background_flows": [
            {"source": s, "destination": d, "packets": n}
            for s, d, n in BACKGROUND
        ],
        "distinct_volume_scores": len(groups),
        "best_score": min(groups),
        "best_placements": sorted(
            row["placement"] for row in rows
            if (row["max_link_packets"], row["sum_squared_link_packets"]) == min(groups)
        ),
        "rows": rows,
    }
    out = HERE / "scenario_screen.json"
    out.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print("PASS: screened", len(rows), "placements")
    print("Distinct volume scores:", len(groups))
    print("Best total-volume score:", min(groups))
    print("Best placements:", ", ".join(report["best_placements"]))
    print("Output:", out)


if __name__ == "__main__":
    main()
