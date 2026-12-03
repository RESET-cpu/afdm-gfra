# TWC prereview experiments, 2026-12-03

Completed experiment A (nine receivers), Q=16 A-E ablations, and L_z=1/2/4 sensitivity. Each setting uses paired scene IDs 0..99 at NTN-TDL-D, SNR=0 dB, K=40, p=0.1. There are 1400 unique method-scene rows; GP-MP and STMP results are reused between tables. Q=8 was cancelled by the author.

The author revised the stopping policy to remove the extra minimum-iteration floor and use the same 5e-4 public convergence tolerance for all GP-MP/STMP-based receivers. GP-MP damping remains 0.4; STMP damping remains 0.2. No training or frozen configuration/weight changes were made. See [REPORT.md](REPORT.md) for full tables and qualifications, and [SUMMARY.json](SUMMARY.json) for unrounded values.

`per_scene/*.csv` contains all measured timings, iteration counts, stopping reasons, error energies and activity counts needed to reproduce every reported aggregate. `PAIRED_INPUTS.json` contains shared per-scene input hashes; `SOURCE_LOGS.json` identifies the full local JSONL checkpoints by SHA-256. The original full JSONL, prediction arrays, diagnostic traces, historical superseded runs, and model weights remain in the local research archive. They are not duplicated in this compact publication package. References to those paths in REPORT.md and FINAL_VALIDATION.json describe the local archive, not additional uploaded files.

`FINAL_VALIDATION.json` records validation against all 1400 full local prediction/diagnostic files. `ASSETS_BEFORE.json` and `normal_stopping/ASSETS_AFTER.json` bind the unchanged source, configuration and checkpoint assets. The effective final protocol is `normal_stopping/PROTOCOL_COMMON_TOLERANCE.json`. `MANIFEST.json` binds every published file except itself.

Recompute all published aggregates without PyTorch or inference:

```powershell
python -B result/twc_prereview_20261203/verify_published.py
```

The original runner and its two stopping-policy wrappers are included unchanged. A new inference run requires the repository source, frozen checkpoints, prior/readout assets, historical main-SNR input manifests and a matching CUDA environment specified by the manifests. With those assets available, explicitly select a NEW output directory:

```powershell
.venv/Scripts/python.exe -B result/twc_prereview_20261203/reproduce_published.py --output result/twc_prereview_20261203_reproduction
```

This opt-in command runs all 14 Q16 settings and writes full raw artifacts under the new directory. It refuses an existing output directory. Do not run `run.py` directly: it retains the superseded original scope, including Q8. The historical summary/validation scripts describe the original two-root local layout (CPU rows at the experiment root, GPU rows under `normal_stopping/`); use `verify_published.py` for this compact release.

The D ablation returned finite outputs but reached 600 iterations in all 100 scenes, with poor NMSE. Its rows are retained in full. Zero numerical exceptions must not be interpreted as convergence. The timing audit retains all observations, including slow samples; measurements characterize the stated hardware and original eager implementation.
