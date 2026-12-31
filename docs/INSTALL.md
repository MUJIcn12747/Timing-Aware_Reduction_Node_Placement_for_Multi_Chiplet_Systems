# 安装与最小仿真

## 依赖

无需 gem5 的分析脚本使用 Python 3.10 或以上版本和标准库：

```bash
python3 -B examples/run.py model
python3 -B tools/check_results.py
```

实际 Garnet 仿真需要 gem5 v25.1.0.1、`Garnet_standalone` 协议和本项目增加的逐流定时发包字段。Linux / Ubuntu WSL 上可按 gem5 v25.1.0.1 官方说明安装工具链。下面列出 Ubuntu 22.04 上常用的基础包：

```bash
sudo apt-get update
sudo apt-get install -y build-essential git scons python3-dev python3-pip m4 \
  zlib1g-dev libprotobuf-dev protobuf-compiler libprotoc-dev \
  libgoogle-perftools-dev libboost-all-dev libhdf5-dev libpng-dev pkg-config
```

取得上游源码：

```bash
git clone --depth 1 --branch v25.1.0.1 \
  https://github.com/gem5/gem5.git "$HOME/gem5"
```

## 安装定时发包扩展

`tools/install_tester.py` 只修改 gem5 源码目录中的三个 Garnet synthetic tester 文件。已知原版内容和项目版本均有固定 SHA-256。工具会先完整检查三个目标，再开始写入。如果检测到未知本地修改，则停止且不改写其他文件。它不会下载文件、不会覆盖不认识的内容，也不会编译 gem5。

先做只读检查：

```bash
python3 -B tools/install_tester.py "$HOME/gem5" --check
```

对于从上游克隆的新 gem5 树，检查会报告有三个文件待安装，并以非零状态退出，这是预期状态。若是已有的 gem5 树，则用此步骤确认本地扩展处于已安装状态。之后安装：

```bash
python3 -B tools/install_tester.py "$HOME/gem5"
```

项目附带的三个已测试版本位于 `third_party/gem5-v25.1.0.1/`，保留了 gem5 源码的版权头。已包含本项目修改的本地源码会显示无需改动。仓库中保留的 `splitk_garnet/apply_schedule_patch.py` 是兼容入口，会调用上述同一个安全安装器。

## 构建

```bash
cd "$HOME/gem5"
scons defconfig build/NULL build_opts/NULL
scons setconfig build/NULL PROTOCOL=Garnet_standalone \
  RUBY_PROTOCOL_MI_example=n RUBY_PROTOCOL_Garnet_standalone=y
scons build/NULL/gem5.opt -j2
```

完整编译耗时取决于主机。这里以 `-j2` 控制并行度。编译完成后，可回到本仓库并指定 gem5 根目录：

```bash
cd /path/to/splitk-garnet
export GEM5_ROOT="$HOME/gem5"
python3 -B examples/run.py gem5 --route xy
```

`GEM5_ROOT` 必须是含 `build/NULL/gem5.opt` 与 `configs/` 的 gem5 源码根目录。也可以在命令中使用 `--gem5 "$HOME/gem5"`。

## 运行输出

运行器为每次实验创建一个新的 `outputs/demo-*/` 目录，保存场景、运行参数、日志和经过检查的结果摘要。检查条件为 588 个收到的包、2,940 个 flit、7,840 flit-hop 与 3,920 跨片 flit-hop。默认删除较大的逐 flit trace。使用 `--keep-trace` 保留 trace 供检查。

```bash
python3 -B examples/run.py gem5 --route xy --keep-trace
python3 -B examples/run.py gem5 --route table --output /tmp/splitk-demo
```

运行不会复用或覆盖已有输出目录。多路径 TABLE 结果受随机最短路径选择和并行时序影响，报告中的 cycles 是已记录的一次运行值。

## Python 自检

```bash
python3 -B splitk_garnet/selftest.py
python3 -B splitk_garnet/real_workload/timing_selftest.py
bash splitk_garnet/real_workload/multipath_v1/run_step0_checks.sh
```

这些检查能验证模型、计划及数据一致性。除最后一个脚本中的独立 dry checks 外，它们不替代 gem5 的全新编译和端到端网络测量。
