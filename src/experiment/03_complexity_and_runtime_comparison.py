"""Table IV and probe-count sensitivity with the shared natural stopping rule."""

import argparse
from copy import deepcopy
from dataclasses import replace
from pathlib import Path
import time
import numpy as np
from threadpoolctl import threadpool_limits
from workspace import ROOT, CONFIGS
from fileio import read_json, write_json
from receiver.gp_mp.receiver import Receiver as GPReceiver
from receiver.gp_mp.phase_receiver import PhaseReceiver
from receiver.baseline import activity_readout
from receiver.baseline.stmp.noise import EstimatedNoiseSTMPReceiver
from receiver.baseline._base import EstimatedNoiseBaselineReceiver
from receiver.baseline.search_budget import Receiver as OffGridBudget
from experiment.protocol import score_arrays
from experiment.report import aggregate
from experiment import protocol

METHODS = [
    "GP_MP",
    "GP_MP_PE",
    "STMP",
    "gnn",
    "offgrid7",
    "offgrid13",
    "offgrid25",
    "gamp",
    "somp",
]
PROBES = ["GP_MP", "GP_L2", "GP_L4"]
BUDGET_CONFIG = {
    method: CONFIGS / f"offgrid{points}.json"
    for method, points in (("offgrid13", 13), ("offgrid25", 25))
}
READOUT_METHODS = ("offgrid7", "gnn", "gamp", "somp")


class TimedPhaseReceiver(PhaseReceiver):
    def _infer_conditioned(self, *args, **kwargs):
        protocol.sync(self.device)
        start = time.perf_counter()
        result = super()._infer_conditioned(*args, **kwargs)
        protocol.sync(self.device)
        self.mp_seconds = time.perf_counter() - start
        return result


def build(method, device="cuda"):
    gp, st = protocol.configurations()
    controls = read_json(CONFIGS / "experiments/timing.json")["controls"]
    if method == "GP_MP_PE":
        binding = read_json(ROOT / "FINAL.json")
        model = TimedPhaseReceiver(ROOT / binding["phase_config"], device=device)
        model.controls = replace(model.controls, **controls["GP"])
        model.configuration["ep"] = deepcopy(controls["GP"])
        return model
    if method.startswith("GP"):
        gp["ep"] = deepcopy(controls["GP"])
        gp["variance_estimator"]["probes"] = {"GP_L2": 2, "GP_L4": 4}.get(method, 1)
        return GPReceiver(gp, device=device)
    if method == "STMP":
        st["ep"] = deepcopy(controls["STMP"])
        return EstimatedNoiseSTMPReceiver(st, device=device)
    if method in BUDGET_CONFIG:
        return OffGridBudget(BUDGET_CONFIG[method])
    return EstimatedNoiseBaselineReceiver(
        "offgrid_sbl" if method == "offgrid7" else method, device="cpu"
    )


def execute(model, method, public, raw, device):
    protocol.sync(device)
    start = time.perf_counter()
    arrays, record = model.infer(raw if method == "GP_MP_PE" else public)
    if method in READOUT_METHODS:
        key = "offgrid_sbl" if method == "offgrid7" else method
        snr = activity_readout.estimated_snr(
            float(np.mean(abs(public.observation) ** 2)),
            float(arrays["noise_variance_estimate"]),
        )
        threshold, _ = activity_readout.threshold(key, snr)
        energy = arrays["channel_energy"] if method == "offgrid7" else arrays["coefficient_energy"]
        arrays["activity_decision"] = activity_readout.decide(
            arrays["activity_score"], energy, threshold
        )
    protocol.sync(device)
    seconds = time.perf_counter() - start
    if method == "GP_MP_PE":
        record["mp_seconds"] = model.mp_seconds
        record["phase_seconds"] = seconds - model.mp_seconds
    return arrays, record, seconds


