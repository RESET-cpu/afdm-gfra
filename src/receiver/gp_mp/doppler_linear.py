"""Marginalize a first-order channel change in the GP-MP linear module."""

import numpy as np
from scipy.linalg import cholesky, solve_triangular

from channel.config import FRAME_DURATION_S
from receiver.common.linear import SpatialLinear


class DopplerLinear(SpatialLinear):
    """Use Y = A X + diag(t) A D + W with an independent Gaussian D prior."""

    def __init__(self, operator, antennas, noise, derivative_variance):
        frames = len(operator)
        self.physical_matrix = operator.reshape(frames, -1)
        times = FRAME_DURATION_S * np.arange(frames)
        update_matrix = times[:, None] * self.physical_matrix
        self.relative_variance = derivative_variance / noise
        relative_noise = np.eye(frames) + self.relative_variance * (update_matrix @ update_matrix.conj().T)
        self.root = cholesky(relative_noise, lower=True)
        self.whitened_update = solve_triangular(self.root, update_matrix, lower=True)
        whitened = solve_triangular(self.root, self.physical_matrix, lower=True).reshape(operator.shape)
        super().__init__(whitened, antennas, noise)

    def update(self, observation, mean, covariance):
        whitened = solve_triangular(self.root, observation.reshape(self.frames, -1), lower=True)
        return super().update(whitened.reshape(observation.shape), mean, covariance)

    def forward(self, value):
        """The physical predicted observation from the reference-frame channel."""
        return (self.physical_matrix @ self.pack(value)).reshape(self.frames, self.antennas, -1)

    def mean_derivative(self, observation, mean):
        residual = (observation - self.forward(mean)).reshape(self.frames, -1)
        whitened = solve_triangular(self.root, residual, lower=True)
        return self.unpack(self.relative_variance * (self.whitened_update.conj().T @ whitened))
