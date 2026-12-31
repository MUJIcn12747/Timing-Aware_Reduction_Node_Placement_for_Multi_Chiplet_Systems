# Timing-Aware Reduction Node Placement for Multi-Chiplet Systems

PKUSoc2026 Final Project

**多芯粒系统中基于计算时序预测的部分和归约节点放置研究**

This repository contains the course project on placing Split-K partial-sum reductions on 4, 8 and 16 chiplets. It includes the gem5/Garnet workload and schedule extension, experiment scripts, small recorded inputs and result tables, scale-out examples, and the project reports.

The project asks whether a placement decision can use the **planned time at which each chiplet produces a partial sum**, and how that advantage changes when the estimate is wrong. A four-chiplet XY and multi-route experiment is the main result. The 8- and 16-chiplet experiments are bounded extensions. They are provided as selected cases and compact recorded data, not as a claim that every placement was exhaustively searched.

## Start here

The pure-Python placement and route model has no third-party Python dependencies:

```bash
python3 -B examples/run.py model
```

It prints the planned ready-time matrix, chosen reduction placement, packet totals, and a model prediction. The default example is the F0 schedule, (k=8), with the timing strategy and XY routing.

To run a real gem5 measurement, see [installation](docs/INSTALL.md). Point the runner at a gem5 v25.1.0.1 source tree with the schedule-aware tester compiled:

```bash
export GEM5_ROOT="$HOME/gem5"
python3 -B examples/run.py gem5 --route xy
python3 -B examples/run.py gem5 --route table
```

The first command measures the four-chiplet XY case. The second uses Garnet's TABLE routing algorithm with equal link weights. Both make a new output directory under `outputs/` and check that all 588 packets and 2,940 flits arrived. No previous measurement is overwritten.

Representative measurements from the included build and configuration are:

| F0 schedule, (k=8) | Chosen placement | Batch cycles | Multi-route flows |
| --- | ---: | ---: | ---: |
| Timing, XY | 1230 | 1076 | 0 |
| Timing, TABLE | 1230 | 979 | 4 |
| Planned F1, actual F0, XY | 0123 | 1294 | 0 |

TABLE uses stochastic shortest-path choices and may vary by build or seed. Treat the listed value as a recorded example.

## Reproduce the four-chiplet study

The campaign runner is independent of archived run directories. A full reproduction measures 64 distinct cases: eight schedules, four candidate placements per schedule, and two routing modes.

```bash
python3 -B examples/study.py --plan
python3 -B examples/study.py --jobs 2
```

The second command writes a fresh `outputs/study-*/` directory with per-case result files, a measurement table, and a summary. Use `--jobs 1` for a more conservative memory load. Check the bundled 64-case replay against the historic measurements with the following command. To compare a new run, match its measurements.csv to [the bundled measurements](reference/replay/measurements.csv) by order, route and placement.

```bash
python3 -B tools/check_results.py
```

## Improved XY placement on 8 and 16 chiplets

[Presentation](docs/presentation.pptx) · [Algorithm and reproduction](placement_v2/README.md) · [Results](reference/placement_v2/summary.csv) · [All 80 decisions](reference/placement_v2/detail.csv)

The selector compares a static traffic assignment and a late-local assignment with up to two additional placements from pair swaps. It predicts contention at flit granularity before selecting a placement. Measured times are used only for evaluation. Of the 80 evaluated schedules, 70 selected placements already had measurements and 10 required additional gem5 runs.

| XY workload | Chiplets | Original gate vs. volume | Improved vs. volume | Faster / tied / slower vs. volume |
|---|---:|---:|---:|---:|
| One block per chiplet | 8 | 6.25% | 10.62% | 12 / 4 / 0 |
| One block per chiplet | 16 | 0.00% | 0.34% | 3 / 29 / 0 |
| Four blocks | 8 | 0.00% | 0.52% | 2 / 6 / 0 |
| Four blocks | 16 | 0.00% | 1.08% | 2 / 6 / 0 |
| Four blocks with delayed final tasks | 8 | 12.99% | 12.99% | 8 / 0 / 0 |
| Four blocks with delayed final tasks | 16 | 7.30% | 7.30% | 8 / 0 / 0 |

