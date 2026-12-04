"""Generate or reuse paired observations, with truth kept outside receivers."""

from pathlib import Path
import numpy as np

from workspace import ROOT
from scenario.catalog import condition_key
from scenario.profiles import generate_profile_case
from channel.observation import ReceiverInput
from channel.phase import phase_operator
from channel.unknown_phase import UnknownPhaseInput
from receiver.frontend import phase_estimation as phase
from experiment.observations import observation, estimated_phase
from experiment.storage import arrays, save_arrays
from fileio import read_json, write_json, sha256


def prepared_case(plan, scene, condition, *, method=None):
    seed = plan["base_seed"] + scene
    phase_mode, noise_mode = plan["phase_mode"], plan["noise_mode"]
    internal = method is not None and plan["algorithm_specs"][method].get("phase_input") == "raw"
    phase_input = "raw" if internal else "operator"
    mode_key = f'phase_{"internal" if internal else phase_mode}_noise_{noise_mode}'
    folder = Path(plan["cache"]) / "inputs" / f"{seed}" / condition_key(condition) / mode_key
    identity = dict(
        seed=seed,
        condition=condition,
        runtime=plan["input_identity"],
        phase_mode=phase_mode,
        noise_mode=noise_mode,
        phase_input=phase_input,
    )
    marker = folder / "READY.json"
    if marker.exists():
        receipt = read_json(marker)
        if receipt["identity"] != identity:
            raise ValueError("Shared input runtime or physical condition changed")
        for name, expected in receipt["files"].items():
            if sha256(folder / name) != expected:
                raise ValueError("Shared input bytes changed")
        public = arrays(folder / "public.npz")
        value = (
            UnknownPhaseInput(
                public["y"], public["a"], float(public["noise_variance"]), float(public["rho"])
            )
            if internal
            else ReceiverInput(
                public["y"], public["a"], float(public["noise_variance"]), float(public["rho"])
            )
        )
        return (value, arrays(folder / "truth.npz"), receipt, folder)
    scale = plan["model_binding"]["STMP"]["scale"]
    raw, truth, meta = observation(seed, condition, scale, generator=generate_profile_case)
    if internal:
        fitted = dict(phase_slopes=np.zeros(raw.pilot.shape[1]))
        phase_record = dict(
            phase_mode="estimated",
            source="receiver_internal",
            seconds=0.0,
            initialized=False,
            note="Zero placeholder is not an estimate; receiver starts from raw pilots",
        )
        save_arrays(folder / "phase.npz", fitted)
        write_json(folder / "PHASE.json", phase_record)
    elif phase_mode == "known":
        fitted = dict(phase_slopes=truth["phase_slopes"])
        phase_record = dict(
            phase_mode="known", source="simulator_truth", seconds=0.0, oracle_phase_supplied=True
        )
        save_arrays(folder / "phase.npz", fitted)
        write_json(folder / "PHASE.json", phase_record)
    else:
        controls = phase.Controls(
            **read_json(ROOT / plan["model_binding"]["phase_configuration"])["phase_estimation"]
        )
        fitted, phase_record = estimated_phase(raw, folder, controls)
    noise_variance = meta["generated_noise_variance"] if noise_mode == "known" else 1.0
    operator = raw.pilot if internal else phase_operator(raw.pilot, fitted["phase_slopes"])
    public = (
        UnknownPhaseInput(raw.observation, operator, noise_variance, raw.activity_prior)
        if internal
        else ReceiverInput(raw.observation, operator, noise_variance, raw.activity_prior)
    )
    save_arrays(
        folder / "public.npz",
        dict(
            y=public.observation,
            a=operator,
            rho=public.activity_prior,
            noise_variance=public.noise_variance,
        ),
    )
    save_arrays(
        folder / "raw.npz", dict(y=raw.observation, pilot=raw.pilot, rho=raw.activity_prior)
    )
    save_arrays(folder / "truth.npz", truth)
    receipt = dict(
        identity=identity,
        generation=dict(meta, noise_mode=noise_mode, phase_mode=phase_mode),
        phase_seconds=phase_record["seconds"],
        files={
            n: sha256(folder / n)
            for n in ["public.npz", "raw.npz", "truth.npz", "phase.npz", "PHASE.json"]
        },
    )
    write_json(marker, receipt)
    return public, truth, receipt, folder


def method_case(plan, scene, condition, method):
    """Select raw pilots or a shared phase operator from the algorithm catalog."""
    if plan["algorithm_specs"][method].get("phase_input") == "raw":
        return prepared_case(plan, scene, condition, method=method)
    return prepared_case(plan, scene, condition)
