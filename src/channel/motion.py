"""Effective pilots for a common orbital delay drift per device."""
import numpy as np

from channel import config as cfg
from scenario.geometry import C_LIGHT_M_S
from waveform.afdm.continuous import continuous_path_matrix


def frame_offsets(frames):
    return cfg.FRAME_DURATION_S * np.arange(frames)


def delay_samples_from_phase_cycles(cycles):
    """Positive carrier convention: Doppler is minus the carrier times delay rate."""
    return -cfg.BANDWIDTH_HZ / cfg.CARRIER_HZ * cycles


def phase_cycles(time, doppler_hz, doppler_rate_hz_s):
    return time * doppler_hz + .5 * time**2 * doppler_rate_hz_s


def doppler_rate_from_array(doppler_hz, path_gains):
    """Intersect the estimated LOS direction with the Earth under the circular-orbit model."""
    array = cfg.upa4x4()
    gains = np.asarray(path_gains).reshape(-1, array.M_y, array.M_z)
    across_y = np.sum(gains[:, :-1].conj() * gains[:, 1:], axis=(1, 2))
    mu_y = np.angle(across_y) / (2 * np.pi * array.d_y_over_lambda)
    radius = cfg.EARTH_RADIUS_M
    orbit_radius = radius + cfg.ORBIT_ALTITUDE_M
    omega = np.sqrt(cfg.EARTH_MU_M3_S2 / orbit_radius**3)
    range_rate = -C_LIGHT_M_S * np.asarray(doppler_hz) / cfg.CARRIER_HZ
    # The fixed z axis points opposite the velocity.
    mu_z = range_rate / (orbit_radius * omega)
    max_transverse = radius / orbit_radius * np.cos(cfg.MIN_ELEVATION_RAD)
    transverse_sq = np.minimum(mu_y**2 + mu_z**2, max_transverse**2)
    slant = orbit_radius * np.sqrt(1 - transverse_sq) - np.sqrt(radius**2 - orbit_radius**2 * transverse_sq)
    range_acceleration = (.5 * omega**2 * (orbit_radius**2 + radius**2 - slant**2) - range_rate**2) / slant
    return -cfg.CARRIER_HZ / C_LIGHT_M_S * range_acceleration


def effective_pilot(pilot, doppler_hz, *, doppler_rate_hz_s=0.):
    """Reference the shared channel to frame zero and rotate its later pilots."""
    time = frame_offsets(len(pilot))[:, None]
    cycles = phase_cycles(time, np.asarray(doppler_hz), np.asarray(doppler_rate_hz_s))
    delay = np.remainder(delay_samples_from_phase_cycles(cycles), cfg.N)
    shift = continuous_path_matrix(cfg.N, delay, 0., 1 / cfg.BANDWIDTH_HZ, 0, cfg.C1, cfg.C2)
    shifted_pilot = np.einsum('qkrn,qkn->qkr', shift, pilot)
    return np.exp(2j * np.pi * cycles)[..., None] * shifted_pilot
