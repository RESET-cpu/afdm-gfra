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

The `assets` command verifies the shipped weights. See `python run_experiments.py --help` for the experiment and training commands. The numbered scripts in [`src/experiment/`](src/experiment) and [`src/plot/`](src/plot) follow the evaluation sections of the paper. The plot commands use saved experiment results.

## Training

The published experiments can run with the pretrained weights. The recipes in [`src/configs/training/`](src/configs/training) require separate training assets. Their `training-assets/` paths specify where to place the matching files. The shared bank contains the channel arrays, training moments and, for GP-MP, the scene identities. The original recipes also use the recorded initialization, continuation and training records identified by their hashes in the configs.

```sh
python run_experiments.py train stmp --inspect
python run_experiments.py train stmp --check-assets
```

The first command lists missing STMP inputs. Once the files are in place, the second verifies them without training. See [RIGHTS.md](RIGHTS.md) for copyright and third-party notices.
