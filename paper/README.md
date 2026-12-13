# 论文工作稿 · 2026-12-13

[完整论文](main.pdf) · [LaTeX 主文件](main.tex) · [中文摘要](sections/00_abstract_zh.md) · [写作规范](../reference/writing_profile/IEEE_WRITING_AND_REVIEW_RULES.md)

摘要与第 II–V 章已采用 GAGP-MP。第 I 章引言、第 VI 章实验与第 VII 章结论仍为 GP-MP 工作稿。文中已有的实验数字和图表对应 GP-MP，GAGP-MP 的正式对比尚未完成。分支中的代码和实验记录保留各自的版本。

在装有 IEEEtran 的 LaTeX 环境中进入 `paper/`，运行 `latexmk -pdf main.tex`。编译结果在 `build/main.pdf`。导言和英文摘要位于 [main.tex](main.tex)，各章及图表排版位于 [sections](sections)，引用的 11 幅图位于 [figures](figures)，文献库为 [references.bib](references.bib)。
