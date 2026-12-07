"""Linear updates for a sum of physical paths with known frame phases."""

from dataclasses import replace

import numpy as np
from scipy.linalg import cho_factor, cho_solve, eigh

from channel.observation import ReceiverInput
from receiver.common.linear import MMVLinear


def linear_moments(mean, correction, variance, fraction, antennas):
    if not 0 < fraction < 1:
        raise FloatingPointError("Invalid known-path linear response")
    posterior = variance * (1 - fraction) * np.eye(antennas)
    return mean + correction, posterior, mean + correction / fraction, posterior / fraction


class SpatialPathLinear(MMVLinear):
    """Initialize with the nominal frame covariance and measured spatial covariance."""

    def __init__(self, pilot, antennas, noise, temporal, spatial_power, spatial_basis):
        super().__init__(pilot, antennas, noise)
        self.gram = self.a @ self.a.conj().T
        self.spatial_basis = spatial_basis
        self.noise_by_mode = noise * np.eye(self.frames)[None] + spatial_power[:, None, None] * temporal

    def update(self, observation, mean, covariance):
        variance = np.trace(covariance).real / self.antennas
        residual = observation - self.forward(mean)
        modal = np.einsum("am,qmr->aqr", self.spatial_basis.conj().T, residual)
        solved = np.empty_like(modal)
        signal_covariance = variance * self.gram
        response = 0.
        for mode, noise in enumerate(self.noise_by_mode):
            factor = cho_factor(signal_covariance + noise, lower=True)
            result = cho_solve(factor, np.column_stack((modal[mode], self.gram)))
            solved[mode] = result[:, :modal.shape[-1]]
            response += np.trace(result[:, modal.shape[-1]:]).real
        correction = variance * self.adjoint(np.einsum("ma,aqr->qmr", self.spatial_basis, solved))
        fraction = variance * response / (self.a.shape[1] * self.antennas)
        return linear_moments(mean, correction, variance, fraction, self.antennas)


class ContrastLinear(MMVLinear):
    """Marginalize a low-rank Gaussian contrast across the full pilot observation."""

    def __init__(self, pilot, antennas, noise, contrasts):
        super().__init__(pilot, antennas, noise)
        response, self.basis = eigh(self.a @ self.a.conj().T)
        self.response = np.maximum(response, 0.)
        frames, antennas, rows, rank = contrasts.shape
        self.columns_matrix = contrasts.reshape(frames * antennas * rows, rank)
        self.design = (self.basis.conj().T @ contrasts.reshape(frames, -1)).reshape(frames, antennas * rows, rank)
        self.mode_gram = self.design.conj().transpose(0, 2, 1) @ self.design
        self.identity = np.eye(rank)
        self.contrast_factor = cho_factor(
            self.identity + self.columns_matrix.conj().T @ self.columns_matrix / noise, lower=True)

    def update(self, observation, mean, covariance):
        variance = np.trace(covariance).real / self.antennas
        frames, antennas, rows = observation.shape
        residual = self.basis.conj().T @ (observation - self.forward(mean)).reshape(frames, -1)
        weights = 1 / (self.noise + variance * self.response)
        weighted = weights[:, None] * residual
        factor = cho_factor(self.identity + np.einsum("q,qij->ij", weights, self.mode_gram), lower=True)
        target = np.einsum("qmj,qm->j", self.design.conj(), weighted)
        coordinates = cho_solve(factor, target)
        solved = weighted - weights[:, None] * (self.design @ coordinates)
        correction = variance * self.adjoint(self.basis @ solved)
        sensitivity = np.einsum("q,qij->ij", self.response * weights**2, self.mode_gram)
        trace = antennas * rows * np.dot(self.response, weights)
        trace -= np.trace(cho_solve(factor, sensitivity)).real
        fraction = variance * trace / (self.a.shape[1] * antennas * rows)
        return linear_moments(mean, correction, variance, fraction, antennas)

    def contrast_mean(self, residual):
        target = self.columns_matrix.conj().T @ residual.ravel() / self.noise
        return cho_solve(self.contrast_factor, target)


