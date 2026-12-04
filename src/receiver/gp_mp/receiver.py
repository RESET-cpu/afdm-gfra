"""Public known-phase GP-MP receiver using only the adopted white networks."""

import time
import numpy as np
import torch
from workspace import ROOT
from channel.observation import ReceiverInput
from receiver.frontend.noise_estimation import estimate_spatial_noise
from receiver.common.activity import FrozenEvidence
from receiver.common.denoiser import Denoiser
from receiver.common.records import SpatialConfig
from receiver.gp_mp.configuration import verify
from receiver.gp_mp.moments import Moments
from receiver.gp_mp.iterations import run_spatial_score


class Receiver:
    def __init__(self, configuration, *, device="auto", noise_mode="estimated"):
        if noise_mode != "estimated":
            raise ValueError("GP-MP estimates noise from observations")
        self.configuration, self.checkpoints = verify(configuration)
        self.device = (
            ("cuda" if torch.cuda.is_available() else "cpu") if device == "auto" else device
        )
        self.noise_mode = noise_mode
        c = self.configuration
        self.controls = SpatialConfig(**c["ep"])
        self.model = Moments(
            ROOT / c["first_checkpoint"],
            device=self.device,
            batch_size=c["batch_size"],
            **c["variance_estimator"]
        )
        self.evidence = FrozenEvidence(ROOT / c["evidence_checkpoint"], device=self.device)
        if self.model.scale != c["scale"] or self.evidence.scale != c["scale"]:
            raise ValueError("Network normalization differs from the receiver configuration")
        if (
            self.evidence.first_sha256 != self.checkpoints["first_checkpoint"]
            or self.evidence.second_sha256 is not None
        ):
            raise ValueError("Activity classifier must be paired with the loaded denoiser")
        self.last_trace, self.denoiser = [], None

    def context(self):
        return dict(
            method="GP-MP",
            implementation="receiver.gp_mp.receiver:Receiver",
            activity_evidence=self.configuration["activity_evidence"],
            classifier_loaded=self.configuration["activity_evidence"] == "classifier",
            configuration=self.configuration,
            truth_loaded=False,
            array_response_loaded=False,
            input_fields=list(ReceiverInput.__dataclass_fields__),
            checkpoint_sha256=self.checkpoints,
            trace=list(self.last_trace),
            failed_denoiser_diagnostics={} if self.denoiser is None else self.denoiser.last,
            classifier_policy=self.configuration["classifier_policy"],
            classifier_retrained=True,
            classifier_epoch=self.configuration["classifier_epoch"],
            classifier_training_epochs=100,
            classifier_training_first_sha256=self.evidence.first_sha256,
            classifier_initialization="random",
            classifier_training_covariance="vI",
            query_covariance="vI",
            variance_source="finite_difference_conditional_mean",
            full_D_GEC=False,
            second_network_loaded=False,
            denoiser_training_noise="white Gaussian",
            denoiser_epoch=self.configuration["first_epoch"],
            phase_mode="known",
            supplied_phase_operator_used=True,
            oracle_phase_supplied=True,
            noise_mode="estimated",
            noise_truth_used=False,
            source_schema_note="Legacy checkpoint schema names retained; actual training covariance is white.",
        )

    def infer(self, inputs, *, observer=None):
        if not isinstance(inputs, ReceiverInput):
            raise TypeError("Public four-field input required")
        started = time.perf_counter()
        noise, noise_record = estimate_spatial_noise(inputs.observation)
        return self._infer_conditioned(
            inputs, noise, noise_record, started=started, observer=observer
        )

    def _infer_conditioned(self, inputs, noise, noise_record, *, started, observer=None):
        """Run the conditional receiver with its frontend's noise estimate."""
        c = self.configuration
        current = ReceiverInput(inputs.observation, inputs.operator, noise, inputs.activity_prior)
        self.model.reset()
        self.denoiser = Denoiser(
            self.model,
            self.evidence,
            activity_prior=inputs.activity_prior,
            conditional_variance_floor=c["conditional_variance_floor_checkpoint_normalized"],
            raw_site_residual_tolerance=self.controls.raw_site_residual_tolerance,
            activity_weight_residual_tolerance=self.controls.activity_weight_residual_tolerance,
            activity_stopping_reference=self.controls.activity_stopping_reference,
        )
        self.last_trace = []
        before = self.model.network_samples

        def observe(row, *args):
            self.last_trace.append(dict(row))
            if observer is not None:
                observer(row, *args)

        result = run_spatial_score(
            current,
            self.denoiser,
            scale=c["scale"],
            initial_variance=inputs.activity_prior
            * c["initialization"]["normalized_training_second_moment"],
            config=self.controls,
            observer=observe,
            decision_threshold=c["decision_threshold"],
            adapt=c.get("query_variance_update", {}).get("enabled", True),
        )
        if self.device == "cuda":
            torch.cuda.synchronize()
        arrays = dict(
            estimate=result.estimate,
            conditional_matrix=result.conditional_matrix,
            probabilities=result.probabilities,
            activity_decision=result.probabilities >= c["decision_threshold"],
            spatial_covariance=result.spatial_covariance,
            noise_variance_estimate=np.asarray(noise),
        )
        record = self.context()
        record.update(
            status="COMPLETE",
            candidate="posterior_expected_residual_query_variance",
            iterations=len(result.trace),
            converged=result.stopping_reason == "CONVERGED",
            stopping_reason=result.stopping_reason,
            seconds=time.perf_counter() - started,
            first_network_samples=self.model.network_samples - before,
            noise_estimation=noise_record,
            receiver_truth_used=False,
            query_variance_update="one damped posterior residual-energy update per outer iteration",
            limitations=[
                "Approximate neural posterior; no exact EM likelihood monotonicity or VAMP state-evolution guarantee.",
                "Scalar covariance and derivative approximation remain; physical noise estimate unchanged.",
            ],
        )
        return arrays, record
