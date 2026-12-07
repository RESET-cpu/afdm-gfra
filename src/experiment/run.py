"""Execute the requested panel and resume only records with matching inputs."""

import numpy as np
from threadpoolctl import threadpool_limits

from channel.observation import array_sha256
from experiment import channel_denoising, config, protocol, receivers
from experiment.ablation import Ablation
from experiment.config import record_path
from experiment.models import stmp_config
from experiment.records import Results, write_record
from fileio import read_json
from scenario.generate import standardized_noise


def paired_case(scene, parameters):
    case = protocol.profile_case(scene, parameters)
    _, raw, _, hashes = case
    frames = parameters["frames"]
    assert raw.observation.shape[0] == len(raw.pilot) == frames
    noise = standardized_noise(protocol.BASE_SEED + scene, frames, 16)
    clean = raw.observation - np.sqrt(raw.noise_variance) * noise
    power = float(np.mean(abs(clean) ** 2))
    np.testing.assert_allclose(
        raw.noise_variance, power * 10 ** (-parameters["snr_db"] / 10), rtol=1e-12, atol=0
    )
    hashes["standard_noise"] = array_sha256(noise)
    return case, power


def denoising(methods, device, results):
    gp, _ = protocol.configurations()
    models = {method: channel_denoising.build(method, device) for method in methods}
    for scene in config.DENOISING_SCENES:
        seed = config.DENOISING["base_seed"] + scene
        for index, variance in enumerate(config.DENOISING["variances"]):
            pending = {m: record_path("denoise", m, index, scene) for m in methods}
            pending = {m: p for m, p in pending.items() if results.pending(p)}
            if not pending:
                continue
            query, truth, priors, identity = channel_denoising.case(seed, variance, gp["scale"])
            for method, path in pending.items():
                mean, extra = channel_denoising.infer(
                    models[method], method, query, variance, priors
                )
                genie = method == "genie_bound"
                assert np.isfinite(mean).all() and genie == ("analytic_error" in extra)
                metrics = protocol.denoising_metrics(mean, truth)
                results.save(
                    path,
                    dict(
                        method=method,
                        scene=scene,
                        input=identity,
                        truth_used=genie,
                        error_kind=(
                            "analytic_conditional_mmse" if genie else "realized_squared_error"
                        ),
                        energy=float(np.sum(metrics["energy"])),
                        error=float(np.sum(extra.get("analytic_error", metrics["error"]))),
                    ),
                )


def pilot_frames(methods, device, results):
    if "STMP" in methods:
        from receiver.baseline.stmp.configuration import verify

        model_config = stmp_config(True)
        assert verify(model_config)["status"] == "PASS"
        path = config.OUTPUT / "STMP.json"
        if path.exists():
            assert read_json(path) == model_config
        else:
            write_record(path, model_config)
    for frames in config.FRAMES:
        parameters = config.parameters(frames)
        for method in methods:
            model = receivers.build(method, device)
            for scene in config.NMSE_SCENES:
                path = record_path("pilot", method, frames, scene)
                if not results.pending(path):
                    continue
                (public, raw, truth, hashes), power = paired_case(scene, parameters)
                arrays, record, seconds = receivers.execute(model, method, public, raw, device)
                assert all(np.isfinite(v).all() for v in arrays.values())
                results.save(
                    path,
                    dict(
                        scene=scene,
                        method=method,
                        parameters=parameters,
                        input_hashes=hashes,
                        clean_power=power,
                        supplied_noise_variance=raw.noise_variance,
                        metrics=protocol.score_arrays(arrays, truth),
                        iterations=record["iterations"],
                        stopping_reason=record["stopping_reason"],
                        seconds=seconds,
                        true_path_phase_supplied=record.get("true_path_phase_supplied", False),
                    ),
                )
            del model


def check_convergence(row, trace):
    previous = read_json(record_path("conv", row["arm"], config.REFERENCE_SNR, row["scene"]))
    assert previous["input_hashes"] == row["input_hashes"]
    for current, short in zip(
        trace[: config.CONVERGENCE_ITERATIONS], previous["trace"], strict=True
    ):
        for key in ("iteration", "misses", "false_alarms"):
            assert current[key] == short[key]
        np.testing.assert_allclose(current["full_error"], short["full_error"], rtol=1e-7, atol=1e-9)
    row["short_checked"] = True


def ablation(panel, variants, device, results):
    convergence = panel == "conv"
    experiment = Ablation(
        device, config.CONVERGENCE_ITERATIONS if convergence else config.SCAN_ITERATIONS
    )
    groups = [config.NMSE_SCENES]
    if not convergence:
        groups.append(config.AER_SCENES[len(config.NMSE_SCENES) :])
    for scenes in groups:
        for snr in [config.REFERENCE_SNR] if convergence else config.SNR_DB:
            parameters = config.parameters(snr_db=snr)
            for scene in scenes:
                pending = [
                    a for a in variants if results.pending(record_path(panel, a, snr, scene))
                ]
                if not pending:
                    continue
                case, power = paired_case(scene, parameters)
                for variant in pending:
                    row = experiment.run(variant, scene, case, parameters)
                    row["clean_power"] = power
                    if not convergence:
                        trace = row.pop("trace")
                        row["diagnostics"] = {
                            key: sum(t[key] for t in trace)
                            for key in ("unsupported", "floored", "reused", "classifier")
                        }
                        if snr == config.REFERENCE_SNR and scene in config.NMSE_SCENES:
                            check_convergence(row, trace)
                    results.save(record_path(panel, variant, snr, scene), row)


def run(panel, device, methods):
    results = Results()
    with threadpool_limits(limits=2):
        label = "_".join([panel, device, *methods])
        write_record(config.OUTPUT / "environment" / (label + ".json"), protocol.backend(device))
        if panel == "denoise":
            denoising(methods, device, results)
        elif panel == "pilot":
            pilot_frames(methods, device, results)
        else:
            ablation(panel, methods, device, results)
