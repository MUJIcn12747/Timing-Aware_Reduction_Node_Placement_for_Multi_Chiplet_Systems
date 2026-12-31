# 项目仓库与下载方式

[改进时序策略及80组XY复现步骤](../placement_v2/README.md) · [汇报幻灯片](presentation.pptx) · [六组结果](../reference/placement_v2/summary.csv)

[GitHub 项目主页](https://github.com/MUJIcn12747/Timing-Aware_Reduction_Node_Placement_for_Multi_Chiplet_Systems)

仓库的 `main` 分支和根目录下的 `splitk-garnet.zip` 均包含本次提交的项目代码、配置、示例、精简实测表和报告。压缩包内不再嵌套另一个压缩包。使用 Git 克隆或下载压缩包后进入项目根目录，按照[安装说明](INSTALL.md)和[复现说明](REPRODUCE.md)运行。

- 四片工作负载可从 `examples/run.py` 开始。
- 8 片和 16 片各汇总一个块的实验入口为 `examples/scale.py`，完整对照见 `chiplet_scale_v1/direct/study.py`。
- 结果与统计口径见 [8 片与 16 片报告](scale-validation.pdf)和[逐项记录](../reference/direct/measurements.csv)。

项目未附 gem5 编译产物、全量轨迹、字体和模型权重。第三方源文件的版权与许可信息见 [gem5 来源说明](GEM5_SOURCES.md)。本仓库未为原创部分另选许可证。
