"""Compare Gaussian and learned channel moments and activity probabilities."""

import time

import numpy as np
import torch

from experiment import config, protocol
from receiver.common.activity import FrozenEvidence
from receiver.common.denoiser import Denoiser
from receiver.common.posterior import full_posterior
from receiver.common.records import MatrixMomentEstimate, SpatialConfig
from receiver.gp_mp.configuration import verify
from receiver.gp_mp.covariance import Covariance
from receiver.gp_mp.iterations import run_spatial_score
from receiver.gp_mp.operators import Spectral
from receiver.gp_mp.path_linear import KnownPathModel
from receiver.gp_mp.second_moments import MatchedSecondMoments
from workspace import CONFIGS, ROOT


class GaussianActivity(Denoiser):
    @staticmethod
    def validate_evidence(moments, evidence):
        assert evidence is None


class GaussianChannel:
    def __init__(self, power, support):
        self.power, self.noise_support, self.samples = power, support, 0

    def infer(self, r, v):
        gain = self.power / (self.power + v)
        self.samples += len(r)
        return MatrixMomentEstimate(gain[:, None, None, None] * r, gain * v)


class ClassifierInput:
    """Use precisely the first-network feature the classifier was trained on."""

    def __init__(self, network, evidence):
        self.network, self.evidence = network, evidence
        self.noise_support = evidence.noise_support
        self.training_class_prior = evidence.training_class_prior
        self.calls = 0

    @torch.inference_mode()
    def mean(self, r, v):
        assert len(r) == config.PILOT["parameters"]["users"]
        x = torch.as_tensor(np.stack((r.real, r.imag), 1), dtype=torch.float32, device="cuda")
        power = torch.as_tensor(v, dtype=x.dtype, device="cuda")
        eye = torch.eye(16, dtype=torch.complex64, device="cuda").expand(len(r), -1, -1)
        m = (
            self.network(
                x,
                Covariance(power, eye, eye),
                Spectral(eye, eye, (power[:, None, None] / 2).expand(-1, 16, 16)),
            )
            .cpu()
            .numpy()
            .astype(float)
        )
        return m[:, 0] + 1j * m[:, 1]

    def infer(self, r, v, unused_gaussian_mean):
        self.calls += 1
        return self.evidence.infer(r, v, self.mean(r, v))


