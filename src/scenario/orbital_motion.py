"""Independent point-sampled channel with a circular orbit during the burst."""
from dataclasses import replace

import numpy as np

from channel import config as cfg
from channel.core.upa import steering_vector_operator
from channel.phase import wrap
from channel.path_doppler import offsets as path_offsets
from channel.unknown_phase import UnknownPhaseInput
from scenario.geometry import C_LIGHT_M_S
from scenario.geometry_consistent import draw_scene
from scenario.generate import standardized_noise
from scenario.unknown_phase import generate_case as generate_static
from waveform.afdm.path_operator_multicycle_full import daft_matrix


def _orbit(position, velocity, time):
    angular_speed = np.linalg.norm(velocity) / np.linalg.norm(position)
    angle = angular_speed * np.asarray(time)[..., None]
    location = np.cos(angle) * position + np.sin(angle) * velocity / angular_speed
    tangent = np.cos(angle) * velocity - angular_speed * np.sin(angle) * position
    return location, tangent, -angular_speed**2 * location


def _reference_doppler(geometry):
    location, velocity, acceleration = _orbit(
        geometry.satellite, geometry.velocity, cfg.N_CPP / cfg.BANDWIDTH_HZ
    )
    relative = location - geometry.ground
    distance = np.linalg.norm(relative, axis=-1)
    rate = relative @ velocity / distance
    acceleration_in_range = (np.dot(velocity, velocity) + relative @ acceleration - rate**2) / distance
    factor = -cfg.CARRIER_HZ / C_LIGHT_M_S
    return factor * rate, factor * acceleration_in_range


def sample_burst(pilot, scene, geometry):
    """Sample delayed finite frames before the DAFT, with exact carrier phase."""
    frames, users, n = pilot.shape
    array = cfg.upa4x4()
    index = np.arange(n)
    period = n + cfg.N_CPP
    clock = period * np.arange(frames)[:, None] + cfg.N_CPP + index
    local_phase = np.exp(2j * np.pi * path_offsets()[:, None, None] * clock / cfg.BANDWIDTH_HZ)
    location, _, _ = _orbit(geometry.satellite, geometry.velocity, clock / cfg.BANDWIDTH_HZ)
    daft = daft_matrix(n, cfg.C1, cfg.C2)
    spectrum_basis = np.fft.fft(daft.conj().T, axis=0) / n
    clean = np.zeros((frames, array.M, n), complex)
    first_channel = np.zeros((users, array.M, n, n), complex)
    boundary_samples = 0
    for user in np.flatnonzero(scene.activity):
        ground = geometry.ground[user]
        distance_change = np.linalg.norm(location - ground, axis=-1) - np.linalg.norm(geometry.satellite - ground)
        delay_change = distance_change / C_LIGHT_M_S
        phase = np.exp(-2j * np.pi * cfg.CARRIER_HZ * delay_change)
        spectra = pilot[:, user] @ spectrum_basis.T
        for path in scene.paths_of(user):
            path_phase = phase * local_phase[path.path_id]
            delayed_clock = clock - cfg.BANDWIDTH_HZ * (path.delay_s + delay_change)
            source_frame = np.floor(delayed_clock / period).astype(int)
            boundary_samples += int(np.count_nonzero(source_frame != np.arange(frames)[:, None]))
            local = delayed_clock - (period * source_frame + cfg.N_CPP)
            harmonics = np.exp(2j * np.pi * local[..., None] * index / n)
            valid = (source_frame >= 0) & (source_frame < frames)
            source = spectra[np.clip(source_frame, 0, frames - 1)]
            sampled = np.sum(harmonics * source, axis=-1) * valid
            daft_sampled = (sampled * path_phase) @ daft.T
            spatial = path.gain * steering_vector_operator(array, path.mu_z, path.mu_y)
            clean += daft_sampled[:, None, :] * spatial[None, :, None]
            first = daft @ ((path_phase[0] * (source_frame[0] == 0))[:, None] * (harmonics[0] @ spectrum_basis))
            first_channel[user] += spatial[:, None, None] * first[None]
    return clean, first_channel, boundary_samples


def generate_case(seed, snr_db, scale, *, frames=16, users=40, activity_probability=.1):
    """Pair with the static TDL-D case, targeting the actual first-frame channel."""
    public, truth, static = generate_static(seed, snr_db, scale, frames=frames,
                                           users=users, activity_probability=activity_probability)
    scene, geometry = draw_scene(seed, n_users=users, activity_probability=activity_probability)
    scene = replace(scene, activity=truth['activity'])
    clean, channel, crossing = sample_burst(public['pilot'], scene, geometry)
    power = float(np.mean(abs(clean)**2))
    noise = power * 10**(-float(snr_db) / 10)
    epsilon = standardized_noise(seed, frames, cfg.M)
    inputs = UnknownPhaseInput(clean + np.sqrt(noise) * epsilon, public['pilot'], noise, public['activity_prior'])
    doppler, doppler_rate = _reference_doppler(geometry)
    frame_times = np.arange(frames) * cfg.FRAME_DURATION_S
    position, _, _ = _orbit(geometry.satellite, geometry.velocity, frame_times + cfg.N_CPP / cfg.BANDWIDTH_HZ)
    ranges = np.linalg.norm(position[:, None, :] - geometry.ground[None, :, :], axis=-1)
    bulk_cycles = -cfg.CARRIER_HZ / C_LIGHT_M_S * (ranges - ranges[:1])
    local_cycles = frame_times[:, None, None] * path_offsets()[None, None, :]
    path_phase = np.exp(2j * np.pi * (bulk_cycles[..., None] + local_cycles))
    truth = dict(truth, channel=channel, clean=clean, doppler_hz=doppler, doppler_rate_hz_s=doppler_rate,
                 phase_slopes=wrap(2 * np.pi * doppler * cfg.FRAME_DURATION_S),
                 path_phase=path_phase)
    metadata = dict(static, generator_version='luo_orbit_path_doppler_v1', noise_variance=noise,
                    physical_clean_power=power, samples_crossing_frame_boundaries=crossing,
                    motion_scope='Circular orbit, fixed block timing reference, gains and UPA steering',
                    channel_target='Actual first-frame channel')
    return inputs, truth, metadata
