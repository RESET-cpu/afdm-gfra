"""Measure receiver inference, score against paired truth, and save its result."""

from pathlib import Path
import numpy as np

from channel.unknown_phase import UnknownPhaseInput
from experiment import cases
from experiment.planning import SMOKE_SEED
from experiment.runtime import measure_inference, backend, parameter_count
from experiment.storage import arrays, save_arrays, checked_result
from experiment.metrics import score_arrays
from fileio import write_json, sha256, json_digest


def receiver_result(plan, model, method, scene, cond, public, truth, case, warmed):
    import torch

    identity = dict(
        runtime=plan["runtime_identity"],
        input=case["files"],
        method=method,
        algorithm=json_digest(plan["algorithm_specs"][method]),
        phase_mode=plan["phase_mode"],
        noise_mode=plan["noise_mode"],
        device=plan["device"],
        repeats=plan["timing_repeats"],
        seed=plan["base_seed"] + scene,
    )
    path = Path(plan["cache"]) / "predictions" / (json_digest(identity) + ".json")
    row = checked_result(path, identity)
    if row is not None:
        return row, path
    shape = public.pilot.shape if isinstance(public, UnknownPhaseInput) else public.operator.shape
    warm_key = (method, shape)
    if warm_key not in warmed:
        # The deterministic warmup is disjoint from the formal evaluation panel.
        # Its outputs never participate in any statistical summary.
        probe = dict(plan, base_seed=SMOKE_SEED + 80000)
        warm_public, _, _, _ = cases.method_case(probe, 0, cond, method)
        model.infer(warm_public)
        warmed.add(warm_key)
    output, record, timings = measure_inference(
        model, public, plan["device"], plan["timing_repeats"]
    )
    elapsed = float(np.median(timings))
    record = dict(
        record,
        phase_mode=plan["phase_mode"],
        noise_information=plan["noise_mode"],
        supplied_noise_variance_used=plan["noise_mode"] == "known",
        oracle_phase_supplied=plan["phase_mode"] == "known",
        oracle_noise_supplied=plan["noise_mode"] == "known",
        noise_truth_used=plan["noise_mode"] == "known",
        truth_used_in_inference="known" in (plan["phase_mode"], plan["noise_mode"]),
    )
    if not all(np.isfinite(v).all() for v in output.values()):
        raise FloatingPointError("Nonfinite output; scene retained as failure")
    metrics = score_arrays(output, truth)
    # Rescore from a serialized full prediction before retaining compact sufficient statistics.
    path.parent.mkdir(parents=True, exist_ok=True)
    full = path.with_suffix(".prediction.npz")
    save_arrays(
        full, dict(estimate=output["estimate"], activity_decision=output["activity_decision"])
    )
    rescored = score_arrays(arrays(full), truth)
    if metrics != rescored:
        raise ValueError("Prediction serialization/rescoring mismatch")
    prediction_hash = sha256(full)
    compact = {k: np.asarray(v) for k, v in output.items() if np.asarray(v).ndim <= 1}
    compact.update(
        per_user_error=np.asarray(metrics["per_user_error"]), truth_activity=truth["activity"]
    )
    save_arrays(path.with_suffix(".npz"), compact)
    row = dict(
        status="COMPLETE",
        identity=identity,
        metrics=metrics,
        phase_mode=plan["phase_mode"],
        noise_mode=plan["noise_mode"],
        receiver_seconds=elapsed,
        phase_seconds=case["phase_seconds"],
        end_to_end_seconds=elapsed + case["phase_seconds"],
        timing_repeats_seconds=timings,
        backend=backend(model, plan["device"]),
        parameter_count=parameter_count(model),
        iterations=record["iterations"],
        stopping_reason=record["stopping_reason"],
        peak_allocated_mib=(
            (
                torch.cuda.max_memory_allocated() / 2**20
                if backend(model, plan["device"]) == "cuda"
                else 0.0
            )
            if plan["device"] == "cuda"
            else None
        ),
        compact_sha256=sha256(path.with_suffix(".npz")),
        prediction_sha256=prediction_hash,
        full_prediction_retained=scene == 0,
        rescoring="PASSED",
        timing_scope=(
            "Synchronized receiver including internal phase initialization and nine updates"
            if plan["algorithm_specs"][method].get("phase_input") == "raw"
            else "Synchronized conditional receiver; cached shared phase listed separately"
        ),
        phase_method=record.get("phase_method", "supplied_operator"),
        diagnostics=record.get("diagnostics", []),
        selected_epoch=record.get("selected_epoch"),
    )
    write_json(path.with_suffix(".record.json"), record)
    write_json(path, row)
    if scene != 0:
        full.unlink()  # Only this newly written scratch full prediction; compact evidence is retained.
    return row, path