class Ablation:
    def __init__(self, device, cap):
        cfg, _ = verify(CONFIGS / "gp_mp.json")
        controls = SpatialConfig(**dict(cfg["ep"], iterations=cap))
        power = cfg["initialization"]["normalized_training_second_moment"]
        assert cfg["decision_threshold"] == 0.5 and cfg["query_variance_update"]["enabled"]
        matched = classifier = features = None
        if device == "cuda":
            matched = MatchedSecondMoments(
                ROOT / cfg["first_checkpoint"],
                ROOT / cfg["second_checkpoint"],
                device=device,
                batch_size=cfg["batch_size"],
            )
            classifier = FrozenEvidence(ROOT / cfg["evidence_checkpoint"], device=device)
            assert (
                matched.scale == classifier.scale == cfg["scale"]
                and matched.batch_size == cfg["batch_size"]
            )
            assert matched.noise_support == tuple(classifier.noise_support)
            assert (
                classifier.first_sha256 == cfg["first_checkpoint_sha256"]
                and classifier.second_sha256 is None
            )
            features = ClassifierInput(matched.network, classifier)
        self.configuration = cfg
        self.controls = controls
        self.power = power
        self.matched = matched
        self.classifier = classifier
        self.features = features

    def run(self, arm, scene, case, parameters):
        cfg, controls, power = self.configuration, self.controls, self.power
        matched, classifier, features = self.matched, self.classifier, self.features
        public, raw, truth, hashes = case
        path = KnownPathModel(public, cfg["scale"])
        inp = path.conditioned
        if arm in "AB":
            matched.reset()
            moments = matched
        else:
            moments = GaussianChannel(
                power, features.noise_support if arm == "C" else (0.0, float("inf"))
            )
        evidence = classifier if arm == "A" else features if arm == "C" else None
        factory = Denoiser if arm in "AC" else GaussianActivity
        denoiser = factory(
            moments,
            evidence,
            activity_prior=inp.activity_prior,
            conditional_variance_floor=cfg["conditional_variance_floor_checkpoint_normalized"],
            raw_site_residual_tolerance=controls.raw_site_residual_tolerance,
            activity_weight_residual_tolerance=controls.activity_weight_residual_tolerance,
            activity_stopping_reference=controls.activity_stopping_reference,
        )
        old_calls = features.calls if features else 0
        before = (
            (matched.first_network_samples, matched.second_network_samples) if matched else (0, 0)
        )
        active = np.asarray(truth["activity"], bool)
        trace = []

        def observe(row, state, r, v, *args):
            h = state.mean * cfg["scale"]
            corrected = bool(trace and trace[-1]["saved"])
            estimate = (
                path.first_frame_mean(h, state.activity)
                if corrected
                else path.back_mean[:, None, None, None] * h
            )
            decision = state.activity >= cfg["decision_threshold"]
            assert decision.shape == active.shape and np.isfinite(estimate).all()
            error = float(np.sum(abs(estimate - truth["channel"]) ** 2))
            if scene == config.FIRST_SCENE and not trace:
                v = float(np.trace(v).real / r.shape[1])
                variance = np.full(len(r), v)
                if arm == "A":
                    expected = denoiser.snapshot["full_score_mean"]
                    np.testing.assert_array_equal(features.mean(r, variance), expected)
                if arm in "CD":
                    exact = full_posterior(
                        r, v, np.zeros_like(r), np.full(len(r), power), inp.activity_prior
                    )
                    np.testing.assert_allclose(
                        denoiser.snapshot["full_score_mean"],
                        exact.conditional_mean,
                        rtol=1e-12,
                        atol=1e-12,
                    )
                    np.testing.assert_allclose(
                        denoiser.snapshot["raw_network_variance"],
                        power * v / (power + v),
                        rtol=1e-12,
                    )
                    if arm == "D":
                        np.testing.assert_allclose(
                            state.activity, exact.activity, rtol=1e-8, atol=1e-10
                        )
            trace.append(
                dict(
                    iteration=int(row["iteration"]),
                    full_error=error,
                    misses=int(np.sum(active & ~decision)),
                    false_alarms=int(np.sum(~active & decision)),
                    corrected=corrected,
                    saved=bool(path.ready),
                    converged=bool(row["converged"]),
                    classifier=bool(row["classifier_calls"]),
                    unsupported=int(row["unsupported_users"]),
                    floored=bool(row["conditional_variance_floored"]),
                    reused=bool(row["reused_site"]),
                )
            )

        started = time.perf_counter()
        result = run_spatial_score(
            inp,
            denoiser,
            scale=cfg["scale"],
            initial_variance=inp.activity_prior * power,
            config=controls,
            observer=observe,
            decision_threshold=cfg["decision_threshold"],
            adapt=True,
            derivative_variance=0.0,
            path_model=path,
        )
        arrays = dict(
            estimate=result.estimate,
            probabilities=result.probabilities,
            activity_decision=result.probabilities >= cfg["decision_threshold"],
        )
        assert all(np.isfinite(a).all() for a in arrays.values())
        metrics = protocol.score_arrays(arrays, truth)
        n = len(trace)
        assert 1 <= n <= controls.iterations and n == len(result.trace)
        assert result.stopping_reason == (
            "CONVERGED" if trace[-1]["converged"] else "MAX_ITERATIONS"
        )
        assert n == controls.iterations or result.stopping_reason == "CONVERGED"
        for k in ("full_error", "misses", "false_alarms"):
            np.testing.assert_allclose(trace[-1][k], metrics[k], rtol=1e-10, atol=1e-10)
        supported = sum(x["unsupported"] == 0 for x in trace)
        evidence_calls = denoiser.classifier_calls
        feature_calls = features.calls - old_calls if features else 0
        assert evidence_calls == (supported if arm in "AC" else 0)
        assert feature_calls == (supported if arm == "C" else 0)
        samples = (
            (matched.first_network_samples - before[0], matched.second_network_samples - before[1])
            if matched
            else (0, 0)
        )
        assert samples == ((len(active) * supported,) * 2 if arm in "AB" else (0, 0))
        return dict(
            arm=arm,
            method=config.VARIANTS[arm],
            scene=scene,
            cap=controls.iterations,
            parameters=parameters,
            input_hashes=hashes,
            supplied_noise_variance=raw.noise_variance,
            active=metrics["active"],
            inactive=metrics["inactive"],
            signal_energy=metrics["signal_energy"],
            metrics=metrics,
            iterations=n,
            stopping_reason=result.stopping_reason,
            status="COMPLETE",
            trace=trace,
            classifier_calls=evidence_calls,
            feature_first_calls=feature_calls,
            channel_network_samples=samples,
            seconds=time.perf_counter() - started,
        )
