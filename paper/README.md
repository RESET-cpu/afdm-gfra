# 论文工作稿 · 2026-12-15

[完整论文](main.pdf) · [LaTeX 主文件](main.tex) · [中文摘要](sections/00_abstract_zh.md) · [写作规范](../reference/writing_profile/IEEE_WRITING_AND_REVIEW_RULES.md)

本稿共 13 页，含 11 幅图和 4 张表。命题 2 分析网格失配对活动检测和信道估计的不同影响。图 4 在相同的 NTN-TDL-D 信道和噪声样本下比较三组网格，并给出网格估计的理论误差下限。

图 5 和图 6 分别比较导频帧数与迭代收敛性能。图 7–10 比较不同接收信噪比和设备活动概率下的 NMSE 与 AER，图 8 和图 10 每个工作点采用 1,000 场实验。图 11 展示跨信道泛化结果。表 IV 比较估计精度与计算开销。

在装有 IEEEtran 的 LaTeX 环境中进入 `paper/`，运行 `latexmk -pdf main.tex`。编译结果在 `build/main.pdf`。导言和英文摘要位于 [main.tex](main.tex)，各章及图表排版位于 [sections](sections)，引用的 11 幅图位于 [figures](figures)，文献库为 [references.bib](references.bib)。

本次更新仅涉及论文，分支中的代码与实验记录保留此前的版本。