def main(argv=None, *, probes=False):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--scenes", type=int, default=100)
    parser.add_argument("--device", choices=["cpu", "cuda"], default="cuda")
    parser.add_argument("--methods", nargs="+", choices=PROBES if probes else METHODS)
    args = parser.parse_args(argv)
    if not 1 <= args.scenes <= 2000:
        parser.error("Select 1..2000 paired scenes")
    methods = args.methods or (PROBES if probes else METHODS)
    settings = read_json(CONFIGS / "experiments/timing.json")
    out = protocol.prepare(
        args.output,
        dict(
            settings,
            methods=methods,
            scenes=args.scenes,
            experiment="probe_count" if probes else "runtime",
            environment=protocol.backend(args.device),
        ),
    )
    summaries = {}
    with threadpool_limits(limits=2):
        for method in methods:
            device = args.device if method.startswith("GP") or method == "STMP" else "cpu"
            path = out / (method + ".jsonl")
            records = protocol.rows(path)
            done = {r["scene"] for r in records}
            if len(done) != len(records):
                raise ValueError("Duplicate scene records")
            model = build(method, device)
            if device == "cuda" and len(done) < args.scenes:
                public, raw, _, _ = protocol.case(80000)
                for warmup in range(5):
                    error = None
                    try:
                        execute(model, method, public, raw, device)
                    except (FloatingPointError, np.linalg.LinAlgError) as exc:
                        error = repr(exc)
                    protocol.append(
                        out / "warmup.jsonl",
                        dict(method=method, warmup=warmup, error=error),
                    )
            for scene in range(args.scenes):
                if scene in done:
                    continue
                public, raw, truth, hashes = protocol.case(scene)
                row = dict(scene=scene, method=method, device=device, input_hashes=hashes)
                try:
                    arrays, record, seconds = execute(model, method, public, raw, device)
                    if not all(np.isfinite(v).all() for v in arrays.values()):
                        raise FloatingPointError("Nonfinite output")
                    metrics = score_arrays(arrays, truth)
                    if not all(np.isfinite(metrics[k]) for k in ("full_error", "signal_energy")):
                        raise FloatingPointError("Nonfinite error or signal energy")
                    row.update(
                        status="COMPLETE",
                        seconds=seconds,
                        iterations=record["iterations"],
                        stopping_reason=record["stopping_reason"],
                        metrics=metrics,
                    )
                    if method == "GP_MP_PE":
                        row.update(
                            phase_seconds=record["phase_seconds"],
                            mp_seconds=record["mp_seconds"],
                        )
                except (
                    FloatingPointError,
                    np.linalg.LinAlgError,
                    OverflowError,
                ) as exc:
                    row.update(status="FAILED", error=repr(exc))
                protocol.append(path, row)
                records.append(row)
                print(f'{method}: {scene+1}/{args.scenes} {row["status"]}', flush=True)
            summary = aggregate(records)
            successful = [r for r in records if r["status"] == "COMPLETE"]
            limit = (
                None
                if method == "gnn"
                else (
                    600
                    if method.startswith("GP") or method == "STMP"
                    else (120 if method.startswith("offgrid") else 1000 if method == "gamp" else 64)
                )
            )
            summary["I_max"] = limit
            summary["at_limit_pct"] = (
                100 * sum(r["iterations"] >= limit for r in successful) / len(successful)
                if limit and successful
                else None
            )
            summary["iteration_kind"] = (
                "fixed unfolding depth" if method == "gnn" else "actual receiver iterations"
            )
            if method == "GP_MP_PE" and successful:
                for key in ("phase_seconds", "mp_seconds"):
                    values = np.array([r[key] * 1000 for r in successful])
                    summary[key.replace("_seconds", "_ms")] = dict(
                        mean=float(values.mean()),
                        std=float(values.std(ddof=1)) if len(values) > 1 else 0.0,
                        median=float(np.median(values)),
                    )
            summaries[method] = summary
            del model
    write_json(
        out / "SUMMARY.json",
        dict(experiment="probe_count" if probes else "runtime", methods=summaries),
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