The reported reduction is one minus the ratio of mean batch times. This retrospective comparison covers XY only and excludes offline decision time. Recompute all placements and check the archived measurements from the repository root.

```bash
plan_dir="$(python3 -B placement_v2/plan.py --jobs 2)"
python3 -B placement_v2/validate.py "$plan_dir" --replay
# With gem5 installed, rerun the ten newly selected placements
python3 -B placement_v2/validate.py "$plan_dir" --jobs 2
```

## Direct extension to 8 and 16 chiplets

The main extension assigns one output block per chiplet. It uses the original local readiness score with a maximum-weight assignment and never reads measured times to make decisions. The `gated` policy checks the threshold first. The `latest` control always applies the matching. Both use the same fixed schedule as the `volume` baseline.

```bash
python3 -B examples/scale.py plan --chips 16 --order R15 --route table
python3 -B examples/scale.py gem5 --chips 8 --route xy --policy gated
python3 -B examples/scale.py gem5 --chips 16 --route xy --policy latest
python3 -B chiplet_scale_v1/direct/test_direct.py
python3 -B chiplet_scale_v1/direct/study.py --plan
python3 -B chiplet_scale_v1/direct/study.py --jobs 2
```

Only the two gem5 examples and the last campaign require a compiled simulator. Each run uses a fresh directory under `outputs/`. The full campaign simulates 384 distinct cases. For a 12-run check first use `--smoke --jobs 2`. See [the assignment rule](chiplet_scale_v1/direct/model.py), [all observations](reference/direct/measurements.csv), [paired comparisons](reference/direct/summary.csv) and [the updated report](docs/scale-validation.pdf). The earlier four-block control is available separately as `examples/scale_four_blocks.py`.

## What the model represents

The workload is derived from one ResNet-50 conv4_x 3 x 3, stride-1 convolution, with (M=196, K=2304, N=256). The reduction dimension (K) is split across four chiplets. Four output blocks each receive three remote partial sums. The model uses FP32 accumulators, 64-byte data plus an 8-byte packet header, and a 128-bit link. Each packet therefore occupies

$$
F=\left\lceil\frac{64+8}{16}\right\rceil=5\text{ flits}.
$$

At the recorded scale factor, blocks contain 42, 42, 56, and 56 packets per source. This makes 12 remote streams, 588 packets, and 2,940 flits per batch. The workload keeps these counts and varies the ready times and placement.

The mesh has 16 routers arranged 4 by 4. Each adjacent 2 by 2 router region represents a chiplet. Router-to-router links and credit links are both 1 cycle within a chiplet and 4 cycles across chiplet boundaries. Routers have 1-cycle latency. XY routes horizontal before vertical. TABLE is equal-weight multi-path routing. The measurement stops after foreground packet tails arrive and the assigned local partial sum is ready. It is a network completion metric, not end-to-end inference latency or a full-chiplet compute simulation.

## Placement rule

For block (b), let $R_{b,c}$ be the planned cycle at which chiplet (c) has computed its partial sum. A legal placement (p) assigns one distinct chiplet to each block. The simple timing rule selects

$$
p^*=\arg\max_{p\in S_4}\sum_{b=0}^{3}R_{b,p_b}.
$$

That places each final reduction at a chiplet with a late local result when the four chiplet assignments permit it. The 24 legal placements are small enough to enumerate. When the largest blocks' ready-time span is no greater than $2FN_{max}=560$ cycles, the implementation uses a calibrated fixed placement, 2301. Otherwise it uses the timing score. Ties use the recorded XY volume score and then placement order.

This score is a selector, not a cycle-accurate queue simulator. `flit_model.py` independently predicts a route completion for checks, while gem5 measures actual queuing, credits, and flit traversal. The multi-path study also contains a route-aware expected-volume selector and a timing selector whose ties use expected TABLE route volume. These are distinct candidate policies and are labelled in the scripts and tables.

## Summary of recorded findings

The main eight-schedule data set contains measured timing, volume-selected, and fixed-placement comparisons. With correct schedules, the timing choice averaged 1,087.25 cycles versus 1,215.75 for the XY volume choice and 1,196.75 for fixed placement 2301. In TABLE, it averaged 996.375 cycles versus 1,184.00 for volume selection and 1,164.50 for the best fixed placement 1230. The simulated error model swaps the plan among same-direction schedules. The mean advantage over the fixed placement reaches zero at 60.97% wrong schedules for XY and 72.00% for TABLE.

