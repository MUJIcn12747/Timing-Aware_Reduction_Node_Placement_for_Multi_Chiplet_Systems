# Timing-Aware Reduction Node Placement for Multi-Chiplet Systems

PKUSoc2026 Final Project

**多芯粒系统中基于计算时序预测的部分和归约节点放置研究**

This repository contains the course project on placing four Split-K partial-sum reductions in a chiplet network. It includes the gem5/Garnet workload and schedule extension, experiment scripts, small recorded inputs and result tables, scale-out examples, and the project reports.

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

To see the scale-out inputs and bounds without gem5:

```bash
python3 -B examples/scale.py plan --chips 8 --policy gated
python3 -B examples/scale.py plan --chips 16 --policy gated
```

Run one selected scale-out case at a time:

```bash
python3 -B examples/scale.py gem5 --chips 8 --route xy --policy gated
python3 -B examples/scale.py gem5 --chips 16 --route xy --policy gated
```

The latter can take longer and may expose the deadlock or incomplete-drain cases recorded in the original study. A failed or incomplete case is reported and remains in its own output directory.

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

The scale-out data is less decisive. It contains 233 completed rows from 240 planned runs for three route seeds in the 8/16-chiplet study. Seven 16-chiplet rows did not complete, so the reports retain the shared completed sample rather than treating missing rows as successful. In a separate validation using seeds 809 and 977, the guarded selector's paired mean change versus fixed placement was +0.66% at 8 chiplets and +0.28% at 16 chiplets. Most comparisons tied. The evidence does not show that timing placement reliably improves with chiplet count.

Use `python3 -B tools/check_results.py` to recompute the compact main-study averages and check them against the archived table. The sources and counts for recorded measurements are described in [reproduction notes](docs/REPRODUCE.md).

## Repository map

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
