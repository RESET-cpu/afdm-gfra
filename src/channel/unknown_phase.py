"""Public inputs and AFDM atoms for estimating unknown cross-frame phase.

The input exposes the original pilot. The within-frame atom and cross-frame
phase share one physical Doppler per user. Constant phase belongs to the path
gain. Promoted from experiments/unknown_phase_20261015/model.py; source and
formula references are recorded in docs/TERMINOLOGY.md.
"""
from dataclasses import dataclass

import numpy as np

from channel import config as cfg
from channel.observation import ReceiverInput
from channel.phase import phase_operator
from channel.phase_atoms import sensed_atom as physical_sensed_atom

FRAME_DURATION_S = cfg.FRAME_DURATION_S


@dataclass(frozen=True)
class UnknownPhaseInput:
    observation: np.ndarray
    pilot: np.ndarray
    noise_variance: float
    activity_prior: float

    def __post_init__(self):
        # Reuse dimension/finiteness checks only; pilot is not a known operator.
        ReceiverInput(self.observation, self.pilot, self.noise_variance, self.activity_prior)

    def arguments(self):
        return dict(observation=self.observation, pilot=self.pilot,
                    noise_variance=float(self.noise_variance), activity_prior=float(self.activity_prior))

    def at_estimated_phase(self, slopes):
        """Build the conditional linear problem from caller-supplied estimates."""
        return ReceiverInput(self.observation, phase_operator(self.pilot, slopes),
                             self.noise_variance, self.activity_prior)


def load_input(path):
    with np.load(path, allow_pickle=False) as saved:
        if set(saved.files) != set(UnknownPhaseInput.__dataclass_fields__):
            raise ValueError('Unknown-phase input requires observation, pilot, noise_variance, activity_prior')
        return UnknownPhaseInput(saved['observation'], saved['pilot'],
                                 float(saved['noise_variance']), float(saved['activity_prior']))



def sensed_atom(pilot, user, position, derivatives=False):
    """An atom across frames, with both derivative orders when requested."""
    p = np.asarray(pilot, dtype=np.complex128)
    if p.ndim != 3 or p.shape[-1] != cfg.N or not 0 <= user < p.shape[1] or not np.isfinite(p).all():
        raise ValueError('Finite pilot[frame,user,input] and valid user required')
    return physical_sensed_atom(p, user, position, derivatives, second_derivatives=True)

