"""Initialize and update the common cross-frame phase of each user."""

import numpy as np

from channel.atoms import sampling_grid
from channel.config import FRAME_DURATION_S
from channel.phase import phase_operator, wrap
from receiver.frontend.phase_estimation import coarse_scores
from receiver.gp_mp import initialization


def capture_phase(inputs, controls):
    """Screen fixed physical atoms and rank their phase slopes by marginal likelihood."""
    pilot = inputs.pilot
    if len(pilot) == 1:
        return np.zeros(pilot.shape[1])

    received = inputs.observation.transpose(0, 2, 1)
    y = received.reshape(-1, received.shape[-1])
    templates, _, _ = sampling_grid(controls.screening_doppler_step)
    frames = np.arange(len(pilot))
    grid = 2 * np.pi * np.arange(controls.phase_bins) / controls.phase_bins
    proposals, priorities = [], []
    for user_pilot in pilot.transpose(1, 0, 2):
        sensed = np.einsum("qn,grn->gqr", user_pilot, templates)
        scores = coarse_scores(sensed, received, len(grid), controls.batched_correlations)
        priorities.append(scores.max())
        atoms, slopes = [], []
        for _ in range(controls.candidates):
            template, index = np.unravel_index(np.argmax(scores), scores.shape)
            slope = grid[index]
            atoms.append((np.exp(1j * slope * frames[:, None]) * sensed[template]).ravel())
            slopes.append(slope)
            scores[:, (index + np.arange(-2, 3)) % len(grid)] = -np.inf
        proposals.append((np.column_stack(atoms), slopes))

    order = np.argsort(-np.asarray(priorities), kind="stable")
    design = np.zeros((len(y), len(proposals)), complex)
    powers = np.zeros(len(proposals))
    slopes = np.zeros(len(proposals))
    for user in order:
        inverse, _ = initialization.inverse_covariance(design, powers, inputs.noise_variance)
        atoms, angles = proposals[user]
        precision = np.sum(atoms.conj() * (inverse @ atoms), axis=0).real
        correlation = np.sum(abs(atoms.conj().T @ (inverse @ y)) ** 2, axis=1)
        best = np.argmax(correlation / precision)
        powers[user] = initialization.optimum_power(precision[best], correlation[best], y.shape[1])
        design[:, user], slopes[user] = atoms[:, best], angles[best]
    return wrap(slopes)


class PhaseRefinement:
    """Coordinate updates of slopes with the GP-MP posterior held fixed."""

    def __init__(self, pilot, slopes, *, max_sweeps, decision_threshold, observer=None):
        self.pilot = pilot
        self.slopes = slopes.copy()
        self.max_sweeps = max_sweeps
        self.decision_threshold = decision_threshold
        self.observer = observer
        self.sweeps = []
        self.frames = np.arange(len(pilot))
        self.steps = np.linspace(-np.pi / 4, np.pi / 4, 65) / max(len(pilot) - 1, 1)
        self.rotations = np.exp(1j * self.steps[:, None] * self.frames)
        self.channel_rotation = np.ones(len(slopes), complex)

    def ready(self, iteration, stable, ordinary_stop, site_accepted, window):
        if len(self.frames) == 1 or len(self.sweeps) >= self.max_sweeps or not site_accepted:
            return False
        last = self.sweeps[-1]["iteration"] if self.sweeps else 0
        return stable >= window and (iteration - last >= window or ordinary_stop)

    def update(self, iteration, y, state, drift):
        users = np.flatnonzero(state.activity >= self.decision_threshold)
        users = users[np.argsort(-state.activity[users], kind="stable")]
        predicted = np.einsum("qkn,kmrn->kqmr", self.pilot, state.mean)
        if drift is not None:
            times = self.frames * FRAME_DURATION_S
            predicted += times[None, :, None, None] * np.einsum("qkn,kmrn->kqmr", self.pilot, drift)
        predicted *= np.exp(1j * self.slopes[:, None, None, None] * self.frames[:, None, None])
        residual = y - predicted.sum(axis=0)
        before = float(np.vdot(residual, residual).real)
        moves = []
        self.channel_rotation.fill(1.)
        for user in users:
            without = residual + predicted[user]
            correlations = np.einsum("qmr,qmr->q", without.conj(), predicted[user])
            coherent = self.rotations @ correlations
            scores = abs(coherent)
            best = int(np.argmax(scores))
            if scores[best] <= scores[len(scores) // 2] + 1e-12 * before:
                continue
            gain = coherent[best].conj() / scores[best]
            self.channel_rotation[user] = gain
            change = float(self.steps[best])
            self.slopes[user] = wrap(self.slopes[user] + change)
            residual = without - gain * self.rotations[best, :, None, None] * predicted[user]
            moves.append(dict(user=int(user), slope_change_rad=change,
                              channel_phase_change_rad=float(np.angle(gain))))
        record = dict(iteration=iteration, eligible_users=users.tolist(), moves=moves,
                      residual_energy_before=before, residual_energy_after=float(np.vdot(residual, residual).real))
        self.sweeps.append(record)
        if self.observer is not None:
            self.observer(record)
        return bool(moves)

    def operator(self):
        return phase_operator(self.pilot, self.slopes)
