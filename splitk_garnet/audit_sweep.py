"""Read-only audit for the 4x4 Split-K one-batch sweep. Run with python3 audit_sweep.py."""
from collections import Counter, defaultdict
from itertools import product
import json
from pathlib import Path
import re

from sweep import CORE_FILES, config_signature, digest
from traffic import TICKS_PER_CYCLE, chip, expected_load, route, workload
from verify import FLIT, GENERATED, ROUTER, check_config, check_stats, require

HERE = Path(__file__).resolve().parent
ROOT = HERE / "sweeps" / "all_placements"
GRANT = re.compile(r"SwitchAllocator at Router (\d+) granted outvc (\d+) at outport (\w+)")
CREDIT = re.compile(r"Router (\d+) OutputUnit (\w+) incrementing credit:0 for outvc (\d+)")


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def trace_data(path, flows):
    arrivals, grants, credits, paths = {}, {}, defaultdict(list), defaultdict(list)
    requests, ids = Counter(), defaultdict(set)
    for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        tick = line.partition(":")[0].strip()
        if not tick.isdigit():
            continue
        t = int(tick) / TICKS_PER_CYCLE
        if gen := GENERATED.search(line):
            require(t == 0, "asynchronous generation")
            requests[tuple(map(int, gen.groups()))] += 1
        if credit := CREDIT.search(line):
            router, port, vc = credit.groups()
            credits[int(router), port, vc].append(t)
        router, grant = ROUTER.search(line), GRANT.search(line)
        received = "Recieved flit:" in line or "Received flit:" in line
        if not (router or grant or received):
            continue
        packet, flit, size, vnet, src, dst = map(int, FLIT.search(line).groups())
        require((size, vnet, dst) == (5, 2, flows[src]) and 0 <= flit < 5, "bad flit")
        ids[src].add(packet)
        if router:
            paths[src, flit].append((int(router[1]), t))
        elif grant:
            grants[src, flit, int(grant[1])] = (t, grant[3], grant[2])
        elif received:
            require((src, flit) not in arrivals, "duplicate arrival")
            arrivals[src, flit] = t
    require(requests == Counter(flows.items()) and len(arrivals) == 60, "traffic mismatch")
    require(all(len(v) == 1 for v in ids.values()) and len(set.union(*ids.values())) == 12,
            "packet ID mismatch")
    for src, dst in flows.items():
        for i in range(5):
            require([n for n, _ in paths[src, i]] == route(src, dst), "route mismatch")
    return arrivals, grants, credits, paths


def inspect_case(row, critical, samples):
    p = row["placement"]
    folder = ROOT / "runs" / p
    require((folder / "placement.txt").read_text().strip() == p, p)
    sig = config_signature(folder)
    require(read(folder / "validated.json") == dict(placement=p, config_signature=sig), p)
    log = (folder / "simulation.log").read_text(encoding="utf-8")
    require("Ruby main protocol = Garnet_standalone" in log and
            "Simulation stop tick: 256000 Network Tester completed simCycles" in log, p)
    flows = workload(p)
    check_config(folder)
    check_stats(folder, flows)
    arrivals, grants, credits, paths = trace_data(folder / "trace.log", flows)
    load = expected_load(flows)
    peak = max(load.values())
    blocks = [max(arrivals[src, 4] for src in flows if (src // 4 % 2)*2 + src % 2 == j)
              for j in range(4)]
    batch = max(blocks)
    require(sum(load.values()) == 160 and
            sum(v for (a, b), v in load.items() if chip(a) != chip(b)) == 80, p)
    require(Counter(len(route(s, d))-1 for s, d in flows.items()) == {2: 8, 4: 4}, p)
    expected = dict(placement=p, injected_packets=12, received_packets=12, received_flits=60,
                    flit_hops=160, cross_chiplet_flit_hops=80, peak_directed_link_flits=peak,
                    busiest_links=[f"{a}->{b}" for (a,b),v in sorted(load.items()) if v == peak],
                    last_tail_tick=batch*TICKS_PER_CYCLE, batch_cycles=batch)
    require(expected == read(folder / "summary.json") and max(arrivals.values()) == batch, p)
    require(all(row[k] == v for k,v in expected.items()) and blocks == row["block_cycles"], p)
    # Empirical rule, only for this sweep.
    paired = p[0] == p[2] or p[1] == p[3]
    require(peak == (20 if paired else 10), p)
    require(batch == (33 if paired else 32 if max(p[:2]) >= "2" else 31), p)
    for src, dst in flows.items():
        if arrivals[src, 4] != batch:
            continue
        require(len(paths[src, 4]) == 5, p)
        prev, ready = paths[src, 4][-2]
        sent, port, vc = grants[src, 4, prev]
        head = paths[src, 0][-1][1]
        local = grants[src, 0, dst][0]
        times = credits[prev, port, vc]
        event = (batch, ready, sent, head, local, sent in times)
        critical[event] += 1
        if p in ("0123", "2301", "0000", "0011", "0213"):
            samples[p, src, dst] = (event, paths[src, 4], times)
    return sig, (peak, batch), len(set(p))


def main():
    manifest = read(ROOT / "manifest.json")
    require(manifest["sources_sha256"] == {f: digest(HERE / f) for f in CORE_FILES}, "code changed")
    rows = read(ROOT / "results.json")
    require(sorted(r["placement"] for r in rows) == ["".join(x) for x in product("0123",repeat=4)],
            "incomplete or duplicated placement")
    signatures, counts, by_owners, critical, samples = set(), Counter(), Counter(), Counter(), {}
    for row in rows:
        signature, group, owners = inspect_case(row, critical, samples)
        signatures.add(signature)
        counts[group] += 1
        by_owners[owners, group[1]] += 1
    require(len(signatures) == 1, "inconsistent configuration")
    summary = read(ROOT / "analysis.json")
    require(summary["full_sweep_complete"] and summary["verified_placements"] == len(rows), "incomplete")
    for g in summary["groups"]:
        peak = g["peak_directed_link_flits"]
        cases = {r["placement"]: r["batch_cycles"] for r in rows if r["peak_directed_link_flits"] == peak}
        require(len(cases) == g["count"], "group size")
        for op, field, name in [(min, "min", "fastest"), (max, "max", "slowest")]:
            t = op(cases.values())
            require(t == g[field + "_batch_cycles"] and
                    sorted(p for p,v in cases.items() if v == t) == sorted(g[name + "_placements"]), name)
    print("PASS: all 256 placements, one config, all routes & empirical rule")
    print("peak, batch", counts)
    print("distinct chiplets, batch", by_owners)
    print("critical tails: batch, penultimate input/grant, head at destination/local grant, credit returned at grant")
    for k, n in sorted(critical.items()):
        print(k, n)
    for key, value in sorted(samples.items()):
        print(key, value)


if __name__ == "__main__":
    main()
