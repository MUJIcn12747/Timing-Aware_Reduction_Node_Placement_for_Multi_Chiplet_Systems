"""Audit completeness and consistency of all scheduled campaign outputs."""
import argparse
import csv
import hashlib
import json
from collections import Counter, defaultdict
from pathlib import Path


EXPECTED = {"smoke": 6, "oracle": 54, "overlap": 48, "error": 180}
REQUIRED_FILES = (
    "trace.log", "simulation.log", "config.ini", "config.json", "stats.txt",
    "scenario.json", "placement.txt", "scheduled_summary.json",
)


def canonical_hash(path):
    value = json.loads(path.read_text(encoding="utf-8"))
    return hashlib.sha256(
        json.dumps(value, sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()


def audit_stage(root, stage):
    stage_root = root / stage
    plan = json.loads((stage_root / "plan.json").read_text(encoding="utf-8"))
    with (stage_root / "results.csv").open(encoding="utf-8-sig", newline="") as stream:
        rows = list(csv.DictReader(stream))
    planned_keys = {
        (row["scenario"], row["policy"], row["placement"]) for row in plan
    }
    result_keys = {
        (row["scenario"], row["policy"], row["placement"]) for row in rows
    }
    errors = []
    warnings = []
    if len(plan) != EXPECTED[stage]:
        errors.append(f"plan count {len(plan)} != {EXPECTED[stage]}")
    if len(rows) != len(plan):
        errors.append(f"result count {len(rows)} != plan count {len(plan)}")
    if planned_keys != result_keys:
        errors.append(
            f"plan/result key mismatch missing={len(planned_keys-result_keys)} "
            f"extra={len(result_keys-planned_keys)}"
        )

    scenario_hashes = defaultdict(set)
    background_first_hops = defaultdict(lambda: defaultdict(set))
    batch_values = []
    for row in rows:
        key = (row["scenario"], row["policy"], row["placement"])
        target = stage_root / row["scenario"] / row["policy"] / row["placement"]
        for filename in REQUIRED_FILES:
            if not (target / filename).is_file():
                errors.append(f"{key}: missing {filename}")
        if not (target / "scheduled_summary.json").is_file():
            continue
        try:
            summary = json.loads((target / "scheduled_summary.json").read_text(encoding="utf-8"))
            scenario = json.loads((target / "scenario.json").read_text(encoding="utf-8"))
        except Exception as exc:
            errors.append(f"{key}: invalid JSON {exc}")
            continue
        scenario_hashes[row["scenario"]].add(canonical_hash(target / "scenario.json"))
        for pair, cycles in summary.get("actual_first_hop_cycles", {}).items():
            if pair in {"1->15", "8->5"}:
                background_first_hops[row["scenario"]][pair].add(tuple(cycles))
        if summary.get("scenario") != row["scenario"]:
            errors.append(f"{key}: summary scenario mismatch")
        if summary.get("placement") != row["placement"]:
            errors.append(f"{key}: summary placement mismatch")
        try:
            csv_cycles = float(row["batch_cycles"])
            summary_cycles = float(summary["foreground_batch_cycles"])
            batch_values.append(csv_cycles)
            if csv_cycles != summary_cycles:
                errors.append(f"{key}: CSV and summary batch time differ")
        except (KeyError, TypeError, ValueError):
            errors.append(f"{key}: invalid batch time")
        log = (target / "simulation.log").read_text(encoding="utf-8", errors="replace")
        if "Ruby main protocol = Garnet_standalone" not in log:
            errors.append(f"{key}: missing Garnet_standalone protocol")
        if "Simulation stop tick: 256000 Network Tester completed simCycles" not in log:
            errors.append(f"{key}: simulation did not stop normally")
        if "PASS" in log and "FAIL" in log:
            errors.append(f"{key}: contradictory PASS/FAIL marker")

    for scenario, hashes in scenario_hashes.items():
        if len(hashes) != 1:
            errors.append(f"{scenario}: policies do not share one actual scenario JSON")
    for scenario, pairs in background_first_hops.items():
        for pair, cycles in pairs.items():
            if len(cycles) > 1:
                warnings.append(
                    f"{scenario}: {pair} has {len(cycles)} actual first-hop schedules "
                    "across placements"
                )
    if stage == "oracle":
        oracle_counts = Counter(row["scenario"] for row in rows if row["policy"] == "oracle")
        if oracle_counts != Counter({"A": 24, "B": 24}):
            errors.append(f"oracle placement counts {dict(oracle_counts)}")
    report = {
        "stage": stage,
        "expected_runs": EXPECTED[stage],
        "planned_runs": len(plan),
        "result_rows": len(rows),
        "complete": not errors,
        "methodologically_safe": not warnings,
        "scenario_count": len(scenario_hashes),
        "batch_cycle_distribution": dict(Counter(batch_values)),
        "errors": errors,
        "warnings": warnings,
    }
    return report


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("campaign_root", type=Path)
    args = parser.parse_args()
    root = args.campaign_root.expanduser().resolve()
    reports = {stage: audit_stage(root, stage) for stage in EXPECTED}
    output = {
        "complete": all(report["complete"] for report in reports.values()),
        "methodologically_safe": all(report["methodologically_safe"] for report in reports.values()),
        "stages": reports,
    }
    (root / "completeness.json").write_text(
        json.dumps(output, indent=2) + "\n", encoding="utf-8"
    )
    for stage, report in reports.items():
        print(f"{stage}: {report['result_rows']}/{report['expected_runs']} runs, "
              f"{'PASS' if report['complete'] else 'FAIL'}")
        for error in report["errors"][:5]:
            print("  " + error)
        for warning in report["warnings"][:3]:
            print("  WARNING: " + warning)
    print("Output:", root / "completeness.json")
    if not output["complete"]:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
