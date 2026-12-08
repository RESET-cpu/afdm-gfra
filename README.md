# AFDM-GFRA · Luo 逐径路线

[论文](paper/main.pdf) · [源文件](paper/) · [版权说明](RIGHTS.md)

`paper-code-new` 对应逐径模型与方案 C。原路线保存在 [paper-code](https://github.com/RESET-cpu/afdm-gfra/tree/paper-code) 分支。当前定稿图 4–7 和表 IV 的[绘图数据与校验说明](results/paper/README.md)独立存放在 `results/paper/`。其余编号结果目录沿用原路线。重绘定稿与复算表 IV 无需下载模型权重。

## 下载与运行

请安装 Python 3.11 或以上版本和 Git LFS。以下检查用 CPU 即可运行，训练与完整实验队列需要 CUDA 版 PyTorch。

```powershell
git lfs install
git clone --branch paper-code-new --single-branch https://github.com/RESET-cpu/afdm-gfra.git
cd afdm-gfra
git lfs pull
python -m pip install -r requirements.txt
python run_experiments.py assets
python run_experiments.py smoke
python run_experiments.py status
```

`smoke` 在同一个 12 帧场景中分别运行 GP-MP 和 GP-MP-PE，各做一次 CPU 迭代。权重由 [FINAL.json](FINAL.json) 和 [BINDING.json](models/BINDING.json) 指定。已知相位版本按中间帧对齐导频，消息传递结束后修正信道。估计相位版本从接收信号估计用户的公共相位。

## 实验与绘图

[命令入口](src/experiment/cli.py)调用[实验代码](src/experiment/run.py)。[场景生成与评分](src/experiment/protocol.py)、[统计汇总](src/experiment/report.py)和[绘图](src/plot/)共用[实验配置](src/experiment/config.py)。

| 实验 | 参数 | 实现 | 绘图 |
|---|---|---|---|
| 单次去噪 | [channel_denoising.json](src/configs/experiments/channel_denoising.json) | [channel_denoising.py](src/experiment/channel_denoising.py) | [channel_denoising.py](src/plot/channel_denoising.py) |
| 导频帧数 | [pilot_frames.json](src/configs/experiments/pilot_frames.json) | [receivers.py](src/experiment/receivers.py) | [performance.py](src/plot/performance.py) |
| 收敛与 SNR 消融 | [ablation.json](src/configs/experiments/ablation.json) | [ablation.py](src/experiment/ablation.py) | [convergence.py](src/plot/convergence.py)、[performance.py](src/plot/performance.py) |

导频实验按各帧数的实际接收功率加噪。收敛与 SNR 实验共用导频配置中的用户数、活动概率、信道模型和参考帧数。接收机迭代参数取自 [GP-MP](src/configs/gp_mp.json) 和 [STMP](src/configs/stmp.json) 模型配置。单次去噪直接向信道样本加噪。

运行记录保存在 `results/q12/`，每个副本有自己的协议、进度和图。无参数只查状态。以下命令会启动指定实验或重绘已有完整结果。

```powershell
python run_experiments.py run pilot cuda GP_MP GP_MP_PE
python run_experiments.py run conv cuda A B C
python run_experiments.py run conv cpu D
python run_experiments.py report conv
```

`run` 支持 `denoise`、`pilot`、`conv` 和 `scan`。同一组合先完成 `conv` 再跑 `scan`。完整队列用 `resume`，需要本地 STMP 三个网络齐备。已登记的外部批次不会在此处自动续跑。

## 训练与 STMP

训练代码和配置分别在 [src/train/](src/train/) 和 [src/configs/training/](src/configs/training/)。[data/](data/) 包含样本编号和训练统计量，初始权重在 [models/initialization/](models/initialization/)，已完成的训练记录在 [records/training/](records/training/)。

推断所需的权重通过 Git LFS 提供。重新训练还需要将逐径训练集和验证集 `train_channel.npy`、`validation_channel.npy` 放入 `data/`。这两个原始数组未随源码上传，校验值见 [prior.json](models/luo/gp_mp/prior.json) 的 `sample_files_sha256`。

GP-MP 的 `gp-mp-first`、`gp-mp-second` 和 `gp-mp-activity` 分别接受 `preflight` 和 `train`。后两项默认使用本目录已选定的一阶网络。新训练结果写入 `results/`，不会自动替换接收机权重。

备齐训练数据后可执行以下检查，两项均不更新网络。第二项会将已完成的逐径 STMP 一阶网络及训练记录复制到本地训练目录。

```powershell
python run_experiments.py train gp-mp-second inspect
python run_experiments.py prepare-stmp
```

整理时 STMP 二阶网络和活动分类器尚未全部训练完成。一阶网络可用于去噪。若已有完整的逐径 STMP 训练结果，执行 `python run_experiments.py import-stmp "完整训练目录的绝对路径"`。该目录应包含 `first/`、`second/` 和 `activity/`。导入时校验训练轮数、先验、权重和网络之间的对应关系，之后只读本地副本。

也可以在本目录执行完 `prepare-stmp` 后独立训练余下两项。以下命令会实际启动训练。

```powershell
python run_experiments.py train stmp --stage second --teachers run --output results/stmp
python run_experiments.py train stmp --stage activity --teachers run --output results/stmp
python run_experiments.py import-stmp results/stmp
```
