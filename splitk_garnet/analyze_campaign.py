"""Summarize scheduled campaign results without collapsing oracle placements."""
import argparse
import csv
import json
from collections import defaultdict
from pathlib import Path
import re


POLICIES = ("round_robin", "volume", "temporal")


def load_rows(root):
    with (root / "results.csv").open(encoding="utf-8", newline="") as stream:
        return list(csv.DictReader(stream))


def summarize(rows):
    grouped = defaultdict(lambda: {"policy": {}, "oracle": []})
    for row in rows:
        if not row.get("batch_cycles"):
            continue
        value = {
            "placement": row["placement"],
            "cycles": float(row["batch_cycles"]),
            "tie_count": int(row["tie_count"]),
        }
        if row["role"] == "oracle":
            grouped[row["scenario"]]["oracle"].append(value)
        else:
            value["role"] = row["role"]
            grouped[row["scenario"]]["policy"][row["policy"]] = value

    result = {}
    for scenario, group in grouped.items():
        oracle_rows = group["oracle"]
        oracle_best = min((row["cycles"] for row in oracle_rows), default=None)
        oracle_winners = sorted(
            row["placement"] for row in oracle_rows
            if oracle_best is not None and row["cycles"] == oracle_best
        )
        policies = {}
        for policy, value in sorted(group["policy"].items()):
            value = dict(value)
            if oracle_best is not None:
                value["regret_cycles"] = value["cycles"] - oracle_best
            policies[policy] = value
        result[scenario] = {
            "policy": policies,
            "oracle": {
                "count": len(oracle_rows),
                "best_cycles": oracle_best,
                "winners": oracle_winners,
            },
        }
    return result


def sweep_table(scenarios, pattern):
    grouped = defaultdict(list)
    for name, result in scenarios.items():
        match = pattern.fullmatch(name)
        if match:
            grouped[int(match[1])].append(result)
    table = {}
    for key, cases in sorted(grouped.items()):
        values = {}
        for policy in POLICIES:
            cycles = [
                case["policy"][policy]["cycles"]
                for case in cases if policy in case["policy"]
            ]
            if cycles:
                values[policy] = {
                    "mean_cycles": sum(cycles) / len(cycles),
                    "min_cycles": min(cycles),
                    "max_cycles": max(cycles),
                    "runs": len(cycles),
                }
        table[str(key)] = values
    return table


def write(root, rows):
    scenarios = summarize(rows)
    overlap = sweep_table(
        scenarios, re.compile(r"overlap_(\d+)_([AB])")
    )
    errors = sweep_table(
        scenarios, re.compile(r"error_(\d+)_([AB])_(\d+)")
    )
    result = {
        "scenario_results": scenarios,
        "overlap_sweep": overlap,
        "prediction_error_sweep": errors,
    }
    (root / "analysis.json").write_text(
        json.dumps(result, indent=2) + "\n", encoding="utf-8"
    )

    lines = [
        "# Campaign analysis",
        "",
        "Batch time is measured from the requested foreground start cycle to the last foreground tail arrival.",
        "",
    ]
    for scenario, group in sorted(scenarios.items()):
        lines += [
            f"## {scenario}",
            "",
            "| Policy | Placement | Tie count | Measured cycles | Regret vs. oracle |",
            "| --- | --- | ---: | ---: | ---: |",
        ]
        oracle_best = group["oracle"]["best_cycles"]
        for policy in POLICIES:
            value = group["policy"].get(policy)
            if not value:
                continue
            regret = "" if oracle_best is None else f"{value['cycles'] - oracle_best:g}"
            lines.append(
                f"| {policy} | {value['placement']} | {value['tie_count']} | "
                f"{value['cycles']:g} | {regret} |"
            )
        if group["oracle"]["count"]:
            lines += [
                "",
                f"Oracle checked {group['oracle']['count']} placements. "
                f"Best is {oracle_best:g} cycles at {', '.join(group['oracle']['winners'])}.",
                "",
            ]

    if overlap:
        lines += [
            "## Overlap sweep",
            "",
            "| Gap cycles | Round robin | By total | By timing |",
            "| ---: | ---: | ---: | ---: |",
        ]
        for gap, values in overlap.items():
            lines.append("| " + str(gap) + " | " + " | ".join(
                f"{values[p]['mean_cycles']:.2f}" if p in values else "n/a"
                for p in POLICIES
            ) + " |")
        lines.append("")

    if errors:
        lines += [
            "## Prediction error sweep",
            "",
            "| Error amplitude | Round robin | By total | By timing |",
            "| ---: | ---: | ---: | ---: |",
        ]
        for amplitude, values in errors.items():
            lines.append("| ±" + str(amplitude) + " cycles | " + " | ".join(
                f"{values[p]['mean_cycles']:.2f}" if p in values else "n/a"
                for p in POLICIES
            ) + " |")
        lines.append("")

    lines += [
        "Paired policy rows use the same requested actual schedule. "
        "The verifier also records source-side serialization and first-hop cycles.",
        "",
    ]
    (root / "analysis.md").write_text("\n".join(lines), encoding="utf-8")
    print("PASS: wrote analysis.json and analysis.md in", root)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("campaign", type=Path)
    args = parser.parse_args()
    root = args.campaign.expanduser().resolve()
    write(root, load_rows(root))


if __name__ == "__main__":
    main()
