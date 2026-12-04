"""Paired inputs, receiver scoring and checkpoints for the paper experiments."""

import json
import platform
import subprocess
from pathlib import Path

import numpy as np
import torch

from channel.observation import ReceiverInput, array_sha256
from channel.phase import phase_operator
from channel.unknown_phase import UnknownPhaseInput
from fileio import read_json, sha256, write_json
from scenario.catalog import BASE_SEED
from scenario.generate import generate_case as generate_known
from scenario.profiles import generate_profile_case
from scenario.unknown_phase import generate_case as generate_unknown
from waveform.pilot import PartialDFTPilot
from workspace import CONFIGS, ROOT


def configurations():
    return read_json(CONFIGS / 'gp_mp.json'), read_json(CONFIGS / 'stmp.json')


def case(scene, frames=16):
    gp, _ = configurations()
    kwargs = dict(frames=frames, users=40, activity_probability=0.1)
    known, truth, _ = generate_known(BASE_SEED + scene, 0.0, gp["scale"], **kwargs)
    unknown, _, _ = generate_unknown(BASE_SEED + scene, 0.0, gp["scale"], **kwargs)
    public = ReceiverInput(known["observation"], known["operator"], 1.0, known["activity_prior"])
    raw = UnknownPhaseInput(
        unknown["observation"], unknown["pilot"], 1.0, unknown["activity_prior"]
    )
    hashes = {
        k: array_sha256(v)
        for k, v in dict(
            observation=public.observation,
            operator=public.operator,
            pilot=raw.pilot,
            channel=truth["channel"],
            activity=truth["activity"],
        ).items()
    }
    return public, raw, truth, hashes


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


def observation(seed, parameters, scale, *, generator=generate_unknown):
    """Use the completed 500-scene protocol's zero-dB draw and paired noise."""
    kwargs = {k: parameters[k] for k in ('frames', 'users', 'activity_probability')}
    frames = int(kwargs['frames'])
    if not 1 <= frames <= min(48, int(kwargs['users']) * 16):
        raise ValueError('Pilot frames must be in [1, min(48, users*16)]')
    kwargs['frames'] = min(frames, 32)
    if 'channel_model' in parameters:
        public, truth, metadata = generator(
            seed, 0.0, scale, profile=parameters['channel_model'], **kwargs
        )
    else:
        public, truth, metadata = generator(seed, 0.0, scale, **kwargs)
    clean = np.einsum(
        'qkn,kmrn->qmr',
        phase_operator(public['pilot'], truth['phase_slopes']),
        truth['channel'],
        optimize=False,
    )
    power = float(np.mean(abs(clean) ** 2))
    epsilon = (public['observation'] - clean) / np.sqrt(public['noise_variance'])
    pilot = public['pilot']
    if frames > 32:
        # Preserve the frozen generator and all <=32-frame numerical results.
        pilot = (
            PartialDFTPilot(parameters['users'], frames, seed + 10**12)
            .dense()
            .reshape(frames, parameters['users'], 16)
        )
        np.testing.assert_array_equal(pilot[:32], public['pilot'])
        rng = np.random.default_rng(np.random.SeedSequence([seed, 2097]))
        shape = (16, *epsilon.shape[1:])
        extra = (rng.normal(size=shape) + 1j * rng.normal(size=shape)) / np.sqrt(2)
        epsilon = np.concatenate([epsilon, extra[: frames - 32]])
        clean = np.einsum(
            'qkn,kmrn->qmr',
            phase_operator(pilot, truth['phase_slopes']),
            truth['channel'],
            optimize=False,
        )
        power = float(np.mean(abs(clean) ** 2))
        metadata = dict(
            metadata,
            frames=frames,
            parent_generator_version=metadata['generator_version'],
            generator_version='unknown_phase_extended_frames_v1',
            frame_extension='paired_33_to_48_v1',
            extension_noise_seed=[seed, 2097],
            pilot_sha256=array_sha256(pilot),
            standardized_noise_sha256=array_sha256(epsilon),
            physical_clean_power=power,
        )
    variance = power * 10 ** (-parameters['snr_db'] / 10)
    # Only observation, pilot and prior go to the estimated-noise receiver.
    inputs = UnknownPhaseInput(
        clean + np.sqrt(variance) * epsilon, pilot, 1.0, public['activity_prior']
    )
    metadata = dict(
        metadata,
        snr_db=parameters['snr_db'],
        noise_mode='estimated',
        generated_noise_variance=variance,
    )
    if frames > 32:
        metadata['noise_variance'] = variance
    return inputs, truth, metadata


def profile_case(scene, parameters):
    gp, _ = configurations()
    raw, truth, _ = observation(
        BASE_SEED + scene, parameters, gp['scale'], generator=generate_profile_case
    )
    public = ReceiverInput(
        raw.observation, phase_operator(raw.pilot, truth['phase_slopes']), 1.0, raw.activity_prior
    )
    hashes = {
        k: array_sha256(v)
        for k, v in dict(
            observation=raw.observation,
            operator=public.operator,
            pilot=raw.pilot,
            channel=truth['channel'],
            activity=truth['activity'],
        ).items()
    }
    return public, raw, truth, hashes


def score_arrays(arrays, truth):
    active = np.asarray(truth['activity'], bool)
    h = truth['channel']
    estimate = arrays['estimate']
    decision = np.asarray(arrays['activity_decision'], bool)
    if estimate.shape != h.shape or decision.shape != active.shape:
        raise ValueError('estimate/truth dimensions differ')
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
        arrays['predicted_error'] = np.asarray(predicted_variance) * int(np.prod(truth.shape[1:]))
    if not all(np.isfinite(a).all() for a in arrays.values()):
        raise FloatingPointError('Nonfinite denoising output or error prediction')
    return arrays


def rows(path):
    return (
        [json.loads(s) for s in path.read_text(encoding='utf-8').splitlines()]
        if path.exists()
        else []
    )


def append(path, row):
    with path.open('a', encoding='utf-8') as stream:
        stream.write(json.dumps(row, ensure_ascii=False, allow_nan=False) + '\n')
        stream.flush()


def prepare(output, settings):
    output = Path(output).resolve()
    output.mkdir(parents=True, exist_ok=True)
    sources = [
        p
        for name in ('receiver', 'networks', 'scenario', 'waveform', 'channel', 'experiment')
        for p in (ROOT / 'src' / name).rglob('*.py')
    ]
    sources += [ROOT / 'src/fileio.py', ROOT / 'src/workspace.py']
    settings = dict(
        settings,
        models=read_json(ROOT / 'models/MANIFEST.json'),
        sources={p.relative_to(ROOT).as_posix(): sha256(p) for p in sorted(sources)},
        configurations={
            p.relative_to(ROOT).as_posix(): sha256(p) for p in sorted(CONFIGS.rglob('*.json'))
        },
    )
    settings.setdefault('base_seed', BASE_SEED)
    path = output / 'PROTOCOL.json'
    if path.exists():
        if read_json(path) != settings:
            raise ValueError('Use a new output directory for changed settings or code')
    elif any(output.iterdir()):
        raise FileExistsError('Output directory contains unrelated files')
    else:
        write_json(path, settings)
    return output
