"""One-batch Split-K demo. Standard library only unless running the external simulator."""
from pathlib import Path
import argparse
import json
import os
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
BASE = ROOT / "splitk_garnet"
REAL = BASE / "real_workload"
sys.path[:0] = [str(REAL / "multipath_v1"), str(REAL), str(BASE)]
from common import choose_volume_table
from audit_run import analyze_run
from timing_policy import ORDERS, FACTORS, VOLUME, FALLBACK, scenario, choose_timing
from traffic import scheduled_flows, foreground_ready_times
from flit_model import predict


def prepare(order, planned, k, policy, route):
    actual = scenario(order, k)
    estimate = scenario(planned or order, k)
    ready = foreground_ready_times(estimate)
    counts = [r["count"] for r in estimate["foreground_blocks"]]
    volume = (choose_volume_table(estimate) if route == "table"
              else min(VOLUME, key=lambda p: (VOLUME[p], p)))
    choices = dict(timing=choose_timing(estimate), volume=volume, fixed=FALLBACK)
    p = choices[policy]
    flows = scheduled_flows(p, actual)
    threshold = 10 * max(counts)
    data = dict(actual_order=order, planned_order=planned or order, k=k, policy=policy,
                route=route, ready_plan=ready, packets_per_source=counts,
                span=[max(v)-min(v) for v in ready], threshold=threshold,
                placement=p, choices=choices, flow_count=len(flows), packets=sum(f["count"] for f in flows))
    if route == "xy":
        data["model_cycles"] = predict(p, actual)
    case = dict(stage="demo", order=order, placement=p, routing=route, strategies=[policy],
                scenario=actual)
    return data, case, flows


def write(path, obj):
    with path.open("x", encoding="utf-8") as f:
        json.dump(obj, f, indent=2)
        f.write("\n")


def simulate(gem, case, parent, keep):
    binary = gem / "build/NULL/gem5.opt"
    if not binary.is_file() or not (gem / "configs/topologies/Mesh_XY.py").is_file():
        raise SystemExit(f"Missing gem5 source or binary under {gem}. See docs/INSTALL.md")
    parent.mkdir(parents=True, exist_ok=True)
    out = Path(tempfile.mkdtemp(prefix="demo-", dir=parent))
    print("Output:", out, flush=True)
    spec = case["scenario"]
    write(out / "scenario.json", spec)
    write(out / "case.json", {k:v for k,v in case.items() if k!="scenario"})
    xy = case["routing"] == "xy"
    command = [str(binary), "-d", str(out), "--debug-flags=RubyNetwork,GarnetSyntheticTraffic",
               "--debug-file=trace.log", str(BASE / "splitk.py"), "--placement", case["placement"],
               "--traffic-json", str(out / "scenario.json"), "--routing-algorithm", "1" if xy else "0"]
    if not xy:
        command.append("--equal-link-weights")
    log = out / "simulation.log"
    with log.open("xb") as f:
        status = subprocess.run(command, cwd=gem, stdout=f, stderr=subprocess.STDOUT, timeout=300)
    if status.returncode or "Network Tester completed simCycles" not in log.read_text(errors="replace"):
        raise SystemExit(f"Simulation did not finish normally. Check {log} and docs/INSTALL.md")
    result = analyze_run(out, case, 0)
    ready = foreground_ready_times(spec)
    local = max(ready[b][int(owner)] for b,owner in enumerate(case["placement"]))
    cycles = max(local, result["last_tail_tick"] / 1000) - min(map(min,ready))
    if (result["received_packets"],result["received_flits"],result["flit_hops"],
        result["cross_chiplet_flit_hops"]) != (588,2940,7840,3920):
        raise ValueError("Unexpected volume or route budget")
    if not keep:
        (out/"trace.log").unlink()
    return out, dict(measured_cycles=cycles, local_last=local, received_packets=result["received_packets"],
                     received_flits=result["received_flits"], flit_hops=result["flit_hops"],
                     cross_chiplet_flit_hops=result["cross_chiplet_flit_hops"],
                     multi_route_flows=result["flows_with_multiple_routes"])


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("mode", choices=["model","gem5"], nargs="?", default="model")
    ap.add_argument("--order", choices=ORDERS, default="F0")
    ap.add_argument("--planned", choices=ORDERS, help="Predicted order. Defaults to actual order.")
    ap.add_argument("--k", type=int, choices=FACTORS, default=8)
    ap.add_argument("--policy", choices=["timing","volume","fixed"], default="timing")
    ap.add_argument("--route", choices=["xy","table"], default="xy")
    ap.add_argument("--gem5", type=Path, default=Path(os.getenv("GEM5_ROOT","~/gem5")))
    ap.add_argument("--output", type=Path, default=ROOT/"outputs")
    ap.add_argument("--keep-trace", action="store_true")
    args = ap.parse_args()
    data,case,flows = prepare(args.order,args.planned,args.k,args.policy,args.route)
    if args.mode=="gem5":
        target,result = simulate(args.gem5.expanduser().resolve(),case,
                                args.output.expanduser().resolve(),args.keep_trace)
        data.update(result)
        write(target/"demo.json",data)
        write(target/"flows.json",flows)
    print(json.dumps(data, indent=2))
    if args.mode=="model" and args.route=="table":
        print("TABLE plan only. Use gem5 mode for a stochastic routing measurement.")


if __name__=="__main__":
    main()
