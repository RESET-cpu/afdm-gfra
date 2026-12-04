"""Explicit experiment registry; condition definitions live next to this file."""
from importlib import import_module

NAMES = ('activity_probability', 'channel_denoising', 'cross_channel', 'pilot_frames', 'snr_comparison', 'user_count')
ARCHIVED_NAMES = ('density_ratio_ablation', 'runtime_comparison')


def get(name):
    if name in NAMES:
        return import_module('.'+name, 'experiment')
    if name in ARCHIVED_NAMES:
        return import_module('.'+name, 'experiment.experiments')
    raise ValueError('Unknown experiment: '+name)
