"""Bundle a lightweight report snapshot. Raw traces stay in the original workspace."""
import hashlib
from pathlib import Path
from zipfile import ZipFile, ZIP_DEFLATED

HERE=Path(__file__).resolve().parent
ROOT=HERE.parent
files=set()
for base in (ROOT,HERE):
    for glob in ('*.py','*.sh'):
        files.update(base.glob(glob))
for pattern in ('figures/*.png','output/pdf/splitk_pacing_report.pdf','next_experiments.md','pacing_report.md',
                'profiles_s16/*.json','results_s16_v1/*.json','results_s16_v1/*.csv','results_s16_v1/*.md',
                'calibration_v1/*.json','calibration_v1/*.csv','calibration_v1/*.md',
                'model_v1/*.json','model_v1/*.csv','pacing_v1/*.json','pacing_v1/*.csv','pacing_v1/*.md',
                'pacing_v1/verified_runs/results.csv','extension_plan/*.json','extension_plan/*.csv',
                'validation_summary.json'):
    files.update(HERE.glob(pattern))
files.add(ROOT/'sweeps/all_placements/results.csv')
files.add(ROOT/'SOURCES.md')
dest=HERE/'output/splitk_pacing_stage.zip'
info="""# Chiplet 归约通信阶段资料

请先阅读 real_workload/output/pdf/splitk_pacing_report.pdf。可编辑正文为 real_workload/pacing_report.md，图片位于同级 figures。脚本和汇总数据按项目相对路径打包，课程原件、WSL、gem5 源码与二进制、原始仿真目录及大型 trace 均未打入本包。

在原工作目录执行 real_workload/next_experiments.md 的后续仿真及审计命令。它们会复用原始目录内的既有测量和输入指纹，不能仅凭此压缩包复核原始日志。extension_plan 只包含下一轮 12 次仿真的预案，不含新测量。阶段 ZIP 为报告快照，与后续结果分开。

若只需在 Windows 重建报告，请安装 Pillow 和 ReportLab，进入 real_workload 后依次执行 python -B pacing_figures.py 和 python -B build_pacing_pdf.py。报告正文按本阶段实测写定，重新绘图不会自动改写结论。文件清单和散列见 SHA256.txt。
"""
with ZipFile(dest,'w',compression=ZIP_DEFLATED,compresslevel=6) as z:
    hashes=[]
    z.writestr('README.md',info.encode('utf-8'))
    for f in sorted(files):
        key=f.relative_to(ROOT).as_posix()
        hashes.append(hashlib.sha256(f.read_bytes()).hexdigest()+'  '+key)
        z.write(f,key)
    z.writestr('SHA256.txt',('\n'.join(hashes)+'\n').encode('utf-8'))
with ZipFile(dest) as z:
    assert z.testzip() is None
    assert all(hashlib.sha256(z.read(k)).hexdigest()==h for h,k in (v.split('  ',1) for v in hashes))
    print(len(z.namelist()),'files,',dest.stat().st_size,'bytes, CRC and SHA256 verified')
