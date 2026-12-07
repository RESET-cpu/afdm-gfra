"""Receiver construction and timing for the Q=12 study."""

import time
from dataclasses import replace

import numpy as np

from experiment import config, protocol
from experiment.models import stmp_config
from fileio import json_digest, read_json
from receiver.baseline import activity_readout
from receiver.baseline._base import EstimatedNoiseBaselineReceiver
from receiver.baseline.search_budget import Receiver as OffGridBudget
from receiver.baseline.stmp.noise import EstimatedNoiseSTMPReceiver
from receiver.gp_mp.phase_receiver import PhaseReceiver
from receiver.gp_mp.receiver import Receiver as GPReceiver
from workspace import CONFIGS, ROOT

BUDGET_CONFIG = {
    method: CONFIGS / f"offgrid{points}.json"
    for method, points in (("offgrid13", 13), ("offgrid25", 25))
}
OFFGRID_READOUT_METHODS = ("offgrid_sbl", "offgrid_fixed")
READOUT_METHODS = (*OFFGRID_READOUT_METHODS, "gnn")


class TimedPhaseReceiver(PhaseReceiver):
    def _infer_conditioned(self, *args, **kwargs):
        protocol.sync(self.device)
        start = time.perf_counter()
        result = super()._infer_conditioned(*args, **kwargs)
        protocol.sync(self.device)
        self.mp_seconds = time.perf_counter() - start - result[1]["phase_update_seconds"]
        return result


def build(method, device):
    """Read each receiver’s iteration controls from its bound model configuration."""
    noise_mode = config.PILOT["parameters"]["noise_mode"]
    if method == "GP_MP_PE":
        binding = read_json(ROOT / "FINAL.json")
        model = TimedPhaseReceiver(
            ROOT / binding["phase_config"], device=device, noise_mode=noise_mode
        )
        return model
    if method == "GP_MP":
        gp, _ = protocol.configurations()
        return GPReceiver(gp, device=device, noise_mode=noise_mode)
    if method == "STMP":
        st = stmp_config(True)
        return EstimatedNoiseSTMPReceiver(st, device=device).base
    if method in BUDGET_CONFIG:
        return OffGridBudget(BUDGET_CONFIG[method], noise_mode=noise_mode)
    model = EstimatedNoiseBaselineReceiver(
        "offgrid_sbl" if method in OFFGRID_READOUT_METHODS else method, device="cpu"
    )
    if method == "offgrid_fixed":
        model.base.settings = replace(model.base.settings, update_offsets=False)
        model.configuration["offset_updates"] = False
        model.signature = json_digest(
            dict(
                configuration=model.configuration, base=model.base.signature, sources=model.sources
            )
        )
    return model.base


def execute(model, method, public, raw, device):
    protocol.sync(device)
    start = time.perf_counter()
    estimated_phase = method == "GP_MP_PE"
    arrays, record = model.infer(raw if estimated_phase else public)
    if method in READOUT_METHODS:
        key = "offgrid_sbl" if method in OFFGRID_READOUT_METHODS else method
        snr = activity_readout.estimated_snr(
            float(np.mean(abs(raw.observation) ** 2)),
            float(arrays.get("noise_variance_estimate", raw.noise_variance)),
        )
        threshold, _ = activity_readout.threshold(key, snr)
        energy = arrays["channel_energy"] if key == "offgrid_sbl" else arrays["coefficient_energy"]
        arrays["activity_decision"] = activity_readout.decide(
            arrays["activity_score"], energy, threshold
        )
    protocol.sync(device)
    seconds = time.perf_counter() - start
    if method in READOUT_METHODS:
        record["activity_readout"] = dict(
            estimated_snr_db=snr,
            threshold=float(threshold),
            score=arrays["activity_score"].tolist(),
            user_energy=energy.tolist(),
        )
    if estimated_phase:
        record["mp_seconds"] = model.mp_seconds
        record["phase_seconds"] = seconds - model.mp_seconds
    return arrays, record, seconds