### Original gate with N blocks on N chiplets

The extension keeps the per-chiplet schedule at 1,040 cycles and subdivides the four original blocks. It measures network completion under controlled compute timing. It does not estimate inference speedup from adding compute resources. Each schedule uses N distinct start offsets. The Hungarian algorithm maximizes the sum of locally retained ready times in O(N³). The gate uses the timing assignment if the largest-block span exceeds (N − 2) × 5 × Q cycles, where Q is the largest per-source packet count. Otherwise the 8/16-chiplet experiment selects the static volume baseline.

| Chiplets | Routing | Pairs completed / planned | Volume cycles | Gated cycles | Time saved |
|---:|---|---:|---:|---:|---:|
| 8 | XY | 16/16 | 1429.25 | 1339.88 | +6.25% |
| 8 | TABLE | 46/48 | 1223.11 | 1390.48 | −13.68% |
| 16 | XY | 32/32 | 1366.78 | 1366.78 | 0.00% |
| 16 | TABLE | 49/96 | 1678.20 | 1678.20 | 0.00% |

The gate selects timing on eight chiplets (892 > 840). It selects volume on sixteen (966 ≤ 980), so the 16-chiplet ties follow from using the same placement. Forcing the matching on 16-chiplet XY increases mean time by 41.17% to 1929.50 cycles. On 16-chiplet TABLE, volume completed 49/96 cases and forced matching completed 2/96. Only 1/96 pairs completed both runs. This small subset cannot establish a general latency advantage.

Of 384 runs, 241 drained by 8,192 cycles. All rows are retained. Means use only pairs completed under both policies, matched by size, routing, schedule and seed. Savings use one minus the ratio of the two paired means. XY uses one deterministic run per schedule. TABLE samples seeds 307, 401 and 503. [Two extended-horizon checks](reference/direct/drain.csv) still had missing packets at 32,768 cycles.

Use `python3 -B tools/check_results.py` to recompute the compact main-study averages and check them against the archived table. The sources and counts for recorded measurements are described in [reproduction notes](docs/REPRODUCE.md).

## Repository map

- `placement_v2/` contains the improved XY selector, its planning script and its independent validation step.

- `examples/` contains a small self-contained runner, a 64-case four-chiplet runner, a selected 8/16-chiplet runner, and the documented trace and link extracts.
- `splitk_garnet/` contains the original four-chiplet workload, schedule, route and audit code.
- `chiplet_scale_v1/` contains scale-out placement models and run scripts.
- `reference/` contains compact CSVs and JSON checks used by the reports. Full packet traces and simulator output logs are deliberately omitted.
- `third_party/gem5-v25.1.0.1/` contains the three schedule-aware tester source files from the tested gem5 build. See its license file and [source notes](docs/GEM5_SOURCES.md).
- `docs/` contains installation and reproducibility notes and the project reports.

See [installation](docs/INSTALL.md), [experiment details](docs/REPRODUCE.md), [schedule implementation](docs/GEM5_SOURCES.md), and the reports [four-chiplet report](docs/four-chiplets.pdf), [multi-route report](docs/multipath.pdf), and [scale validation](docs/scale-validation.pdf).

## Limitations

- The communication workload is based on a real ResNet-50 convolution shape, but the gem5 experiment models scheduled partial-sum packets rather than running the neural-network operator inside gem5.
- The placement rule does not see simulated completion times. It consumes a task schedule and topology inputs only.
- The XY predictor is specific to the modeled configuration. The gem5 output is used as the measured result.
- Multi-path routing and high-chiplet-count runs can produce run-to-run differences, incomplete tails, or network deadlocks. Raw traces for every run are not included.
- Result tables are measurements from the identified gem5 setup. Re-running the experiments regenerates measurements in new directories and does not promise byte-for-byte identical TABLE outcomes.

## License and citation

The original project has no license selected in this repository. Upstream license notices apply to the included gem5 sources. The gem5-derived tester files retain their upstream copyright headers and are accompanied by the gem5 license in `third_party/`.

For academic use, cite this repository and the course project report. The reports describe the tested topology, packet model, schedule selector, and omissions needed to interpret the results.
