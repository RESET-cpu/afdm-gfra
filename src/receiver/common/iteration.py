"""Shared damping, stopping counters and message diagnostics."""
import numpy as np
from scipy.linalg import eigh

def moment_damp(old_mean, old_cov, mean, cov, weight):
    """Interpolate the two Gaussian parameters with the new-value weight."""
    if old_mean is None:
        return mean, cov
    return (
        (1 - weight) * old_mean + weight * mean,
        (1 - weight) * old_cov + weight * cov,
    )


def _iteration_changes(state, old_mean, old_p, covariance, old_covariance):
    if old_mean is None:
        return None, None, None, None
    estimate_change = float(
        np.linalg.norm(state.mean - old_mean)
        / max(np.linalg.norm(state.mean), np.linalg.norm(old_mean), 1e-12)
    )
    activity_change = float(np.max(abs(state.activity - old_p)))
    covariance_change = float(
        np.linalg.norm(covariance - old_covariance)
        / max(np.linalg.norm(covariance), np.linalg.norm(old_covariance))
    )
    return (
        max(estimate_change, activity_change, covariance_change),
        estimate_change,
        activity_change,
        covariance_change,
    )


def _stopping_step(
    cfg,
    iteration,
    change,
    estimate_change,
    activity_change,
    input_covariance_change,
    message_fresh,
    probabilities,
    decision_threshold,
    stable,
    fresh,
    decision_stable,
    old_decision,
):
    """Advance prefix-only counters; a decision window counts rows, not changes."""
    if cfg.activity_convergence_tolerance is None:
        stable_now = change is not None and change < cfg.convergence_tolerance
    else:
        stable_now = (
            estimate_change is not None
            and estimate_change < cfg.convergence_tolerance
            and input_covariance_change < cfg.convergence_tolerance
            and activity_change < cfg.activity_convergence_tolerance
        )
    stable = stable + 1 if stable_now else 0
    fresh = fresh + 1 if message_fresh else 0
    if cfg.decision_stability_window:
        decision = np.asarray(probabilities) >= decision_threshold
        decision_stable = (
            decision_stable + 1
            if old_decision is not None and np.array_equal(decision, old_decision)
            else 1
        )
        old_decision = decision.copy()
    converged = (
        iteration >= cfg.min_iterations
        and stable >= cfg.convergence_patience
        and fresh >= cfg.convergence_patience
        and decision_stable >= cfg.decision_stability_window
    )
    return stable, fresh, decision_stable, old_decision, bool(converged)


def _message_diagnostics(linear, observation, mean, covariance, posterior, fraction, used, noise):
    """Record message diagnostics without participating in the updates."""
    return dict(
        input_variance_trace=float(np.trace(covariance).real / linear.antennas),
        input_eigen_min=float(eigh(covariance, eigvals_only=True).min()),
        input_eigen_max=float(eigh(covariance, eigvals_only=True).max()),
        posterior_variance_trace=float(np.trace(posterior).real / linear.antennas),
        variance_fraction_min=float(fraction.min()),
        variance_fraction_max=float(fraction.max()),
        projected_eigenvalues=int(np.count_nonzero(fraction != used)),
        residual_power=float(np.mean(abs(observation - linear.forward(mean)) ** 2)),
        noise_variance=noise,
    )

