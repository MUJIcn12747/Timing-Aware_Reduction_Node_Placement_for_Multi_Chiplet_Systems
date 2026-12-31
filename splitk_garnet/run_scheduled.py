"""Run one deterministic Split-K plus background scenario under Garnet."""
import argparse
import json
from pathlib import Path
import subprocess
import sys
import time

HERE = Path(__file__).resolve().parent


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--gem5", type=Path, default=Path.home() / "gem5")
    p.add_argument("--placement", required=True)
    source = p.add_mutually_exclusive_group(required=True)
    source.add_argument("--scenario", choices=("A", "B"))
    source.add_argument("--traffic-json", type=Path)
    p.add_argument("--output", type=Path, required=True)
    a = p.parse_args()
    if len(a.placement) != 4 or any(x not in "0123" for x in a.placement):
        p.error("--placement must be four digits from 0 to 3")
    if a.scenario:
        first, second = ((0, 8) if a.scenario == "A" else (8, 0))
        spec = {
            "name": a.scenario,
            "foreground_packets": 1,
            "foreground_start": 4,
            "foreground_period": 1,
            "background": [
                {"src": 1, "dst": 15, "count": 2, "start": first, "period": 1},
                {"src": 8, "dst": 5, "count": 2, "start": second, "period": 1},
            ],
        }
    else:
        spec = json.loads(a.traffic_json.expanduser().read_text(encoding="utf-8"))
        if "name" not in spec:
            spec["name"] = a.traffic_json.stem
    root = a.gem5.expanduser().resolve()
    binary = root / "build/NULL/gem5.opt"
    if not binary.is_file():
        p.error(f"Missing gem5 binary {binary}. Apply the source patch and build it first.")
    out = a.output.expanduser().resolve()
    out.mkdir(parents=True, exist_ok=True)
    (out / "placement.txt").write_text(a.placement + "\n", encoding="utf-8")
    (out / "scenario.txt").write_text(str(spec["name"]) + "\n", encoding="utf-8")
    (out / "scenario.json").write_text(json.dumps(spec, indent=2) + "\n", encoding="utf-8")
    (out / "fg_packets.txt").write_text(str(spec.get("foreground_packets", 1)) + "\n", encoding="utf-8")
    command = [
        str(binary), "-d", str(out),
        "--debug-flags=RubyNetwork,GarnetSyntheticTraffic",
        "--debug-file=trace.log",
        str(HERE / "splitk.py"),
        "--placement", a.placement,
        "--traffic-json", str(out / "scenario.json"),
    ]
    print("Running:", " ".join(command), flush=True)
    started = time.perf_counter()
    with (out / "simulation.log").open("w", encoding="utf-8") as log:
        completed = subprocess.run(command, cwd=root, stdout=log,
                                   stderr=subprocess.STDOUT, text=True)
    metrics = {'gem5_elapsed_seconds': time.perf_counter() - started,
               'gem5_return_code': completed.returncode}
    if sys.platform.startswith('linux'):
        import resource
        metrics['gem5_peak_rss_kib'] = resource.getrusage(resource.RUSAGE_CHILDREN).ru_maxrss
    (out / 'run_metrics.json').write_text(json.dumps(metrics, indent=2) + '\n', encoding='utf-8')
    if completed.returncode:
        raise SystemExit(f"gem5 failed with exit code {completed.returncode}. See {out}/simulation.log")
    subprocess.run([sys.executable, str(HERE / "verify_schedule.py"), str(out)],
                   cwd=HERE, check=True)


if __name__ == "__main__":
    main()
