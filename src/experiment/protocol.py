"""Paired inputs, receiver scoring and checkpoints for the paper experiments."""

import platform
import subprocess

import numpy as np
import torch

from channel.config import FRAME_DURATION_S
from channel.observation import array_sha256
from channel.path_doppler import offsets as scenario_offsets
from channel.path_observation import PathPhaseInput
from channel.unknown_phase import UnknownPhaseInput
from fileio import read_json
from scenario.catalog import BASE_SEED
from scenario.profiles import PROFILES, generate_profile_case
from workspace import CONFIGS


def configurations():
    return read_json(CONFIGS / "gp_mp.json"), read_json(CONFIGS / "stmp.json")


def backend(device):
    torch.set_num_threads(2)
    if torch.get_num_interop_threads() != 1:
        torch.set_num_interop_threads(1)
    torch.backends.cuda.matmul.allow_tf32 = False
    torch.backends.cudnn.allow_tf32 = False
    torch.backends.cudnn.benchmark = False
    cpu = platform.processor()
    if platform.system() == "Windows":
        cpu = subprocess.check_output(
            [
                "powershell",
                "-NoProfile",
                "-Command",
                "(Get-CimInstance Win32_Processor).Name",
            ],
            text=True,
        ).strip()
    return dict(
        torch=torch.__version__,
        python=platform.python_version(),
        cpu=cpu,
        gpu=torch.cuda.get_device_name(0) if device == "cuda" else None,
        device=device,
        threads=2,
        amp=False,
        tf32=False,
        precision="float32 networks; complex128/float64 NumPy linear algebra",
        inference="eager",
    )


def sync(device):
    if device == "cuda":
        torch.cuda.synchronize()


def profile_case(scene, parameters):
    """Generate one physical observation, paired across receivers at a fixed SNR."""
    gp, _ = configurations()
    if parameters["pilot"] != "dft" or parameters["noise_mode"] != "known":
        raise ValueError("This experiment requires DFT pilots and known noise variance")
    frames = parameters["frames"]
    if not 1 <= frames <= min(48, parameters["users"] * 16):
        raise ValueError("Invalid pilot length")
    data, truth, _ = generate_profile_case(
        BASE_SEED + scene,
        parameters["snr_db"],
        gp["scale"],
        frames=frames,
        users=parameters["users"],
        activity_probability=parameters["activity_probability"],
        profile=parameters["channel_model"],
    )
    raw = UnknownPhaseInput(
        data["observation"][:frames],
        data["pilot"][:frames],
        data["noise_variance"],
        data["activity_prior"],
    )
    taps = PROFILES[parameters["channel_model"]]
    weights = 10 ** (np.array([power for _, power, _ in taps]) / 10)
    weights /= weights.sum()
    phases = truth.get("path_phase")
    if phases is None:
        time = np.arange(len(raw.pilot)) * FRAME_DURATION_S
        path_doppler = truth["doppler_hz"][:, None] + scenario_offsets()[: len(taps)]
        phases = np.exp(2j * np.pi * time[:, None, None] * path_doppler[None])
    prior = (
        raw.activity_prior
        * gp["scale"] ** 2
        * gp["initialization"]["normalized_training_second_moment"]
    )
    public = PathPhaseInput(raw, phases, weights, prior)
    hashes = {
        k: array_sha256(v)
        for k, v in dict(
            observation=raw.observation,
            path_phase=phases,
            pilot=raw.pilot,
            channel=truth["channel"],
            activity=truth["activity"],
        ).items()
    }
    return public, raw, truth, hashes


def score_arrays(arrays, truth):
    active = np.asarray(truth["activity"], bool)
    h = truth["channel"]
    estimate = arrays["estimate"]
    decision = np.asarray(arrays["activity_decision"], bool)
    if estimate.shape != h.shape or decision.shape != active.shape:
        raise ValueError("estimate/truth dimensions differ")
    error = np.sum(abs(estimate - h) ** 2, axis=(1, 2, 3))
    energy = np.sum(abs(h) ** 2, axis=(1, 2, 3))
    signal_energy = float(energy[active].sum())
    full_error, active_error = float(error.sum()), float(error[active].sum())
    return dict(
        active=int(active.sum()),
        inactive=int((~active).sum()),
        misses=int(np.sum(active & ~decision)),
        false_alarms=int(np.sum(~active & decision)),
        active_error=active_error,
        signal_energy=signal_energy,
        full_error=full_error,
        inactive_error=float(error[~active].sum()),
        nmse_db=(
            float(10 * np.log10(max(full_error / signal_energy, np.finfo(float).tiny)))
            if signal_energy > 0
            else None
        ),
        active_nmse_db=(
            float(10 * np.log10(max(active_error / signal_energy, np.finfo(float).tiny)))
            if signal_energy > 0
            else None
        ),
        per_user_error=error.tolist(),
        decisions=decision.tolist(),
    )


def denoising_metrics(mean, truth, predicted_variance=None):
    axes = tuple(range(1, truth.ndim))
    error = np.sum(abs(mean - truth) ** 2, axis=axes)
    energy = np.sum(abs(truth) ** 2, axis=axes)
    arrays = dict(error=error, energy=energy)
    if predicted_variance is not None:
        arrays["predicted_error"] = np.asarray(predicted_variance) * int(np.prod(truth.shape[1:]))
    if not all(np.isfinite(a).all() for a in arrays.values()):
        raise FloatingPointError("Nonfinite denoising output or error prediction")
    return arrays
