# Approved ablation expanded to 100 paired scenarios

This independent directory extends the approved five configurations from scenario
IDs 0..29 to 0..99. It preserves the previous 30-scenario artifacts and the frozen
receiver implementations, checkpoints, configurations, and manuscript figures.
There is no training, timing benchmark, or parameter retuning.

| Q | Method ID | Damping | κ |
| ---: | --- | ---: | --- |
| 16 | GP_full | 0.4 | on |
| 16 | GP_var_second | 0.2 | off |
| 16 | GP_gaussian | 0.4 | on |
| 8 | GP_full | 0.3 | on |
| 8 | GP_no_kappa | 0.3 | off |

All configurations run 150 fixed iterations, with known phase and estimated
spatial noise. GP_var_second uses the existing first/second score networks and
matched classifier, as approved; its comparison includes the associated frozen
weights and stable receiver settings. See PROTOCOL.json for the exact bindings.

The 500 method/scenario combinations consist of 150 unchanged approved cases,
40 additional verified archived trajectory prefixes, and 310 new inference cases.
The archive originally ran 300 iterations; only its actually recorded first 150
iterations are used. REUSE_VALIDATION.json includes hash/configuration checks and
an additional full replay of scenario 30 for both archived receivers.

From the repository root, using the configured project Python environment:

```powershell
.venv/Scripts/python.exe -u result/twc_prereview_20261203/ablation_100/run_ablation.py
.venv/Scripts/python.exe -u result/twc_prereview_20261203/ablation_100/validate.py
.venv/Scripts/python.exe result/twc_prereview_20261203/ablation_100/plot_ablation.py
```

Inference and prediction validation require the original local experiment assets
and frozen checkpoints. The five JSONLs and the summary contain every scenario's
150 error/miss/false-alarm observations; `summarize.py` and `plot_ablation.py` rebuild
the aggregate results and figure from those published statistics without running
inference. Do not overwrite any completed case or loosen checks to make a resume
pass: investigate any input, protocol, or asset hash mismatch first.

Numerical exceptions retain the scenario ID, first failure iteration, and finite
prefix. Full-batch aggregate metrics become null wherever any scenario is missing.
The report also gives paired whole-scenario bootstrap intervals for final-step
differences; individual users within a scene are not treated as independent draws.

Published output is SUMMARY_ABLATION_100.json, REPORT_ABLATION_100.md, the five
per-scenario JSONLs, ablation_combined.pdf, and its 600 dpi preview, together with
protocol, code, and validation records. Per-iteration diagnostic records and final
prediction NPZs are retained locally and bound by SHA-256 in the JSONLs.
