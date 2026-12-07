"""Estimate the common phase from the pilots and the GP-MP posterior."""

from copy import deepcopy
from pathlib import Path
from dataclasses import asdict
from dataclasses import replace
import time
import numpy as np
from workspace import ROOT
from fileio import read_json
from fileio import sha256
from channel.unknown_phase import UnknownPhaseInput
from channel.observation import ReceiverInput
from channel.path_observation import PathPhaseInput
from channel.motion import effective_pilot, frame_offsets, phase_cycles
from receiver.gp_mp import initialization
from receiver.gp_mp.phase_update import PhaseRefinement, capture_phase
from receiver.gp_mp.receiver import Receiver


class PhaseReceiver(Receiver):
    def __init__(self, configuration, *, device="auto", noise_mode="estimated", motion=False):
        binding = (
            read_json(configuration)
            if isinstance(configuration, (str, Path))
            else deepcopy(configuration)
        )
        if binding["schema"] != "luo-path-doppler-phase-v1":
            raise ValueError("Expected the Luo path-Doppler phase configuration")
        for key in ("receiver_configuration", "phase_configuration", "initializer_source"):
            if sha256(ROOT / binding[key]) != binding[key + "_sha256"]:
                raise ValueError("Changed phase binding: " + key)
        self.frontend_binding = binding
        self.motion = motion
        self.phase_controls = initialization.Controls(
            **read_json(ROOT / binding["phase_configuration"])["phase_estimation"]
        )
        super().__init__(
            ROOT / binding["receiver_configuration"], device=device, noise_mode=noise_mode
        )

    def context(self):
        record = super().context()
        fields = ["observation", "pilot", "activity_prior"]
        if self.noise_mode == "known":
            fields.append("noise_variance")
        record.update(
            method="GP-MP-PE",
            implementation="receiver.gp_mp.phase_receiver:PhaseReceiver",
            phase_mode="estimated",
            supplied_phase_operator_used=False,
            supplied_phase_scope=None,
            oracle_phase_supplied=False,
            receiver_truth_used=False,
            input_fields=fields,
            phase_method=self.frontend_binding["orbital_phase_policy" if self.motion else "phase_policy"],
            phase_controls=asdict(self.phase_controls),
            range_motion_compensated=self.motion,
            frontend_binding=self.frontend_binding,
        )
        return record

    def infer(self, inputs, *, observer=None, phase_observer=None):
        if not isinstance(inputs, UnknownPhaseInput):
            raise TypeError("Estimated-phase GP-MP requires raw observation and original pilots")
        started = time.perf_counter()
        noise, noise_record = self.observation_noise(inputs)
        raw = replace(inputs, noise_variance=float(noise))
        refinement = None
        if self.motion:
            fitted, phase_record = initialization.estimate_motion(
                raw, self.phase_controls, observer=phase_observer)
            initial_slopes = fitted["phase_slopes"]
            operator = effective_pilot(raw.pilot, fitted["doppler_hz"],
                                       doppler_rate_hz_s=fitted["doppler_rate_hz_s"])
            conditioned = ReceiverInput(raw.observation, operator, noise, raw.activity_prior)
            cycles = phase_cycles(frame_offsets(len(raw.pilot))[:, None], fitted["doppler_hz"],
                                  fitted["doppler_rate_hz_s"])
            phase = np.exp(2j * np.pi * cycles)
            phase_arrays = dict(
                doppler_hz=fitted["doppler_hz"],
                doppler_rate_hz_s=fitted["doppler_rate_hz_s"],
                initial_phase=phase,
            )
        else:
            initial_slopes = capture_phase(raw, self.phase_controls)
            refinement = PhaseRefinement(
                raw.pilot, initial_slopes, max_sweeps=self.frontend_binding["max_phase_sweeps"],
                decision_threshold=self.configuration["decision_threshold"], observer=phase_observer)
            phase_record = dict(method="one pass of coarse physical atom screening and marginal ranking")
            phase_arrays = dict(
                initial_phase=np.exp(1j * np.arange(len(raw.pilot))[:, None] * initial_slopes)
            )
        conditional_start = time.perf_counter()
        if self.motion:
            arrays, record = self._infer_conditioned(conditioned, noise, noise_record,
                                                     started=conditional_start, observer=observer)
        else:
            c = self.configuration
            prior = raw.activity_prior * c["scale"]**2 * c["initialization"]["normalized_training_second_moment"]
            path_input = PathPhaseInput(raw, phase_arrays["initial_phase"][..., None], np.ones(1), prior)
            arrays, record = self._infer_path_phases(path_input, noise_record, started=conditional_start,
                                                    observer=observer, supplied=False, refinement=refinement)
        slopes = initial_slopes
        sweeps = []
        if refinement is not None:
            slopes, sweeps = refinement.slopes, refinement.sweeps
            phase = np.exp(1j * np.arange(len(raw.pilot))[:, None] * slopes)
        arrays.update(
            phase_slopes=slopes,
            initial_phase_slopes=initial_slopes,
            phase=phase,
            **phase_arrays,
        )
        update_seconds = record["phase_update_seconds"]
        record.update(
            candidate="orbital_motion_phase" if self.motion else "posterior_phase_refinement",
            phase_mode="estimated",
            oracle_phase_supplied=False,
            receiver_truth_used=False,
            supplied_phase_operator_used=False,
            input_noise_placeholder_ignored=self.noise_mode == "estimated",
            phase_initialization=phase_record,
            phase_noise_estimation=noise_record,
            frontend_binding=self.frontend_binding,
            actual_iteration_controls=asdict(self.controls),
            phase_updates_inside_receiver=sum(bool(step["moves"]) for step in sweeps),
            range_motion_compensated=self.motion,
            steps=sweeps,
            phase_seconds=conditional_start - started + update_seconds,
            conditional_receiver_seconds=record["seconds"] - update_seconds,
            seconds=time.perf_counter() - started,
            trace=self.last_trace,
            physical_path_search_used=self.motion or len(raw.pilot) > 1,
            path_search_during_updates=False,
            initializer_gain_or_power_forwarded=False,
        )
        return arrays, record
