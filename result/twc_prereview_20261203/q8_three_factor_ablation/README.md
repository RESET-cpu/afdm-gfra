# Q8 three-factor ablation

Three comparisons use four receiver configurations: full GP-MP, kappa off,
Gaussian-site activity evidence, and the existing first/second-score variance
implementation. The full GP-MP result is the common reference: 4 x 30 = 120 cases.
All use Q=8, damping=0.3, scene IDs 0..29, and exactly 150 iterations.
No training or runtime benchmarking is performed.

The variance variant uses the existing first- and second-order score checkpoints
and their matched classifier from STMP.json; full GP-MP uses FINAL.json's mean
checkpoint and classifier. This compares two variance-estimation implementation
schemes, including their different learned mean/classifier weights. It does not
isolate the variance formula while keeping all learned weights identical.
Kappa remains on in this variant. Only the explicit kappa-off variant disables it.
All checkpoint provenance is recorded in the protocol and per-scene records.

Run from the repository root with the frozen assets available:

```text
.venv/Scripts/python.exe -B result/twc_prereview_20261203/q8_three_factor_ablation/run_ablation.py
.venv/Scripts/python.exe -B result/twc_prereview_20261203/q8_three_factor_ablation/summarize.py
.venv/Scripts/python.exe -B result/twc_prereview_20261203/q8_three_factor_ablation/validate.py
.venv/Scripts/python.exe -B result/twc_prereview_20261203/q8_three_factor_ablation/summarize.py
.venv/Scripts/python.exe -B result/twc_prereview_20261203/q8_three_factor_ablation/plot_convergence_q8.py
```

The runner resumes completed JSONL cases and never reads the superseded Q8
ablation directories. Completed validation receipts are write-once.
The published summary contains full per-scene scalar trajectories, allowing
aggregate NMSE and AER curves to be recomputed without inference. Prediction
arrays and detailed iteration diagnostics remain local.
Protected-asset hashes are saved before and after collection.

The author revised the initial five-configuration plan to four configurations.
The 51 completed full/kappa-off cases had identical controls and were retained.
The superseded protocol/scripts are in `protocol_history_150`; no variance-arm
cases had been collected under that plan. `PROTOCOL_120.json` is authoritative.

The author's request to delete the two superseded Q8 directories was blocked by
automatic tool approval. They remain outside this run; see the local
`OLD_Q8_DELETION_STATUS.json`. Original Q16 results and manuscript figures are
protected independently of that cleanup request.
