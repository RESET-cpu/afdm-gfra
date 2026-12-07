"""Proposed receiver: linear update, denoising, extrinsic feedback, stopping.

The equations and the two damping operations follow docs/THEORY.md, T3鈥揟5
and T13鈥揟17. Diagnostic calculations are collected below the iteration loop.
"""

import time

import numpy as np

from channel.observation import ReceiverInput
from receiver.common.iteration import (moment_damp, _iteration_changes, _stopping_step, _message_diagnostics)
from receiver.common.gaussian import gaussian_extrinsic
from receiver.common.gaussian import hermitian
from receiver.common.linear import SpatialLinear
from receiver.common.records import SpatialConfig
from receiver.common.records import SpatialResult




def run_spatial_score(
    inputs, denoiser, *, scale, initial_variance, config=None, observer=None, decision_threshold=0.5,
    path_model=None,
):
    """Run the shared-covariance message updates in normalized coordinates.

    ``prior, prior_cov`` are the incoming linear-module message;
    ``r, v`` are the denoiser query; ``out, out_v`` feed the next iteration.
    Activity probabilities and channel moments are returned by one denoiser.
    """
    if not isinstance(inputs, ReceiverInput):
        raise TypeError("four-field ReceiverInput required")
    cfg = SpatialConfig() if config is None else config
    cfg.validate_stopping()
    if cfg.covariance_mode not in ("spatial", "isotropic"):
        raise ValueError("unknown covariance mode")
    if cfg.decision_stability_window and (
        not np.isfinite(decision_threshold) or not 0 < decision_threshold < 1
    ):
        raise ValueError("finite decision threshold between zero and one required")

    # Initialization: x_p = 0, covariance = activity prior 脳 training power.
    y = inputs.observation / scale
    noise = inputs.noise_variance / scale**2
    tick = time.monotonic()
    linear = SpatialLinear(inputs.operator, y.shape[1], noise) if path_model is None else path_model.linear
    setup = time.monotonic() - tick
    initial = float(initial_variance)
    prior_cov = np.eye(linear.antennas) * max(initial, 1e-12)
    prior = np.zeros((linear.users, linear.antennas, y.shape[2], linear.columns), complex)
    old_r = old_v = old_out = old_out_v = old_mean = old_p = None
    stable = fresh = decision_stable = 0
    old_decision = None
    trace = []
    started = time.monotonic()
    reason = "MAX_ITERATIONS"

    for iteration in range(1, cfg.iterations + 1):
        # A. Linear posterior and extrinsic query, followed by damping (T3鈥揟5).
        tick = time.monotonic()
        _, _, r, v = linear.update(y, prior, prior_cov)
        linear_seconds = time.monotonic() - tick
        r, v = moment_damp(old_r, old_v, r, v, cfg.damping)

        # B. Score moments, activity classification and joint moments (T13鈥揟16).
        state = denoiser(r, v)
        posterior = hermitian(state.spatial_covariance.mean(axis=0))
        if cfg.covariance_mode == "isotropic":
            posterior = np.eye(linear.antennas) * np.trace(posterior).real / linear.antennas

        # Extrinsic feedback to A, followed by the second damping operation (T17).
        out, out_v, fraction, used = gaussian_extrinsic(
            state.mean,
            posterior,
            r,
            v,
            cfg.variance_fraction_floor,
            cfg.variance_fraction_ceiling,
        )
        out, out_v = moment_damp(old_out, old_out_v, out, out_v, cfg.damping)
        if not np.isfinite(out).all() or not np.isfinite(out_v).all():
            raise FloatingPointError("invalid extrinsic output")

        # Stop only after the completed update satisfies the configured windows.
        changes = _iteration_changes(state, old_mean, old_p, v, old_v)
        change, estimate_change, activity_change, input_covariance_change = changes
        stable, fresh, decision_stable, old_decision, converged = _stopping_step(
            cfg,
            iteration,
            change,
            estimate_change,
            activity_change,
            input_covariance_change,
            denoiser.message_fresh,
            state.activity,
            decision_threshold,
            stable,
            fresh,
            decision_stable,
            old_decision,
        )
        path_covariance_updated = False
        if (path_model is not None and not path_model.checked and iteration < cfg.iterations
                and denoiser.last['site_accepted'] and decision_stable >= cfg.decision_stability_window):
            path_covariance_updated = path_model.refine(state, decision_threshold)
            if path_covariance_updated:
                converged = False
        row = dict(
            iteration=iteration,
            convergence_change=change,
            converged=converged,
            estimate_change=estimate_change,
            activity_change=activity_change,
            input_covariance_change=input_covariance_change,
            stable_iterations=stable,
            fresh_iterations=fresh,
            linear_seconds=linear_seconds,
            path_covariance_updated=path_covariance_updated,
            **_message_diagnostics(linear, y, state.mean, v, posterior, fraction, used, noise),
            **denoiser.last,
        )
        if cfg.decision_stability_window:
            row["decision_stable_iterations"] = decision_stable
        trace.append(row)
        if observer is not None:
            observer(row, state, r, v, prior, prior_cov, out, out_v, posterior)

        old_r, old_v, old_out, old_out_v = r, v, out, out_v
        old_mean, old_p = state.mean.copy(), state.activity.copy()
        prior, prior_cov = out, out_v
        if path_covariance_updated:
            linear = path_model.linear
            old_r = old_v = old_mean = old_p = old_decision = None
            stable = fresh = decision_stable = 0
            denoiser.previous_activity = None
        if converged:
            reason = "CONVERGED"
            break

    result = SpatialResult(
        state.mean * scale,
        state.conditional_mean * scale,
        state.activity,
        state.spatial_covariance * scale**2,
        tuple(trace),
        reason,
        setup,
        time.monotonic() - started,
    )
    return result if path_model is None else path_model.first_frame(result)






