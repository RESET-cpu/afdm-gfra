"""Element-wise complex Bernoulli-Gaussian posterior mean in a unitary AFDM basis.

Cai et al., VI-B, Fig. 4: element-wise MMSE with a transform-domain BG prior.
The full integer delay/Doppler and 4x4 UPA bases below are the AFDM adaptation.
They are not Cai's OFDM delay/angular dictionary.
"""

import numpy as np
from scipy.special import expit

from channel import config as physical
from networks.array_transforms import spatial_fft
from waveform.afdm.continuous import continuous_path_matrix


class Transform:
    def __init__(self):
        n = physical.N
        self.coordinates = [(d, k) for d in range(n) for k in range(-n // 2, n // 2)]
        atoms = [
            continuous_path_matrix(
                n,
                d,
                k * physical.BANDWIDTH_HZ / n,
                1 / physical.BANDWIDTH_HZ,
                physical.N_CPP,
                physical.C1,
                physical.C2,
            )
            for d, k in self.coordinates
        ]
        self.basis = np.stack(atoms).reshape(n * n, n * n).T / np.sqrt(n)
        self.gram_max_error = float(np.max(abs(self.basis.conj().T @ self.basis - np.eye(n * n))))
        if self.gram_max_error > 1e-11:
            raise ValueError("Independent scalar AWGN requires a unitary basis")

    def forward(self, x):
        x = np.asarray(x, dtype=np.complex128)
        beam = spatial_fft(x)
        return (beam.reshape(*x.shape[:-2], 256) @ self.basis.conj()).reshape(x.shape)

    def inverse(self, z):
        z = np.asarray(z, dtype=np.complex128)
        beam = (z.reshape(*z.shape[:-2], 256) @ self.basis.T).reshape(z.shape)
        return spatial_fft(beam, inverse=True)


def posterior(z, noise_variance, rho, power=1.0):
    """CN(0,v) noise and (1-rho) delta_0 + rho CN(0,power/rho) prior."""
    if not 0 < rho <= 1 or noise_variance <= 0 or power <= 0:
        raise ValueError("Invalid BG/noise parameters")
    gamma = power / rho
    shrink = gamma / (gamma + noise_variance)
    if rho == 1:
        prob = np.ones_like(z.real)
    else:
        odds = np.log(rho) - np.log1p(-rho) - np.log1p(gamma / noise_variance)
        odds = odds + abs(z) ** 2 * shrink / noise_variance
        prob = expit(odds)
    mean = prob * shrink * z
    variance = (
        prob * (gamma * noise_variance / (gamma + noise_variance))
        + prob * (1 - prob) * abs(shrink * z) ** 2
    )
    return mean, variance


def infer(query, variance, transform, rho, power):
    z = transform.forward(query)
    mean, _ = posterior(z, variance, rho, power)
    return transform.inverse(mean)
