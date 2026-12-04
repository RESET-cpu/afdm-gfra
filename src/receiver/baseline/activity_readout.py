"""User-adopted historical baseline activity readout; never fits or runs receivers."""
from pathlib import Path
import hashlib
import json
import numpy as np

from workspace import CONFIGS
POLICY_SHA = '6962b3f99e72532b1962a69dc2a0fabb933da4b59fd280c2e0b900211f89b4bb'
METHODS = ['offgrid_sbl', 'gnn', 'gamp', 'somp']


def load_policy():
    path = CONFIGS / 'activity_policy.json'
    assert hashlib.sha256(path.read_bytes()).hexdigest() == POLICY_SHA, 'Adopted policy changed'
    policy = json.loads(path.read_text(encoding='utf-8-sig'))
    assert set(policy['methods']) == set(METHODS)
    return policy


def threshold(method, estimated_snr_db=None, *, policy=None):
    policy = load_policy() if policy is None else policy
    entry = policy['methods'][method]
    if entry['policy'] == 'fixed':
        return float(entry['threshold']), None
    assert entry['policy'] == 'estimated_snr_binned'
    values = np.asarray(estimated_snr_db, dtype=np.float64)
    assert np.isfinite(values).all(), 'Receiver-estimated SNR is required'
    nodes = np.asarray(entry['snr_nodes_db'], dtype=np.float64)
    index = np.searchsorted((nodes[:-1] + nodes[1:]) / 2, values, side='left')
    return np.asarray(entry['thresholds'])[index], index


def decide(score, energy, eta):
    score, energy = np.asarray(score, np.float64), np.asarray(energy, np.float64)
    assert score.shape == energy.shape and score.ndim >= 1 and score.size
    assert np.isfinite(score).all() and np.isfinite(energy).all() and np.isfinite(eta).all()
    assert (energy >= 0).all() and (score >= 0).all() and (score <= 1 + 1e-12).all()
    eta = np.asarray(eta, dtype=np.float64)
    if eta.ndim == score.ndim - 1 and eta.ndim:
        eta = eta[..., None]
    return (score >= eta) & (energy.max(axis=-1, keepdims=True) > 0)


def estimated_snr(power, noise_variance):
    """Same observation-power / method-estimated-noise formula as historical calibration."""
    assert np.isfinite(power) and power >= 0 and np.isfinite(noise_variance) and noise_variance > 0
    return float(10 * np.log10(max(power / noise_variance - 1, 1e-12)))
