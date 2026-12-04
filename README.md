# AFDM-GFRA

Code and trained weights for **Generative-Model-Aided Grant-Free Random Access for GNSS-Independent AFDM Satellite IoT Systems**. [Read the paper](paper/main.pdf).

## Run the paper code

With Python and Git LFS installed, run these commands from the repository root.

```sh
git lfs pull
python -m pip install -r requirements.txt
python run_experiments.py assets
python run_experiments.py channel_denoising --scenes 1 --methods pretrained_white_first --device cpu --output results/denoising_smoke
python run_experiments.py plot --list
```

The `assets` command verifies the shipped weights. See `python run_experiments.py --help` for the experiment and training commands. The numbered scripts in [`src/experiment/`](src/experiment), [`src/plot/`](src/plot), and the saved summaries in [`results/`](results) follow the evaluation sections of the paper.

```sh
python run_experiments.py plot --figure snr_comparison --input results/04_jadce_performance/snr/summary.json --output results/snr_preview
```

The experimental plots use Times New Roman. The system and receiver artwork is bundled. The receiver diagram draws its channel panels from the saved example.

```sh
python run_experiments.py plot --figure learned_receiver --input results/01_channel_denoising_performance/scene000_example.npz --output results/receiver_preview
```

## Training

The pretrained weights suffice for the paper experiments. [`training-assets/`](training-assets) contains the STMP initializations, training records, bank moments, and scene identities. To rerun training, supply the matching `train_channel.npy` and `validation_channel.npy` in `training-assets/bank/`. Their hashes are recorded in [`models/prior.json`](models/prior.json).

The historical STMP first-stage resume also requires `last.pt` and `first_best.pt` in `training-assets/stmp/continuation/`. Those two snapshots remain unavailable. A fresh first-stage run can use a separate copy of [the STMP recipe](src/configs/training/STMP.json) with the `first.continuation` entry removed.

```sh
python run_experiments.py train stmp --inspect
python run_experiments.py train stmp --check-assets
```

The first command lists missing STMP inputs. Once the files are in place, the second verifies them without training. See [RIGHTS.md](RIGHTS.md) for copyright and third-party notices.
