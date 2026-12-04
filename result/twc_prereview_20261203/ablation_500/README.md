# Approved ablation expanded to 500 paired scenarios

This phase starts after completing and preserving `../ablation_100`. It increases
the scenario range to 0..499 and changes no inference setting. The existing 500
method/scenario combinations are retained exactly; only the 2000 combinations for
scenario IDs 100..499 are newly evaluated. Earlier 30- and 100-scenario artifacts
and all frozen research assets remain read-only.

| Q | Method ID | Damping | κ |
| ---: | --- | ---: | --- |
| 16 | GP_full | 0.4 | on |
| 16 | GP_var_second | 0.2 | off |
| 16 | GP_gaussian | 0.4 | on |
| 8 | GP_full | 0.3 | on |
| 8 | GP_no_kappa | 0.3 | off |

Each scenario runs exactly 150 iterations with known phase and estimated spatial
noise. The receiver wrapper and per-step observer are imported unchanged from the
100-scenario runner, which in turn reuses the frozen numerical kernels and weights.
GP_var_second uses the approved existing first/second score networks and matched
classifier. Its comparison includes the associated weights and stable controls;
the observed difference is not attributed solely to the variance formula.

Run from the repository root in the existing project environment:

```powershell
.venv/Scripts/python.exe -u result/twc_prereview_20261203/ablation_500/run_ablation.py
.venv/Scripts/python.exe -u result/twc_prereview_20261203/ablation_500/validate.py
.venv/Scripts/python.exe result/twc_prereview_20261203/ablation_500/plot_ablation.py
```

Inference and prediction validation require the original local assets and frozen
checkpoints. The published JSONLs provide all 150 per-step error energies, misses,
false alarms, input hashes, and failure records for each scenario. The summary
contains the complete pooled curves, final-step metrics, paired whole-scenario
bootstrap intervals, and JSONL hashes; it references rather than duplicates the
per-scenario arrays. Rebuild aggregate tables with `summarize.py` without inference.

Finite prefixes and first failure iterations are retained. A full 500-scenario
metric becomes null if any required observation is absent. No failed sample is
silently dropped or replaced. Existing cases are never rerun to improve results.

`ablation_combined.pdf` and the 600 dpi preview retain the author-approved two-panel
layout and colors. The five JSONLs, summary, report, protocol, code, and validation
records are published; diagnostic records and final prediction NPZs remain local
and are bound by SHA-256 in the JSONLs. There is no training or runtime benchmark.
