# gem5 依赖与实现来源

本项目针对 gem5 **v25.1.0.1**。上游仓库和源码链接：

- [gem5 v25.1.0.1 tag](https://github.com/gem5/gem5/tree/v25.1.0.1)
- [Garnet synthetic tester source](https://github.com/gem5/gem5/tree/v25.1.0.1/src/cpu/testers/garnet_synthetic_traffic)
- [Mesh_XY topology](https://github.com/gem5/gem5/blob/v25.1.0.1/configs/topologies/Mesh_XY.py)
- [Garnet router routing](https://github.com/gem5/gem5/blob/v25.1.0.1/src/mem/ruby/network/garnet/RoutingUnit.cc)
- [Garnet network interface](https://github.com/gem5/gem5/blob/v25.1.0.1/src/mem/ruby/network/garnet/NetworkInterface.cc)

## 必要的本地改动

`splitk_garnet/splitk.py` 负责 standalone Ruby 系统接线、Split-K 流量场景、Mesh 结构、路由参数与片内/片间延迟。它将局部 2×2 路由器区域映射到 chiplet。

gem5 原始 synthetic tester 采用持续注入过程，不能从每条流的独立未来起始时刻精确发包。为实现计划时序，项目编译版还修改了三个 gem5 tester 文件：

- `GarnetSyntheticTraffic.cc` 解析场景中的 packet 计划，并在请求时间到达时发包。
- `GarnetSyntheticTraffic.hh` 保存测试器中的计划队列与状态。
- `GarnetSyntheticTraffic.py` 声明 Python 配置参数。

这三份实际编译使用的文件附在 `third_party/gem5-v25.1.0.1/`，其 SHA-256 与安全安装器中的记录对应。各文件保留上游版权头。gem5 的许可文本见同目录的 `gem5-LICENSE`。

## 安全安装

从官方标签取得的三个原始文件有固定 SHA-256。运行 `tools/install_tester.py GEM5_ROOT --check` 可只读检查状态。运行不带 `--check` 的命令时，只有三个目标都能与已知上游散列完全匹配，才会安装项目版本。未知的本地修改会使程序停止，且不会继续写入其他文件。不会修改 gem5 之外的目录。

安装后须重新编译 `build/NULL/gem5.opt`。如果二进制已经包含本项目修改，则不需要重复套用任何旧增量补丁。本仓库保留的 `splitk_garnet/apply_schedule_patch.py` 是历史入口，当前安装应使用安全安装器。

## 不是完整 gem5 镜像

第三方目录仅放入三个扩展源码和 gem5 LICENSE。它不包括 gem5 整个源码树、构建工具、预编译二进制或 gem5 的所有依赖。这避免把完整上游项目复制进课程仓库。完整依赖应从 gem5 v25.1.0.1 官方仓库取得，具体步骤见 [安装说明](INSTALL.md)。
