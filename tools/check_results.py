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

    # Match each observation to the placement recomputed from its schedule.
    sys.path.insert(0,str(ROOT/'chiplet_scale_v1/direct'))
    from study import plan
    from analyze import summarize
    direct = ROOT / "reference/direct"
    observed = rows(direct/'measurements.csv')
    tests = list(plan())
    assert len(observed)==len(tests)==384
    for r,s in zip(observed,tests):
        assert tuple(r[k] for k in ('n','route','seed','order'))==(
            str(s['n']),s['route'],str(s['table_seed']),s['order'])
        assert r['policies']=='+'.join(s['policies'])
        assert r['owners']=='-'.join(map(str,s['owners']))
        assert (int(r['span']),int(r['threshold']))==(s['span'],s['threshold'])
        if r['status']=='ok':
            assert int(r['local'])==max(s['ready'][b][o] for b,o in enumerate(s['owners']))
            assert int(r['tail'])==int(r['first'])+int(r['idle'])-1+5*sum(
                f['count'] for f in s['flows'] if f['block']==int(r['critical']))
    summary = summarize(observed)
    assert rows(direct/'summary.csv')==[{k:str(v) for k,v in r.items()} for r in summary]
    for r in summary:
        if r['seed']=='all':
            print("{n} {route} {policy}: paired={paired}/{planned}, gain={gain_pct}%".format(**r))
    print('Verified 384 direct runs, including explicit incomplete entries.')

if __name__ == '__main__':
    main()
