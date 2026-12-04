"""Fig. 5: Q16 mean/variance/activity comparisons and the Q8 kappa comparison."""

import argparse
from copy import deepcopy
from dataclasses import replace
from pathlib import Path
import math
import numpy as np
from threadpoolctl import threadpool_limits
from workspace import CONFIGS, repository_path
from fileio import read_json, write_json
from receiver.gp_mp.configuration import verify
from receiver.gp_mp.moments import Moments
from receiver.gp_mp.iterations import run_spatial_score
from receiver.baseline.stmp.moments import FullChannelMoments
from receiver.common.activity import FrozenEvidence
from receiver.common.denoiser import Denoiser
from receiver.common.records import SpatialConfig
from receiver.frontend.noise_estimation import estimate_spatial_noise
from experiment import protocol
from experiment.protocol import score_arrays

ARMS = [
    (16, "GP_full"),
    (16, "GP_var_second"),
    (16, "GP_gaussian"),
    (8, "GP_full"),
    (8, "GP_no_kappa"),
]


class GaussianEvidence(Denoiser):
    @staticmethod
    def validate_evidence(moments, evidence):
        if evidence is not None:
            raise ValueError("Gaussian activity evidence uses no classifier")


class Receiver:
    def __init__(self, frames, method, *, device="cuda", iterations=150):
        self.method, self.device = method, device
        gp, st = protocol.configurations()
        settings = read_json(CONFIGS / "experiments/ablation.json")
        second = method == "GP_var_second"
        self.cfg = deepcopy(st if second else gp)
        key = "Q16_second" if second else ("Q16_GP" if frames == 16 else "Q8_GP")
        self.cfg["ep"] = dict(settings["controls"][key], iterations=iterations)
        c = self.cfg
        self.controls = SpatialConfig(**c["ep"])
        self.adapt = method not in ("GP_no_kappa", "GP_var_second")
        self.gaussian = method == "GP_gaussian"
        if second:
            self.model = FullChannelMoments(
                c["scale"],
                repository_path(c["first_checkpoint"]),
                repository_path(c["second_checkpoint"]),
                device=device,
                batch_size=c["batch_size"],
            )
        else:
            verify(c)
            self.model = Moments(
                repository_path(c["first_checkpoint"]),
                device=device,
                batch_size=c["batch_size"],
                **c["variance_estimator"],
            )
        self.evidence = (
            None
            if self.gaussian
            else FrozenEvidence(repository_path(c["evidence_checkpoint"]), device=device)
        )
        if self.evidence is not None and self.evidence.first_sha256 != c["first_checkpoint_sha256"]:
            raise ValueError("Classifier and mean network are not paired")
        self.last_trace = []

    def infer(self, inputs, *, observer=None):
        c = self.cfg
        noise, noise_record = estimate_spatial_noise(inputs.observation)
        if hasattr(self.model, "reset"):
            self.model.reset()
        self.last_trace = []
        factory = GaussianEvidence if self.gaussian else Denoiser
        denoiser = factory(
            self.model,
            self.evidence,
            activity_prior=inputs.activity_prior,
            conditional_variance_floor=c["conditional_variance_floor_checkpoint_normalized"]
            / self.model.scale_ratio**2,
            raw_site_residual_tolerance=self.controls.raw_site_residual_tolerance,
            activity_weight_residual_tolerance=self.controls.activity_weight_residual_tolerance,
            activity_stopping_reference=self.controls.activity_stopping_reference,
        )

        def observe(row, *state):
            self.last_trace.append(dict(row))
            if observer is not None:
                observer(row, *state)

        result = run_spatial_score(
            replace(inputs, noise_variance=noise),
            denoiser,
            scale=c["scale"],
            initial_variance=inputs.activity_prior
            * c["initialization"]["normalized_training_second_moment"],
            config=self.controls,
            observer=observe,
            decision_threshold=c["decision_threshold"],
            adapt=self.adapt,
        )
        return dict(
            estimate=result.estimate,
            activity_decision=result.probabilities >= c["decision_threshold"],
            probabilities=result.probabilities,
            noise_variance_estimate=np.asarray(noise),
        ), dict(
            iterations=len(result.trace),
            stopping_reason=result.stopping_reason,
            noise_estimation=noise_record,
        )


