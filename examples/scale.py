"""Plan or run a single 8/16-chiplet case, without a factorial search."""
import argparse
import json
import os
from pathlib import Path
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "chiplet_scale_v1"))
from design import cases, ORDERS, cols


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("mode", nargs="?", choices=("plan", "gem5"), default="plan")
    ap.add_argument("--chips", type=int, choices=(8, 16), default=8)
    ap.add_argument("--route", choices=("xy", "table"), default="xy")
    ap.add_argument("--policy", choices=("rotation", "volume", "latest", "gated"), default="gated")
    ap.add_argument("--phase", choices=("base", "tail"), default="base")
    ap.add_argument("--order", choices=ORDERS, default="F0")
    ap.add_argument("--output", type=Path, default=ROOT / "outputs")
    ap.add_argument("--gem5", type=Path, default=Path(os.getenv("GEM5_ROOT", "~/gem5")))
    args = ap.parse_args()
    n = args.chips
    candidates = list(cases(n, args.order, args.phase, args.route))
    spec = next(s for s in candidates if args.policy in s["policies"])
    report = dict(chiplets=n, mesh=[4*n//cols(n), cols(n)], phase=args.phase, order=args.order,
                  route=args.route, policy=args.policy, owners=spec["owners"],
                  candidates={k:s["owners"] for s in candidates for k in s["policies"]},
                  flows=len(spec["flows"]), packets=sum(f["count"] for f in spec["flows"]),
                  lower_cycles=spec["lower"], owner_lower_cycles=spec["owner_lower"])
    if args.mode == "gem5":
        os.environ["GEM5_ROOT"] = str(args.gem5.expanduser().resolve())
        from run_scale import execute
        parent = args.output.expanduser().resolve()
        parent.mkdir(parents=True, exist_ok=True)
        root = Path(tempfile.mkdtemp(prefix=f"scale{n}-", dir=parent))
        print("Output:", root, flush=True)
        tag, cycles, status = execute((root, spec))
        if cycles is None:
            raise SystemExit(f"{tag} incomplete: {status}")
        report.update(measured_cycles=cycles, max_possible_saving_pct=100*(1-spec["lower"]/cycles))
        (root / "demo.json").write_text(json.dumps(report, indent=2)+"\n")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
