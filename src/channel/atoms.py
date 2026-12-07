"""Luo path atoms for the known-phase off-grid dictionary."""
from functools import lru_cache
import numpy as np
from channel import config as physical
from waveform.afdm.continuous import continuous_path_matrix

# Keep the published dictionary resolution and refinement budget.
ORDER = int(round(2 * physical.N * physical.C1))
MAX_FREQUENCY = physical.NU_MAX_HZ / physical.DELTA_F_HZ


def path_atom(delay, frequency, derivatives=False, *, second_derivatives=True):
    """Use delay in samples and Doppler in subcarrier spacings."""
    n = physical.N
    hz = physical.DELTA_F_HZ
    order = 2 if derivatives and second_derivatives else int(derivatives)
    response = continuous_path_matrix(
        n, np.remainder(delay, n), hz * np.asarray(frequency), 1 / physical.BANDWIDTH_HZ,
        0, physical.C1, physical.C2, derivative_order=order,
    )
    if not derivatives:
        return response
    h, first, second = response
    first = first * np.array([1., hz])[:, None, None]
    if second is not None:
        second = second * np.array([1., hz, hz**2])[:, None, None]
    return h, first, second


def delay_bounds(delay):
    cell = min(int(np.floor(delay*ORDER)), physical.N*ORDER-1)
    return np.array([cell/ORDER, (cell+1)/ORDER])


@lru_cache(maxsize=4)
def sampling_grid(doppler_step=.5):
    if not np.isfinite(doppler_step) or doppler_step <= 0:
        raise ValueError("positive Doppler grid step required")
    delays = (np.arange(physical.N*ORDER)+.5)/ORDER
    frequencies = np.linspace(-MAX_FREQUENCY, MAX_FREQUENCY,
                               int(np.ceil(2*MAX_FREQUENCY/doppler_step))+1)
    coordinates = np.array([(d,v) for d in delays for v in frequencies])
    atoms = path_atom(coordinates[:, 0], coordinates[:, 1])
    atoms.setflags(write=False); coordinates.setflags(write=False)
    return atoms, coordinates, float(frequencies[1]-frequencies[0])


def stack_observation(observation):
    y = np.asarray(observation, complex)
    return np.ascontiguousarray(y.transpose(0,2,1).reshape(-1,y.shape[1]))


def sensed_atom(operator, user, position, derivatives=False):
    def sense(h):
        return np.einsum("qn,rn->qr", operator[:,user], h, optimize=False).reshape(-1)
    if not derivatives:
        return sense(path_atom(*position))
    h, first, second = path_atom(*position, derivatives=True)
    return sense(h), np.stack([sense(h) for h in first]), np.stack([sense(h) for h in second])


def coarse_dictionary(operator, doppler_step=.5):
    atoms, coordinates, spacing = sampling_grid(doppler_step)
    # [observation, user*grid]. Shared by detection and SBL screening.
    raw = np.einsum("qkn,grn->qrkg", operator, atoms, optimize=True).reshape(
        operator.shape[0]*physical.N, -1)
    norms = np.linalg.norm(raw,axis=0)
    if np.any(norms <= 0):
        raise ValueError("nonzero public dictionary columns required")
    return np.ascontiguousarray(raw/norms), norms, coordinates, spacing


def reconstruct(users, antennas, user_ids, positions, gains):
    h = np.zeros((users,antennas,physical.N,physical.N),complex)
    for user, position, gain in zip(user_ids,positions,gains):
        h[user] += gain[:,None,None]*path_atom(*position)[None]
    return h


def activity_score(channel):
    energy = np.sum(abs(channel)**2,axis=(1,2,3))
    peak = float(energy.max(initial=0.))
    return energy/peak if peak > 0 else np.zeros_like(energy), energy