def collect(model, scene, frames):
    inputs, _, truth, hashes = protocol.case(scene, frames)
    active = np.asarray(truth["activity"], bool)
    errors, misses, false_alarms = [], [], []

    def observe(row, state, *unused):
        with np.errstate(over="raise", invalid="raise"):
            estimate = state.mean * model.cfg["scale"]
            error = float(np.sum(abs(estimate - truth["channel"]) ** 2))
            if not math.isfinite(error) or not np.isfinite(state.activity).all():
                raise FloatingPointError("Nonfinite iterate")
        decision = state.activity >= model.cfg["decision_threshold"]
        errors.append(error)
        misses.append(int(np.sum(active & ~decision)))
        false_alarms.append(int(np.sum(~active & decision)))

    row = dict(
        scene=scene,
        Q=frames,
        method=model.method,
        input_hashes=hashes,
        signal_energy=float(np.sum(abs(truth["channel"]) ** 2)),
    )
    try:
        arrays, record = model.infer(inputs, observer=observe)
        if len(errors) != model.controls.iterations:
            raise RuntimeError("Fixed-iteration run stopped early")
        row.update(
            status="COMPLETE",
            final_metrics=score_arrays(arrays, truth),
            failure_iteration=None,
            error=None,
        )
    except (FloatingPointError, np.linalg.LinAlgError, OverflowError) as exc:
        row.update(status="FAILED", failure_iteration=len(errors) + 1, error=repr(exc))
    count = model.controls.iterations
    row.update(
        completed_iterations=len(errors),
        full_error_by_iteration=errors + [None] * (count - len(errors)),
        misses_by_iteration=misses + [None] * (count - len(misses)),
        false_alarms_by_iteration=false_alarms + [None] * (count - len(false_alarms)),
    )
    return row


def summarize(records, iterations):
    nmse, available, conditional = [], [], []
    for i in range(iterations):
        good = [r for r in records if r["full_error_by_iteration"][i] is not None]
        available.append(len(good))
        value = (
            float(
                10
                * np.log10(
                    sum(r["full_error_by_iteration"][i] for r in good)
                    / sum(r["signal_energy"] for r in good)
                )
            )
            if good
            else None
        )
        conditional.append(value)
        nmse.append(value if len(good) == len(records) else None)
    success = [r for r in records if r["status"] == "COMPLETE"]
    failures = [
        dict(scene=r["scene"], iteration=r["failure_iteration"], error=r["error"])
        for r in records
        if r["status"] != "COMPLETE"
    ]
    aer = (
        100
        * sum(r["misses_by_iteration"][-1] + r["false_alarms_by_iteration"][-1] for r in success)
        / (40 * len(success))
        if success
        else None
    )
    return dict(
        nmse_db=nmse,
        nmse_db_successful_at_iteration=conditional,
        available_at_iteration=available,
        aer_150_pct=aer,
        successful=len(success),
        attempted=len(records),
        failed=len(failures),
        failures=failures,
        failure_pct=100 * len(failures) / len(records) if records else None,
    )


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--scenes", type=int, default=500)
    parser.add_argument("--device", choices=["cpu", "cuda"], default="cuda")
    args = parser.parse_args(argv)
    if not 1 <= args.scenes <= 2000:
        parser.error("Select 1..2000 paired scenes")
    settings = read_json(CONFIGS / "experiments/ablation.json")
    out = protocol.prepare(
        args.output,
        dict(settings, scenes=args.scenes, environment=protocol.backend(args.device)),
    )
    summary = dict(
        curves={},
        q8_kappa=dict(curves={}),
        scenes=args.scenes,
        iterations=150,
        failure_policy="Full-panel NMSE is null after any unavailable iterate; successful subsets and failure IDs are explicit",
    )
    with threadpool_limits(limits=2):
        for frames, method in ARMS:
            path = out / f"Q{frames}_{method}.jsonl"
            records = protocol.rows(path)
            done = {r["scene"] for r in records}
            if len(done) != len(records):
                raise ValueError("Duplicate scene records")
            model = Receiver(frames, method, device=args.device)
            for scene in range(args.scenes):
                if scene in done:
                    continue
                row = collect(model, scene, frames)
                protocol.append(path, row)
                records.append(row)
                print(
                    f'Q{frames} {method}: {scene+1}/{args.scenes} {row["status"]}',
                    flush=True,
                )
            target = summary["curves"] if frames == 16 else summary["q8_kappa"]["curves"]
            target[method] = summarize(records, 150)
            del model
    write_json(out / "SUMMARY.json", summary)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
