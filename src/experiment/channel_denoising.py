"""Direct AWGN observations and single-pass denoisers."""

import numpy as np

from channel.observation import array_sha256
from experiment import protocol
from experiment.config import CALIBRATION, DENOISING
from experiment.models import stmp_config
from receiver.baseline import bg_mmse
from receiver.baseline.denoising import Denoisers
from receiver.denoising import GenieMean, NoisyQuery, PretrainedFirst
from receiver.gp_mp.denoising import Denoiser
from scenario.channel_samples import clean_channels
from workspace import CONFIGS

BASELINES = ("offgrid_sbl", "somp")


def case(seed, variance, scale):
    physical, selected, priors = clean_channels(
        seed, DENOISING["users"], DENOISING["candidates"], genie_scale=scale
    )
    truth = physical / scale
    rng = np.random.default_rng(np.random.SeedSequence([seed, 8240]))
    epsilon = (rng.normal(size=truth.shape) + 1j * rng.normal(size=truth.shape)) / np.sqrt(2)
    query = truth + np.sqrt(variance) * epsilon
    identity = dict(
        seed=seed,
        users=selected.tolist(),
        variance=variance,
        scale=scale,
        truth_sha256=array_sha256(truth),
        query_sha256=array_sha256(query),
        standard_noise_sha256=array_sha256(epsilon),
    )
    return query, truth, priors, identity


def build(method, device):
    gp, _ = protocol.configurations()
    if method in BASELINES:
        cap = DENOISING["gamp_max_iterations"]
        return Denoisers(gp["scale"], cap)
    if method == "pretrained_white_first":
        return Denoiser(CONFIGS / "gp_mp.json", device=device, batch_size=DENOISING["candidates"])
    if method == "pretrained_first":
        return PretrainedFirst(stmp_config(False), device=device)
    if method == "elementwise_mmse":
        if CALIBRATION["status"] != "FROZEN_BEFORE_TEST":
            raise ValueError("Missing fixed BG-MMSE calibration")
        return bg_mmse.Transform()
    if method == "genie_bound":
        return GenieMean()
    if method == "noisy":
        return NoisyQuery()
    raise ValueError(method)


def infer(model, method, query, variance, priors):
    if method == "elementwise_mmse":
        return bg_mmse.infer(query, variance, model, CALIBRATION["rho"], CALIBRATION["power"]), {}
    if method in BASELINES:
        outputs = [model.infer(method, channel, variance)[0] for channel in query]
        return np.stack(outputs), {}
    return model.infer(query, variance, priors=priors if method == "genie_bound" else None)
