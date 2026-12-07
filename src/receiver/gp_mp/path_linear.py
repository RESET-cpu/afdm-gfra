"""Known path phases in GP-MP. Only the final channel estimate uses the residual."""

from dataclasses import replace

import numpy as np
from scipy.linalg import cho_factor, cho_solve

from channel.observation import ReceiverInput
from receiver.common.linear import SpatialLinear


class KnownPathModel:
    """Infer the channel near the block center and return its first-frame moments."""

    @staticmethod
    def has_contrasts(inputs):
        return np.any(inputs.phases != inputs.phases[..., :1])

    def __init__(self, inputs, scale):
        raw = inputs.raw
        self.scale = scale
        self.noise = raw.noise_variance / scale**2
        self.paths = inputs.phases.shape[-1]
        self.active_variance = inputs.prior_variance / (scale**2 * raw.activity_prior)
        middle = inputs.phases[(len(raw.pilot) - 1) // 2]
        relative = middle / middle[:, :1]
        self.back = relative.conj()
        self.back_mean = self.back.mean(axis=1)
        center = replace(inputs, phases=inputs.phases / relative[None])
        pilots = center.path_pilots()
        mean = pilots.mean(axis=0)
        self.delta = pilots - mean
        self.conditioned = ReceiverInput(raw.observation, mean, raw.noise_variance, raw.activity_prior)
        self.ready = False
        self.checked = False

        self.linear = SpatialLinear(mean, raw.observation.shape[1], self.noise)
        self.factor = None

    def save_estimates(self, state, threshold):
        """Keep the first eligible means and probabilities without changing MP."""
        self.checked = True
        users = np.flatnonzero(state.activity >= threshold)
        shape = state.mean[users]
        n_entries = np.prod(state.mean.shape[1:])
        norm = np.linalg.norm(shape.reshape(len(users), n_entries), axis=1)
        supported = norm > 0.
        self.users = users[supported]
        if not len(self.users):
            return
        self.shape = shape[supported] / norm[supported, None, None, None]
        self.saved_probabilities = state.activity[self.users]
        self.amplitude = np.sqrt(self.active_variance * n_entries * self.saved_probabilities / self.paths)
        self.ready = True

    def _backproject(self, estimate):
        # Diagnostic observers can request the same output for intermediate iterates.
        if self.factor is None:
            columns = np.einsum("lqkn,kmrn,k->qmrkl", self.delta[:, :, self.users],
                                self.shape, self.amplitude, optimize=True)
            self.columns = columns.reshape(self.conditioned.observation.size, -1)
            self.identity = np.eye(self.columns.shape[1])
            self.factor = cho_factor(
                self.identity + self.columns.conj().T @ self.columns / self.noise, lower=True)
        residual = self.conditioned.observation / self.scale - self.linear.forward(estimate / self.scale)
        coords = cho_solve(self.factor, self.columns.conj().T @ residual.ravel() / self.noise)
        weights = (self.back[self.users] - self.back_mean[self.users, None]) * self.amplitude[:, None]
        correction = self.scale * (weights * coords.reshape(weights.shape)).sum(axis=1)
        correction = (correction / self.saved_probabilities)[:, None, None, None] * self.shape
        return correction, weights

    def first_frame_mean(self, estimate, probabilities):
        first = self.back_mean[:, None, None, None] * estimate
        if self.ready:
            correction, _ = self._backproject(estimate)
            first[self.users] += probabilities[self.users, None, None, None] * correction
        return first

    def first_frame(self, result):
        gain = self.back_mean[:, None, None, None]
        estimate = gain * result.estimate
        conditional = gain * result.conditional_matrix
        covariance = abs(self.back_mean[:, None, None])**2 * np.asarray(result.spatial_covariance, complex)
        if self.ready:
            correction, weights = self._backproject(result.estimate)
            estimate[self.users] += result.probabilities[self.users, None, None, None] * correction
            # Retain the conditional contrast uncertainty at the estimated center channel.
            coord_covariance = cho_solve(self.factor, self.identity)
            paths = self.paths
            for j, user in enumerate(self.users):
                block = slice(j * paths, (j + 1) * paths)
                variance = (weights[j] @ coord_covariance[block, block] @ weights[j].conj()).real
                shape = self.shape[j].reshape(self.linear.antennas, -1)
                probability = result.probabilities[user]
                base = conditional[user].reshape(self.linear.antennas, -1)
                mean = base + correction[j].reshape(base.shape)
                covariance[user] += (self.scale**2 * variance * probability / self.saved_probabilities[j]
                                     / shape.shape[1]) * (shape @ shape.conj().T)
                covariance[user] += (probability * (1 - probability) / shape.shape[1]
                                     * (mean @ mean.conj().T - base @ base.conj().T))
            conditional[self.users] += correction
        covariance = (covariance + covariance.swapaxes(-1, -2).conj()) / 2
        return replace(result, estimate=estimate, conditional_matrix=conditional, spatial_covariance=covariance)
