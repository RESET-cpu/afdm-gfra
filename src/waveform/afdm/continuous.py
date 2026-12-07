"""Fractional-delay AFDM with a periodically interpolated transmit block."""
from functools import lru_cache

import numpy as np
from waveform.afdm.path_operator_multicycle_full import daft_matrix

WAVEFORM_ID = "luo_periodic_fourier_ideal_point_sampling"


@lru_cache
def _transforms(n, c1, c2):
    fourier = np.fft.fft(np.eye(n), axis=0, norm="ortho")
    daft = daft_matrix(n, c1, c2)
    return fourier.conj().T, fourier @ daft.conj().T, daft


def continuous_path_matrix(n, delay_samples, doppler_hz, ts, start, c1, c2, *, derivative_order=0):
    """Luo Eq. (35), with optional derivatives in delay samples and Doppler Hz."""
    delay = np.asarray(delay_samples, dtype=float)
    frequency = np.asarray(doppler_hz, dtype=float)
    origin = np.asarray(start, dtype=float)
    if (n <= 0 or ts <= 0 or not np.isfinite([ts, c1, c2]).all()
            or not np.isfinite(delay).all() or np.any(delay < 0)
            or not np.isfinite(frequency).all() or not np.isfinite(origin).all()):
        raise ValueError('finite nonnegative delay and a positive sample rate required')
    index = np.arange(n)
    inverse_fourier, fourier_idaft, daft = _transforms(n, c1, c2)
    delay_phase = np.exp(-2j * np.pi * index * delay[..., None] / n)
    delayed = (inverse_fourier * delay_phase[..., None, :]) @ fourier_idaft
    times = origin[..., None] + index
    doppler = np.exp(2j * np.pi * frequency[..., None] * ts * times)
    matrix = daft @ (doppler[..., :, None] * delayed)
    if derivative_order == 0:
        return matrix

    delay_rate = -2j * np.pi * index / n
    frequency_rate = 2j * np.pi * ts * times
    delayed_d = (inverse_fourier * (delay_phase * delay_rate)[..., None, :]) @ fourier_idaft
    doppler_d = (doppler * frequency_rate)[..., :, None]
    doppler = doppler[..., :, None]
    first = np.stack((daft @ (doppler * delayed_d), daft @ (doppler_d * delayed)), axis=-3)
    if derivative_order == 1:
        return matrix, first, None

    delayed_dd = (inverse_fourier * (delay_phase * delay_rate**2)[..., None, :]) @ fourier_idaft
    second = np.stack((daft @ (doppler * delayed_dd), daft @ (doppler_d * delayed_d),
                       daft @ (doppler_d * frequency_rate[..., :, None] * delayed)), axis=-3)
    return matrix, first, second