class KnownPathModel:
    """Infer the channel near the block center and return its first-frame moments."""

    @staticmethod
    def has_contrasts(inputs):
        return np.any(inputs.phases != inputs.phases[..., :1])

    def __init__(self, inputs, scale):
        raw = inputs.raw
        self.scale = scale
        self.noise = raw.noise_variance / scale**2
        self.path_power = inputs.weights
        self.active_variance = inputs.prior_variance / (scale**2 * raw.activity_prior)
        middle = inputs.phases[(len(raw.pilot) - 1) // 2]
        relative = middle / middle[:, :1]
        self.back = relative.conj()
        self.back_mean = self.back @ self.path_power
        center = replace(inputs, phases=inputs.phases / relative[None])
        pilots = center.path_pilots()
        mean = np.einsum("l,lqkn->qkn", self.path_power, pilots)
        self.delta = pilots - mean
        self.conditioned = ReceiverInput(raw.observation, mean, raw.noise_variance, raw.activity_prior)
        self.updated = False
        self.checked = False

        temporal = np.zeros((len(mean), len(mean)), complex)
        for power, delta in zip(self.path_power, self.delta, strict=True):
            matrix = delta.reshape(len(mean), -1)
            temporal += (inputs.prior_variance * power / scale**2) * (matrix @ matrix.conj().T)
        samples = raw.observation.transpose(1, 0, 2).reshape(raw.observation.shape[1], -1)
        power, basis = eigh(samples @ samples.conj().T / samples.shape[1])
        power = np.maximum(power - raw.noise_variance, 0.)
        spatial_power = power * len(power) / power.sum() if power.sum() > 0 else np.ones_like(power)
        self.linear = SpatialPathLinear(mean, samples.shape[0], self.noise, temporal, spatial_power, basis)

    def refine(self, state, threshold):
        self.checked = True
        users = np.flatnonzero(state.activity >= threshold)
        shape = state.mean[users]
        n_entries = np.prod(state.mean.shape[1:])
        norm = np.linalg.norm(shape.reshape(len(users), n_entries), axis=1)
        supported = norm > 0.
        self.users = users[supported]
        if not len(self.users):
            return False
        self.shape = shape[supported] / norm[supported, None, None, None]
        self.refined_probabilities = state.activity[self.users]
        self.weights = np.sqrt(self.active_variance * n_entries * self.path_power[None]
                               * self.refined_probabilities[:, None])
        columns = np.einsum("lqkn,kmrn,kl->qmrkl", self.delta[:, :, self.users],
                            self.shape, self.weights, optimize=True)
        observation = self.conditioned.observation
        self.linear = ContrastLinear(self.conditioned.operator, observation.shape[1], self.noise,
                                     columns.reshape(*observation.shape, -1))
        self.updated = True
        return True

    def _backproject(self, estimate):
        residual = self.conditioned.observation / self.scale - self.linear.forward(estimate / self.scale)
        coords = self.linear.contrast_mean(residual)
        weights = (self.back[self.users] - self.back_mean[self.users, None]) * self.weights
        correction = self.scale * (weights * coords.reshape(weights.shape)).sum(axis=1)
        correction = (correction / self.refined_probabilities)[:, None, None, None] * self.shape
        return correction, weights

    def first_frame_mean(self, estimate, probabilities):
        first = self.back_mean[:, None, None, None] * estimate
        if self.updated:
            correction, _ = self._backproject(estimate)
            first[self.users] += probabilities[self.users, None, None, None] * correction
        return first

    def first_frame(self, result):
        gain = self.back_mean[:, None, None, None]
        estimate = gain * result.estimate
        conditional = gain * result.conditional_matrix
        covariance = abs(self.back_mean[:, None, None])**2 * np.asarray(result.spatial_covariance, complex)
        if self.updated:
            correction, weights = self._backproject(result.estimate)
            estimate[self.users] += result.probabilities[self.users, None, None, None] * correction
            # Retain the conditional contrast uncertainty at the estimated center channel.
            coord_covariance = cho_solve(self.linear.contrast_factor, self.linear.identity)
            paths = len(self.path_power)
            for j, user in enumerate(self.users):
                block = slice(j * paths, (j + 1) * paths)
                variance = (weights[j] @ coord_covariance[block, block] @ weights[j].conj()).real
                shape = self.shape[j].reshape(self.linear.antennas, -1)
                probability = result.probabilities[user]
                base = conditional[user].reshape(self.linear.antennas, -1)
                mean = base + correction[j].reshape(base.shape)
                covariance[user] += (self.scale**2 * variance * probability / self.refined_probabilities[j]
                                     / shape.shape[1]) * (shape @ shape.conj().T)
                covariance[user] += (probability * (1 - probability) / shape.shape[1]
                                     * (mean @ mean.conj().T - base @ base.conj().T))
            conditional[self.users] += correction
        covariance = (covariance + covariance.swapaxes(-1, -2).conj()) / 2
        return replace(result, estimate=estimate, conditional_matrix=conditional, spatial_covariance=covariance)
