# 论文工作稿 · 2026-12-16

[完整论文](main.pdf) · [LaTeX 主文件](main.tex) · [中文摘要](sections/00_abstract_zh.md) · [写作规范](../reference/writing_profile/IEEE_WRITING_AND_REVIEW_RULES.md)

本稿共 13 页，含 12 幅图和 4 张表。命题 2 给出网格判活时漏检概率和虚警概率的上界，并分析用同一网格估计信道时的误差极限。GAGP-MP 在粗网格上计算活动与相位的联合似然，利用生成式先验对完整信道矩阵去噪。

## 第六章图表

| 位置 | 实验 |
|---|---|
| VI-B | [图 4](figures/grid_resolution_20261216/fig04_10_5.pdf) 和 [图 5](figures/grid_resolution_20261216/fig05_resolution.pdf) 分别考察单设备判活和信道估计对时延网格分辨率的敏感性。段末报告完整接收机在六档接收 SNR 下的网格对照，每档使用 500 个配对场景。 |
| VI-C | [图 6](figures/gagp_20261215/fig05_pilot.pdf) 比较不同导频帧数下的估计精度。[图 7](figures/grid_resolution_20261216/fig07_convergence.pdf) 和表 IV 比较特征融合与几何配对对收敛、精度和耗时的影响。 |
| VI-D | [图 8](figures/gagp_20261216/fig08_snr_nmse.pdf) 和 [图 9](figures/gagp_20261215/fig10_snr_aer.pdf) 改变接收 SNR，[图 10](figures/gagp_20261215/fig11_activity_nmse.pdf) 和 [图 11](figures/gagp_20261215/fig12_activity_aer.pdf) 改变设备活动概率。[图 12](figures/gagp_20261216/fig12_cross.pdf) 比较在 NTN-TDL-D 上训练的网络迁移到 A、B、C 后的估计精度。 |

## 编译与核对

在装有 IEEEtran 的 LaTeX 环境中进入 `paper/`，运行 `latexmk -pdf main.tex`。编译结果位于 `build/main.pdf`。各章节和图表排版见 [sections](sections)，正文插图见 [figures](figures)，文献库见 [references.bib](references.bib)。

本次更新仅涉及论文，分支中的代码和实验记录保留此前版本。随稿 [main.pdf](main.pdf) 的 SHA-256 为 `48a09eed54ef21680137bfed1a9ac1f6890f7d6fb825d02e143a6f0331ad08fc`。
