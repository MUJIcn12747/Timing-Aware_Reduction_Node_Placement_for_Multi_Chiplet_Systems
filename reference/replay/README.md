# Clean four-chiplet reproduction

These rows come from one new `examples/study.py --jobs 3` run performed from a freshly copied checkout using the already-built gem5 v25.1.0.1 binary with the scheduled tester. The run completed 64/64 cases. The measured CSV was reduced to one line per schedule, route mode and placement. Raw trace and gem5 logs were discarded after the summaries passed the receive-count and route-budget checks.

- `measurements.csv` has one row per newly simulated case. `cycles` is gem5 batch completion in cycles. The local output paths and trace logs are omitted.
- `summary.json` is computed from those 64 rows. It includes the correct-schedule timing choice, volume choice, fixed baseline, mean incorrect-plan timing choice and the error-rate crossing derived from these same samples.

TABLE chooses among equal-weight shortest routes. The result tables preserve this one run's measurements. Repeat TABLE runs can select different paths or differ in cycle timing. This fresh run is also cross-checked against the historical eight-schedule aggregates in `splitk_garnet/real_workload/multipath_v1/comparison_v2/`.
