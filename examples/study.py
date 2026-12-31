"""Repeat the four-chiplet comparison in a fresh directory. No archived rows are read."""
import argparse
import csv
import os
import tempfile
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from statistics import mean

from run import ROOT, ORDERS, prepare, simulate, write


def measure(job):
    gem, folder, case = job
    directory, result = simulate(gem, case, folder, False)
    write(directory / "result.json", result)
    return dict(order=case["order"], route=case["routing"], placement=case["placement"],
                cycles=result["measured_cycles"], folder=directory.name)


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--jobs", type=int, choices=range(1, 5), default=1)
    ap.add_argument("--gem5", type=Path, default=Path(os.getenv("GEM5_ROOT", "~/gem5")))
    ap.add_argument("--output", type=Path, default=ROOT / "outputs")
    ap.add_argument("--plan", action="store_true", help="Only count the distinct simulations")
    args = ap.parse_args()
    cases, selections = {}, {}
    for route in ("xy", "table"):
        for order in ORDERS:
            data, case, _ = prepare(order, order, 8, "timing", route)
            selections[route, order] = data["choices"]
            # Include the route-specific fixed comparator and every same-direction
            # starting-point prediction. Reuse a measurement for identical traffic.
            for placement in ("0123", "1230", "2301", "3012"):
                cases[route, order, placement] = dict(case, placement=placement,
                                                     stage="study", strategies=["candidate"])
    print(len(cases), "distinct k=8 simulations", flush=True)
    if args.plan:
        return
    args.output = args.output.expanduser().resolve()
    args.output.mkdir(exist_ok=True, parents=True)
    folder = Path(tempfile.mkdtemp(prefix="study-", dir=args.output))
    print("Study:", folder, flush=True)
    jobs = [(args.gem5.expanduser().resolve(), folder, c) for c in cases.values()]
    times = {}
    with (folder / "measurements.csv").open("x", newline="") as f, ProcessPoolExecutor(args.jobs) as pool:
        writer = csv.DictWriter(f, fieldnames=["order", "route", "placement", "cycles", "folder"])
        writer.writeheader()
        for row in pool.map(measure, jobs):
            times[row["route"], row["order"], row["placement"]] = row["cycles"]
            writer.writerow(row)
            f.flush()
    report = {}
    for route, fixed in (("xy", "2301"), ("table", "1230")):
        timing = mean(times[route, o, selections[route, o]["timing"]] for o in ORDERS)
        volume = mean(times[route, o, selections[route, o]["volume"]] for o in ORDERS)
        static = mean(times[route, o, fixed] for o in ORDERS)
        wrong = mean(times[route, o, selections[route, h]["timing"]] for o in ORDERS
                     for h in ORDERS if h[0] == o[0] and o != h)
        def crossing(baseline):
            if timing == wrong:
                return None
            p = (baseline - timing) / (wrong - timing)
            return 100*p if 0 <= p <= 1 else None
        report[route] = dict(timing=timing, volume=volume, fixed_placement=fixed,
                             fixed=static, wrong=wrong, gain_over_volume_pct=100*(1-timing/volume),
                             gain_over_fixed_pct=100*(1-timing/static),
                             crossover_vs_fixed_pct=crossing(static),
                             crossover_vs_volume_pct=crossing(volume))
        print(route, report[route])
    write(folder / "summary.json", report)


if __name__ == "__main__":
    main()
