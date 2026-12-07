"""Known-phase observations with one phase sequence per physical path."""

from dataclasses import dataclass, replace

import numpy as np
from scipy.linalg import cholesky, solve_triangular

from channel.observation import ReceiverInput
from channel.unknown_phase import UnknownPhaseInput


@dataclass(frozen=True)
class PathPhaseInput:
    raw: UnknownPhaseInput
    phases: np.ndarray  # [frame, user, path], relative to the first frame
    weights: np.ndarray  # nominal tap powers, normalized to sum to one
    prior_variance: float  # physical second moment of the total first-frame channel

    def with_noise(self, variance):
        return replace(self, raw=replace(self.raw, noise_variance=variance))

    def path_pilots(self):
        if len(self.raw.pilot) == 1:
            return self.raw.pilot[None]
        return self.phases.transpose(2, 0, 1)[..., None] * self.raw.pilot[None]

    def project(self):
        """Marginalize Gaussian path contrasts while estimating their sum.

        For X = sum_l X_l, take X_l = w_l X + Z_l with Gaussian contrasts
        independent of X and sum_l Z_l = 0. The exact phase factors define
        A_l. Project to A_bar = sum_l w_l A_l and whiten the covariance of
        W + sum_l A_l Z_l. The nonlinear prior on X is unchanged.
        """
        y, p = self.raw.observation, self.raw.pilot
        noise, activity = self.raw.noise_variance, self.raw.activity_prior
        if len(p) == 1:
            return ReceiverInput(y, p, noise, activity)
        if not np.any(self.phases != self.phases[..., :1]):
            return ReceiverInput(y, p * self.phases[..., :1], noise, activity)
        operators = self.path_pilots()
        mean = np.einsum("l,lqkn->qkn", self.weights, operators)
        relative_cov = np.eye(len(p), dtype=complex)
        for weight, operator in zip(self.weights, operators, strict=True):
            delta = (operator - mean).reshape(len(p), -1)
            relative_cov += (weight * self.prior_variance / noise) * (delta @ delta.conj().T)
        root = cholesky(relative_cov, lower=True)
        whitened_y = solve_triangular(root, y.reshape(len(p), -1), lower=True).reshape(y.shape)
        whitened_p = solve_triangular(root, mean.reshape(len(p), -1), lower=True).reshape(p.shape)
        return ReceiverInput(whitened_y, whitened_p, noise, activity)


KNOWN_PHASE_SCOPE = "True phase of each path relative to frame one"
