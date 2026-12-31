# 复现实验与核对结果

本项目用 ResNet-50 的一层卷积构造通信需求。用计算计划推算部分和何时就绪，再由 gem5 Garnet 模拟数据传送。所有命令从仓库根目录运行，构建方法见[安装说明](INSTALL.md)。

## 1. 从卷积生成流量

选择 conv4_x 中输入和输出均为 1 × 256 × 14 × 14 的 3 × 3 卷积，步长为 1。展开后 M = 14 × 14 = 196，K = 3 × 3 × 256 = 2304，N = 256。四片各分到 576 个 K 维元素，输出按 3、3、4、4 行切分。每片都计算四块的部分和。

每个 FP32 部分和占 4 B。以第一个块为例，每片要生成 3 × 14 × 256 × 4 = 43,008 B，对应 672 个 64 B 数据包。实验将**包数**缩小为原来的 1/16，得到 42 包。另一个小块也为 42 包，两个大块各为 56 包。每块本地留一份，其余三份上网，合计 3 × (42 + 42 + 56 + 56) = 588 包。每包携带 64 B 数据和 8 B 头，链路宽 16 B，需要向上取整到 5 flit，因此一批共有 2,940 flit。实验没有额外背景流量。排队行为随包数变化，收齐周期不能直接乘 16 换算成整层推理延迟。

[负载生成](../splitk_garnet/real_workload/generate.py) · [F0 输入样例](../examples/F0.json) · [发包计划](../splitk_garnet/traffic.py)

## 2. 由计算计划选汇总节点

每片依次计算四块。F 表示循环顺序，R 表示反向，数字表示把计算顺序分配给芯粒时的循环偏移。各块计算时长设为 (28, 28, 37, 37) × k 周期。时刻从第一份部分和就绪算起。时序策略使用预计就绪矩阵 R 和各块包数。行对应输出块，列对应芯粒。实际发包由真实场景的就绪矩阵控制，每个源每周期请求一包，实际注入和到达还受背压约束。

| F0，k = 8 | 芯粒 0 | 芯粒 1 | 芯粒 2 | 芯粒 3 |
|---|---:|---:|---:|---:|
| C0 | 0 | **816** | 592 | 296 |
| C1 | 224 | 0 | **816** | 520 |
| C2 | 520 | 296 | 72 | **816** |
| C3 | **816** | 592 | 368 | 72 |

四个输出块分别选一个互不相同的汇总芯粒。放置 1230 表示 C0、C1、C2、C3 分别在芯粒 1、2、3、0 收齐。

1. **总量策略**先最小化最忙有向链路的累计包数，再比较各链路包数的平方和，最后用编号消除并列。TABLE 用各最短路径的概率计算期望负载。主实验中两种路由均选 0123。
2. **时序策略**先计算最大块 C2、C3 在四片上的就绪跨度。两块中较大的跨度若不超过 2 × 56 × 5 = 560 周期，则回退到校准放置 2301。这个阈值对应接收端连续接收两股大块流的服务时间。超过此值时，枚举 24 种放置，最大化四份本地部分和的就绪时刻之和，让晚完成的部分和尽可能留在本地。同分按 XY 总量分数和编号选取。F0 的两个大块跨度均为 744 周期，选 1230，分数为 4 × 816 = 3264。该分数只用于排序。
3. **固定对照**始终使用同一个位置。示例中的 `fixed` 和历史表的 `ref` 均指 2301。比较各路由下表现最好的固定位置时，XY 用 2301，TABLE 用 1230。两者是根据历史结果确定的对照。

[时序算法](../splitk_garnet/real_workload/timing_policy.py) 在决策时不读取仿真结果。独立的 [XY 预测模型](../splitk_garnet/real_workload/flit_model.py) 估算收齐时间。下列命令依次展示正确计划、起点误判和小跨度回退。

```bash
python3 -B examples/run.py model
python3 -B examples/run.py model --order F0 --planned F1
python3 -B examples/run.py model --order F0 --k 6
```

三次分别选 1230、0123、2301。把 `model` 换成 `gem5` 即可测量收齐周期。TABLE 只提供放置计划与仿真实测。

## 3. 测量与核对四片结果

4 × 4 Mesh 每个相邻的 2 × 2 区域代表一片。网络频率 1 GHz，每周期 1,000 tick，路由器延迟 1 周期。32 条片内有向链路延迟 1 周期，16 条片间有向链路延迟 4 周期，信用返回链路采用相同延迟。每个虚拟网络有 4 条 VC，每条数据 VC 深度为 4 flit。XY 水平优先。TABLE 在等权最短下一跳中随机选择，不读取拥塞状态。

收齐周期等于最后一份本地部分和就绪时刻与最后一个远端尾 flit 抵达时刻中的较大者，减去首份部分和的就绪时刻。仿真停止时间另外留了排空余量。总包数和总转发量相同并不保证每条链路的负载相同。

