# 论文工作稿 · 2026-12-14

[完整论文](main.pdf) · [LaTeX 主文件](main.tex) · [中文摘要](sections/00_abstract_zh.md) · [写作规范](../reference/writing_profile/IEEE_WRITING_AND_REVIEW_RULES.md)

本稿共 14 页，采用 GAGP-MP 的双网络接收机和联合活动与相位估计。正文图 4、5、6、7、9、11 分别展示单次信道去噪、导频帧数、收敛、接收 SNR、活动概率及跨信道泛化的 NMSE 结果。图 6 与表 III 按保留的设计命名两个对照，geometry only 保留几何配对，fusion only 保留空时特征融合。

**图 8 和图 10 为旧 GP-MP 的 AER 占位图。** 新的两项 GAGP-MP 实验按每个工作点 1,000 场启动。当前稿件的实验结论不使用这两张旧图。分支中的代码与原实验记录保留此前的版本。

在装有 IEEEtran 的 LaTeX 环境中进入 `paper/`，运行 `latexmk -pdf main.tex`。编译结果在 `build/main.pdf`。导言和英文摘要位于 [main.tex](main.tex)，各章及图表排版位于 [sections](sections)，引用的 11 幅图位于 [figures](figures)，文献库为 [references.bib](references.bib)。
