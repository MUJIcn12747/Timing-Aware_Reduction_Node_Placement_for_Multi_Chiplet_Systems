"""Generate and run staged policy comparisons and controlled scenario sweeps."""
import argparse
import csv
import json
from pathlib import Path
import random
import subprocess
import sys

from strategy import PLACEMENTS, choose

HERE = Path(__file__).resolve().parent
POLICIES = ("round_robin", "volume", "temporal")


def make_spec(name, starts, fg_packets, fg_start=4, background_count=4):
    return {
        "name": name,
        "foreground_packets": fg_packets,
        "foreground_start": fg_start,
        "foreground_period": 1,
        "background": [
            {"src": 1, "dst": 15, "count": background_count, "start": starts[0], "period": 1},
            {"src": 8, "dst": 5, "count": background_count, "start": starts[1], "period": 1},
        ],
    }


def scenario_set(stage, reps, fg_packets, fg_start=4, background_count=4):
    scenarios = []
    if stage in ("smoke", "oracle"):
        for name, starts in (("A", (0, 8)), ("B", (8, 0))):
            spec = make_spec(name, starts, fg_packets, fg_start, background_count)
            scenarios.append((name, spec, spec, stage == "oracle"))
    elif stage == "overlap":
        for gap in (0, 2, 4, 8, 12, 16, 24, 32):
            for label, starts in (("A", (0, gap)), ("B", (gap, 0))):
                name = f"overlap_{gap:02d}_{label}"
                spec = make_spec(name, starts, fg_packets, fg_start, background_count)
                scenarios.append((name, spec, spec, False))
    elif stage == "error":
        rng = random.Random(20261215)
        for amplitude in (0, 1, 2, 4, 8, 16):
            for label, starts in (("A", (16, 24)), ("B", (24, 16))):
                for replicate in range(reps):
                    name = f"error_{amplitude:02d}_{label}_{replicate:02d}"
                    forecast = make_spec(name, starts, fg_packets, fg_start=fg_start,
                                        background_count=background_count)
                    actual = json.loads(json.dumps(forecast))
                    shifts = [rng.randint(-amplitude, amplitude) for _ in actual["background"]]
                    for row, shift in zip(actual["background"], shifts):
                        row["start"] = max(0, row["start"] + shift)
                    actual["prediction_error_cycles"] = shifts
                    scenarios.append((name, forecast, actual, False))
    return scenarios


def plan(stage, reps, fg_packets, fg_start=4, background_count=4):
    planned = []
    for name, forecast, actual, oracle in scenario_set(
            stage, reps, fg_packets, fg_start, background_count):
        for policy in POLICIES:
            selected = choose(policy, forecast)
            if policy == "round_robin":
                placement, ties, score = selected, 1, None
            else:
                placement, ties, score = selected
            planned.append({
                "scenario": name, "policy": policy, "placement": placement,
                "tie_count": ties, "selector_score": score,
                "forecast": forecast, "actual": actual, "role": "policy",
            })
        if oracle:
            for placement in PLACEMENTS:
                planned.append({
                    "scenario": name, "policy": "oracle", "placement": placement,
                    "tie_count": 1, "selector_score": None,
                    "forecast": forecast, "actual": actual, "role": "oracle",
                })
    return planned


def run_plan(gem5, out, planned, dry_run=False):
    out.mkdir(parents=True, exist_ok=True)
    (out / "plan.json").write_text(json.dumps(planned, indent=2) + "\n", encoding="utf-8")
    rows = []
    for index, job in enumerate(planned, 1):
        if dry_run:
            rows.append({**job, "batch_cycles": None,
                         "output": str(out / job["scenario"] / job["policy"] / job["placement"])})
            continue
        scenario_dir = out / "scenarios" / job["scenario"]
        scenario_dir.mkdir(parents=True, exist_ok=True)
        spec_path = scenario_dir / "actual.json"
        spec_path.write_text(json.dumps(job["actual"], indent=2) + "\n", encoding="utf-8")
        target = out / job["scenario"] / job["policy"] / job["placement"]
        summary_path = target / "scheduled_summary.json"
        print(f"[{index}/{len(planned)}] {job['scenario']} {job['policy']} {job['placement']}", flush=True)
        if not summary_path.is_file():
            command = [
                sys.executable, str(HERE / "run_scheduled.py"),
                "--gem5", str(gem5), "--placement", job["placement"],
                "--traffic-json", str(spec_path), "--output", str(target),
            ]
            subprocess.run(command, cwd=HERE, check=True)
        measured = json.loads(summary_path.read_text(encoding="utf-8"))
        rows.append({**job, "batch_cycles": measured["foreground_batch_cycles"],
                     "output": str(target)})
        save_rows(out / "results.csv", rows)
    if dry_run:
        (out / "plan.json").write_text(json.dumps(planned, indent=2) + "\n", encoding="utf-8")
    save_rows(out / "results.csv", rows)
    write_report(out, rows)
    if not dry_run:
        subprocess.run([sys.executable, str(HERE / "analyze_campaign.py"), str(out)],
                       cwd=HERE, check=True)


def save_rows(path, rows):
    fields = ["scenario", "policy", "placement", "tie_count", "selector_score",
              "batch_cycles", "role", "output"]
    with path.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=fields, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)


def write_report(out, rows):
    groups = {}
    for row in rows:
        groups.setdefault(row["scenario"], []).append(row)
    lines = ["# Scheduled Split-K campaign results", "",
             "Batch time measures foreground tail arrivals at the destination NI.", ""]
    for scenario, group in sorted(groups.items()):
        policy_rows = [r for r in group if r["role"] == "policy" and r["batch_cycles"] is not None]
        oracle_rows = [r for r in group if r["role"] == "oracle" and r["batch_cycles"] is not None]
        lines += [f"## {scenario}", "",
                  "| Policy | Placement | Tie count | Measured cycles |",
                  "| --- | --- | ---: | ---: |"]
        for row in policy_rows:
            lines.append(f"| {row['policy']} | {row['placement']} | {row['tie_count']} | {row['batch_cycles']} |")
        if oracle_rows:
            best = min(float(r["batch_cycles"]) for r in oracle_rows)
            winners = sorted(r["placement"] for r in oracle_rows if float(r["batch_cycles"]) == best)
            lines += ["", f"Oracle best is {best:g} cycles at {', '.join(winners)}."]
        lines.append("")
    (out / "report.md").write_text("\n".join(lines), encoding="utf-8")


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--stage", choices=("smoke", "overlap", "error", "oracle"), required=True)
    p.add_argument("--gem5", type=Path, default=Path.home() / "gem5")
    p.add_argument("--output", type=Path, required=True)
    p.add_argument("--repetitions", type=int, default=5)
    p.add_argument("--foreground-packets", type=int)
    p.add_argument("--foreground-start", type=int, default=4)
    p.add_argument("--background-count", type=int, default=4)
    p.add_argument("--dry-run", action="store_true")
    a = p.parse_args()
    if a.repetitions < 1:
        p.error("--repetitions must be positive")
    if a.foreground_start < 0 or a.background_count < 1:
        p.error("--foreground-start must be nonnegative and --background-count positive")
    fg_packets = a.foreground_packets or (1 if a.stage in ("smoke", "oracle") else 4)
    planned = plan(a.stage, a.repetitions, fg_packets,
                   a.foreground_start, a.background_count)
    run_plan(a.gem5.expanduser().resolve(), a.output.expanduser().resolve(), planned, a.dry_run)


if __name__ == "__main__":
    main()
