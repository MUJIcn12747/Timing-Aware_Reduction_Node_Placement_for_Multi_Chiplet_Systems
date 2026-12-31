# 复现实验与核对结果

[改进时序策略及80组XY复现步骤](../placement_v2/README.md) · [汇报幻灯片](presentation.pptx) · [六组结果](../reference/placement_v2/summary.csv)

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

## 4. 将原算法扩展到 N 片和 N 个输出块

保持每片 2 × 2 个路由器，8 片为 4 × 8 路由器，16 片为 8 × 8 路由器。沿 K 维均分，单片分别负责 288 和 144 项。原有四块各自拆成 N/4 个子块，每片计算全部 N 块，并汇总其中一块。这样每块都有唯一的最晚来源，避免重复四片调度造成并列。

### 输入、放置与网络

- [负载与放置](../chiplet_scale_v1/direct/model.py) 把每个原块的包数按累积比例向下取整后作差。8 片各块依次为 21、21、28、28 包，重复两次。16 片为 10、10、14、14、11、11、14、14 包，重复两次。每个来源在扣除本地保留块之前一共 196 包。每批有 N(N−1) 股远端流和 196(N−1) 包。8 片共 1,372 包，16 片共 2,940 包。
- 原块计算时长 224、224、296、296 周期均分给对应子块，单片总计划时长固定 1,040 周期，时刻从首份部分和就绪算起。此为控制通信时序的假设，未按算力随片数增加缩短总计算时间。Fj 中芯粒 c 从块 (c+j) mod N 正向轮转，Rj 则将该序列反向。每种规模覆盖全部 2N 种调度。
- [端口与路由](../chiplet_scale_v1/scale_config.py) 用块号对 4 取余确定片内端口。同源的多股流按就绪时间依次请求，背压可推迟注入。数据与信用链路延迟片内 1 周期、片间 4 周期。使用 4 个数据 VC，每个深 4 flit。TABLE 代表等权随机最短路由。种子 307、401、503 用于该版 Garnet 的 C 随机数生成器。
- 总量放置从顺序、逆序、平移半圈三个初始排列出发，交换两个汇总片，依次最小化预计的有向边峰值包数、包数平方和、编号序列。TABLE 对可选下一跳平分流量。它是静态局部搜索基线，未宣称全局最优。
- 时序放置用匈牙利算法最大化各块留在本地的预计就绪时刻之和，复杂度 O(N³)。在这些输入里每行最大值唯一，各行最晚片互异，程序逐行断言最优。算法只使用计算计划。相同总包数并不保证各链路流量或总跳数相同。
- 设 Q 为每块从单个来源接收的最大包数，D 为这些最大块在各片之间的最大就绪跨度。带门槛策略仅在 D > (N−2) × 5 × Q 时使用时序匹配。门槛近似其余 N−2 股流占用接收端的时间。四片回退到原先校准的 2301，扩展组回退到该路由下的总量放置。无门槛对照始终匹配。

### 运行与核对

```bash
python3 -B examples/scale.py plan --chips 8 --order F0
python3 -B examples/scale.py gem5 --chips 8 --route xy --policy gated
python3 -B examples/scale.py gem5 --chips 16 --route xy --policy latest
python3 -B chiplet_scale_v1/direct/test_direct.py
python3 -B chiplet_scale_v1/direct/study.py --smoke --jobs 2
python3 -B chiplet_scale_v1/direct/study.py --jobs 2
python3 -B chiplet_scale_v1/direct/check_drain.py
python3 -B chiplet_scale_v1/direct/analyze.py reference/direct/measurements.csv
python3 -B tools/check_results.py
```

单例可用 `--route table --seed 307` 和 `--policy volume`。运行目录随机生成，重跑不会覆盖前一批。主实验对每个调度测一次 XY 和三次 TABLE，各取总量与强制时序两个放置。门槛策略复用选中放置的记录。共 (16+32) × 4 × 2 = 384 项，241 项在 8,192 周期内收齐。单例与额外截止时间复测不计入主样本。

[原始表](../reference/direct/measurements.csv) 中 owners 按块给出汇总片，policies 记录共享该放置的策略。tail 是最后一份远端尾 flit 到达周期，local 为最晚本地就绪周期，cycles 取两者较大值。peak 是最忙有向链路累计 flit，hops 和 cross 为总及跨片 flit-hop。critical 为最晚收齐远端数据的块，first 和 idle 是对应接收端首次收包的周期与中间空闲周期。multi 为实际使用多条路径的流数。未收齐时保留输入和状态，测量栏留空。

[汇总表](../reference/direct/summary.csv) 按规模、路由、调度、种子配对。仅在双方收齐时计算平均周期和胜平负。收益为 100% × (1 − 时序平均周期 / 总量平均周期)。8 片 D=892 超过 840，XY 节省 6.25%，TABLE 在 46/48 组中平均多用 13.68%。16 片 D=966 低于 980，门槛策略全回退。强制匹配在 XY 平均多用 41.17%，TABLE 仅 1/96 组双方完成，须同时报告完成率。[延长截止时间的复测](../reference/direct/drain.csv) 只观察了两个未完成样本，不能据此确定根因。

早期保持四个输出块的对照可用 `python3 -B examples/scale_four_blocks.py gem5 --chips 8 --route xy --policy gated` 单独运行。该对照的 [模型](../chiplet_scale_v1/design.py) 和 [结果](../reference/scale/summary.csv) 与本节 N 块实验分开保存。

## 5. 复现范围

核心运行只需要 Python 标准库和已编译的 gem5。历史实验、分析和制图源码均保留。早期流水线可能校验旧的构建哈希、依赖前序阶段目录或需要原始全量 trace。推荐从 `examples/` 中的独立入口运行，避免向旧结果目录写入新数据。

重制四片问答报告可安装 ReportLab，将 `FONT_DIR` 指向含 msyh.ttc 和 msyhbd.ttc 的字体目录，再运行 `python3 -B splitk_garnet/real_workload/four_chiplet_note_v4/report.py --preview`。脚本读取保留的 48 条链路与首个示例头 flit 事件摘录。其他历史制图脚本还可能需要 Pillow、Poppler 或原始数据。项目不附带字体、模型权重、编译产物或全量 trace。
