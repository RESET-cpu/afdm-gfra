# Q16 main ablation and separate Q8 kappa check

Author-approved protocol: Q16 GP-MP and Gaussian activity evidence use damping 0.4 with kappa on; the existing first/second-score network implementation uses damping 0.2 with kappa off. Use 30 paired scenes (0–29), fixed 150 iterations, no early stopping. The Q8 kappa comparison reuses GP_full/GP_no_kappa from the completed `../q8_three_factor_ablation` batch, both damping 0.3.

`REPORT_Q16_MAIN.md` and `SUMMARY_Q16_MAIN.json` contain the results, full trajectories and per-scene error/miss/false-alarm arrays. As subsequently requested by the author, `ablation_combined.pdf` combines all five configurations into two panels: NMSE trajectories on the left and final AER bars on the right. Its 3.50 x 2.42 inch size and both axis frames match Fig.6 exactly. Q16/Q8 are explicitly labelled in the legend and grouped in the bars; comparisons remain within each Q. A high-resolution preview is included. No manuscript figure is overwritten. The previous two wide figures remain only as local layout drafts and are excluded from this upload.

The revised palette uses red for Q16 and orange-yellow for Q8, with line styles and hatches separating the methods. The legend is arranged in two aligned rows: Q16 (GP-MP, 2nd-order, Gaussian), then Q8 (GP-MP, kappa off). `2nd-order` denotes the existing first/second-score variance implementation, `Gaussian` denotes Gaussian activity evidence, and `kappa off` disables variance calibration. Short horizontal labels sit above each AER bar; an inset magnifies the first two Q16 bars using an explicitly different AER scale, 0–0.12 percent. A dashed box identifies the first two bars and two connector lines link them to the inset. Categorical x-axis tick marks are hidden while the Q-group labels remain; the inset omits x ticks and indices. Only display labels are rounded; saved data are unchanged.

The Q16 full GP-MP and first/second-score trajectories are exact first-150-step prefixes of the original Fig.5 saved 300-step traces. `REUSE_VALIDATION.json` records input/configuration/checkpoint checks for all 60 reused cases and numerical replay checks. Only the 30 Gaussian activity-evidence cases are new. Historical CPU/BLAS thread count is disclosed; no timing comparison is made.

The variance comparison uses each implementation's stable settings and matched frozen networks; mean/classifier weights, damping and kappa also differ. It does not isolate the variance formula alone. The classifier and Q8 kappa pairs preserve the other settings within each pair.

From the repository root, using the existing environment and local raw assets:

```powershell
.venv/Scripts/python.exe -X utf8 -B result/twc_prereview_20261203/q16_main_ablation/run_ablation.py
.venv/Scripts/python.exe -X utf8 -B result/twc_prereview_20261203/q16_main_ablation/validate.py
.venv/Scripts/python.exe -X utf8 -B result/twc_prereview_20261203/q16_main_ablation/plot_ablation.py
```

The collector reuses `../q8_three_factor_ablation/run_ablation.py` and `../run.py` as frozen experiment helpers, and imports the unchanged receiver kernels. Per-case JSONL checkpoints, full diagnostic records, final predictions and replay records remain local; the published summary includes all metric arrays and provenance hashes. Do not run collection over an already completed directory: completed output files deliberately use exclusive creation. No training, FLOP counting, runtime benchmarking or frozen-asset changes.