```bash
python3 -B examples/study.py --plan
python3 -B examples/study.py --jobs 2
python3 -B tools/check_results.py
```

前两行规划和运行 8 个调度 × 4 个候选位置 × 2 种路由。四个位置覆盖同方向下所有正确和错误预测会选出的 0123、1230、2301、3012。新结果写入 `outputs/study-*/measurements.csv` 和 `summary.json`。最后一行独立检查**随包**的 [64 项复跑数据](../reference/replay/measurements.csv)，逐行对照历史 [XY](../splitk_garnet/real_workload/timing_gem5_v2/order.csv) 和 [TABLE](../splitk_garnet/real_workload/multipath_v1/comparison_v2/runs.csv) 实测。可按 order、route、placement 将新结果与复跑表对齐比较。读取 CSV 时将 placement 保留为字符串，以免丢失 0123 的前导零。

设正确计划的平均时间为 C，起点误判时另三个同方向起点等概率，错误计划的平均时间为 W。误判概率为 q 时，期望时间为 T(q) = (1 − q)C + qW。相对基线 B 的收益为 1 − T(q)/B，交点为 (B − C)/(W − C)。该交点只适用于指定的误判分布。

| 路由 | 正确 C | 错误 W | 总量基线 | 对总量交点 | 最佳固定 | 对最佳固定交点 |
|---|---:|---:|---:|---:|---:|---:|
| XY | 1087.25 | 1266.833 | 1215.75 | 71.55% | 1196.75 | 60.97% |
| TABLE | 996.375 | 1229.875 | 1184 | 80.35% | 1164.5 | 72.00% |

周期数来自[统计表](../splitk_garnet/real_workload/multipath_v1/comparison_v2/thresholds.csv)。可用以下原始入口进一步复跑多路径测试。后两项分别为合并相同选择后的 40 个组合和 TABLE 全部 192 个组合，会产生更多日志。

```bash
MP=splitk_garnet/real_workload/multipath_v1
bash "$MP/run_step0_checks.sh"
bash "$MP/run_step1_smoke.sh"
bash "$MP/run_step3_main.sh"
bash "$MP/run_step4_oracle.sh"
```

## 4. 扩展到 8、16 片

四个输出块保持不变。每片仍对应 2 × 2 个路由器。8 片按 2 × 4 排列，对应 4 × 8 个路由器。16 片按 4 × 4 排列，对应 8 × 8 个路由器。每块有 n − 1 个远端来源，每批共 4(n − 1) 股流、196(n − 1) 包。

```bash
python3 -B examples/scale.py plan --chips 8
python3 -B examples/scale.py gem5 --chips 8 --route xy --policy gated
python3 -B examples/scale.py plan --chips 16
python3 -B examples/scale.py gem5 --chips 16 --route xy --policy gated
```

单例使用 F0、base、XY。8 片实测 2103 周期，16 片实测 4607 周期，对应松弛下界 2036、4276 周期。[下界计算](../chiplet_scale_v1/design.py) 只考虑最短传播时间、就绪和接收端每周期至多一个 flit 等约束。1 − 下界/实测值是潜在节省比例的上限，并不保证能达到。

多种子实验另用 TABLE 和不同的芯粒起始偏移。[三个路由种子](../reference/seeds/measurements.csv) 307、401、503 共测 240 项，233 项完成，7 项 16 片仿真未排空。仅比较[候选全部完成的共同样本](../reference/seeds/by_case.csv)。8 片共 24 组，16 片共 17 组。固定放置相对总量节省 4.10%、6.26%。按调度查表相对该固定放置节省 0.41%、−1.26%。

[保守切换](../chiplet_scale_v1/timing_value/test_switch.py) 仅在同一调度下某候选在三个旧种子中都比固定位置快至少 1% 时才切换。用 809、977 两个新种子做[独立验证](../reference/switch/all_orders.csv)。8 片有效 15/16 组，3 胜 11 平 1 负，平均节省 0.66%。16 片有效 16/16 组，1 胜 14 平 1 负，平均节省 0.28%。多数时候沿用固定位置，增益小且对路由种子敏感。缺失样本不计为平局。这里只比较有限候选，无法断言全局最优。

## 5. 复现范围

核心运行只需要 Python 标准库和已编译的 gem5。历史实验、分析和制图源码均保留。早期流水线可能校验旧的构建哈希、依赖前序阶段目录或需要原始全量 trace。推荐从 `examples/` 中的独立入口运行，避免向旧结果目录写入新数据。

重制四片问答报告可安装 ReportLab，将 `FONT_DIR` 指向含 msyh.ttc 和 msyhbd.ttc 的字体目录，再运行 `python3 -B splitk_garnet/real_workload/four_chiplet_note_v4/report.py --preview`。脚本读取保留的 48 条链路与首个示例头 flit 事件摘录。其他历史制图脚本还可能需要 Pillow、Poppler 或原始数据。项目不附带字体、模型权重、编译产物或全量 trace。
