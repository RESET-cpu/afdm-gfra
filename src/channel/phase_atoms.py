"""Luo physical atoms with their cross-frame phase."""
import numpy as np
from channel import config as cfg
from channel.atoms import path_atom
from channel.motion import delay_samples_from_phase_cycles, frame_offsets, phase_cycles


def sensed_atoms(pilot, user, positions, *, motion=False, doppler_rate=0.):
    delay, frequency = np.asarray(positions, dtype=float).reshape(-1, 2).T
    time = frame_offsets(len(pilot))
    cycles = phase_cycles(time, cfg.DELTA_F_HZ * frequency[:, None], doppler_rate)
    if motion:
        drift = delay_samples_from_phase_cycles(cycles)
        h = path_atom(delay[:, None] + drift, frequency[:, None])
        values = np.einsum('qn,gqrn->gqr', pilot[:, user], h, optimize=False)
    else:
        h = path_atom(delay, frequency)
        values = np.einsum('qn,grn->gqr', pilot[:, user], h, optimize=False)
    phase = np.exp(2j * np.pi * cycles)
    return (phase[..., None] * values).reshape(len(delay), len(pilot) * cfg.N)


def sensed_atom(pilot, user, position, derivatives=False, *, second_derivatives=False,
                motion=False, doppler_rate=0.):
    delay, frequency = position
    time = frame_offsets(len(pilot))[:, None]
    rate = 2j * np.pi * cfg.DELTA_F_HZ * time
    cycles = phase_cycles(time, cfg.DELTA_F_HZ * frequency, doppler_rate)
    phase = np.exp(2j * np.pi * cycles)
    delay_slope = 0.
    if motion:
        delay_slope = delay_samples_from_phase_cycles(cfg.DELTA_F_HZ * time)
        delay = delay + delay_samples_from_phase_cycles(cycles[:, 0])

    def sense(h):
        contraction = 'qn,qrn->qr' if motion else 'qn,rn->qr'
        return np.einsum(contraction, pilot[:, user], h, optimize=False)

    if not derivatives:
        return (phase * sense(path_atom(delay, frequency))).ravel()
    h, first, second = path_atom(delay, frequency, True, second_derivatives=second_derivatives)
    value = sense(h)
    hd, hf = (sense(item) for item in np.moveaxis(first, -3, 0))
    hf += delay_slope * hd
    gradient = (phase * np.stack((hd, hf + rate * value))).reshape(2, -1)
    hessian = None
    if second is not None:
        hdd, hdf, hff = (sense(item) for item in np.moveaxis(second, -3, 0))
        hff = hff + 2 * delay_slope * hdf + delay_slope**2 * hdd
        hdf += delay_slope * hdd
        hessian = (phase * np.stack((hdd, hdf + rate * hd, hff + 2 * rate * hf + rate**2 * value))).reshape(3, -1)
    return (phase * value).ravel(), gradient, hessian
