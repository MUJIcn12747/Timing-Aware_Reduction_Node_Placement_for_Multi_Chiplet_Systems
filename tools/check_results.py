"""Independently recompute compact claims from the included result tables."""
import csv
import json
import sys
from pathlib import Path
from statistics import mean

ROOT = Path(__file__).resolve().parents[1]


def rows(path):
    with path.open(newline="") as file:
        return list(csv.DictReader(file))


def close(actual, expected):
    return abs(actual - expected) < 1e-8


def main():
    base = ROOT / "splitk_garnet/real_workload/multipath_v1/comparison_v2"
    paired = rows(base / "paired.csv")
    thresholds = rows(base / "thresholds.csv")
    for route, fixed_place in (("xy", "2301"), ("table", "1230")):
        sample = [r for r in paired if r["stage"] == "main" and r["routing"] == route]
        assert len(sample) == 8
        timing = mean(float(r["timing"]) for r in sample)
        volume = mean(float(r["volume"]) for r in sample)
        fixed_row = next(r for r in thresholds
                         if r["route"] == route and r["baseline"] == "best_fixed")
        fixed = float(fixed_row["mean_baseline"])
        correct = float(fixed_row["correct"])
        wrong = float(fixed_row["wrong"])
        pct_volume = 100 * (1 - timing / volume)
        pct_fixed = 100 * (1 - timing / fixed)
        crossover = 100 * (fixed - timing) / (wrong - timing)
        assert close(timing, correct)
        assert close(crossover, float(fixed_row["break_even_pct"]))
        print(f"{route}: historical n={len(sample)}, timing={timing:.3f}, "
              f"volume={volume:.3f}, fixed({fixed_place})={fixed:.3f}, "
              f"gain_volume={pct_volume:.2f}%, gain_fixed={pct_fixed:.2f}%, "
              f"wrong_plan={wrong:.3f}, error_crossing={crossover:.2f}%")

    replay_dir = ROOT / "reference/replay"
    replay_file = replay_dir / "measurements.csv"
    if not replay_file.exists():
        raise FileNotFoundError(replay_file)
    if replay_file.exists():
        sys.path.insert(0, str(ROOT))
        from examples.run import ORDERS, prepare
        replay = rows(replay_file)
        assert len(replay) == 64
        measured = {(r["order"], r["route"], r["placement"]): float(r["cycles"])
                    for r in replay}
        assert len(measured) == 64
        old_summary = json.loads((replay_dir / "summary.json").read_text())
        for route, fixed in (("xy", "2301"), ("table", "1230")):
            selected = {o: prepare(o, o, 8, "timing", route)[0]["choices"] for o in ORDERS}
            for r in [r for r in paired if r["stage"] == "main" and r["routing"] == route]:
                order = r["order"]
                choices = selected[order]
                for col, placement in (("volume", choices["volume"]), ("ref", "2301"),
                                       ("timing", choices["timing"])):
                    assert close(measured[order, route, placement], float(r[col]))
            for key, placement in (("timing", None), ("volume", None), ("fixed", fixed)):
                current = mean(measured[o, route, selected[o][key] if placement is None
                                         else placement] for o in ORDERS)
                assert close(current, float(old_summary[route][key]))
        xy = rows(base.parents[1] / "timing_gem5_v2/order.csv")
        old = {(r["order"],"xy",r["placement"]): float(r["gem5_cycles"]) for r in xy}
        old.update({(r["order"],"table",r["placement"]): float(r["cycles"])
                    for r in rows(base/"runs.csv") if r["stage"]=="oracle"})
        assert all(old[k] == value for k,value in measured.items())
        print("fresh reproduction: 64/64 rows match historical XY and TABLE measurements")
    cases = rows(ROOT / "reference/seeds/by_case.csv")
    raw = rows(ROOT / "reference/seeds/measurements.csv")
    assert len(raw) == 240 and sum(r["status"]=="complete" for r in raw)==233
    scale = rows(ROOT / "reference/seeds/summary.csv")
    for n in (8, 16):
        ref = next(r for r in scale if r["n"] == str(n) and r["seed"] == "all"
                   and r["policy"] == "fixed")
        lookup = next(r for r in scale if r["n"] == str(n) and r["seed"] == "all"
                      and r["policy"] == "lookup")
        common = [r for r in cases if r["n"] == str(n) and r["common"] == "1"]
        assert len(common)==int(ref["common"])
        v,f,t = [mean(float(r[k]) for r in common) for k in ("volume","fixed","lookup")]
        assert close(100*(1-f/v),float(ref["gain_vs_volume"]))
        assert close(100*(1-t/f),float(lookup["gain_vs_fixed"]))
        print(f"{n} chiplets: common fixed samples={ref['common']}, "
              f"lookup samples={lookup['common']}, "
              f"fixed_gain_vs_volume={float(ref['gain_vs_volume']):.2f}%, "
              f"lookup_gain_vs_fixed={float(lookup['gain_vs_fixed']):.2f}%")
    valid = rows(ROOT / "reference/switch/validation_summary.csv")
    for r in valid:
        if r["seed"] == "both":
            pairs = [a for a in rows(ROOT/"reference/switch/all_orders.csv")
                     if a["n"]==r["n"] and a["fixed"] and a["selected"]]
            assert len(pairs) == int(r["finished"])
            x, y = [sum(float(a[k]) for a in pairs) for k in ("fixed","selected")]
            assert close(100*(1-y/x),float(r["gain"]))
            print(f"{r['n']} chiplets independent-seed rows: planned={r['planned']}, "
                  f"finished={r['finished']}, gain_vs_fixed={float(r['gain']):.2f}%, "
                  f"wins/ties/losses={r['wins']}/{r['ties']}/{r['losses']}")
    print("PASS compact-table cross-checks")


if __name__ == "__main__":
    main()
