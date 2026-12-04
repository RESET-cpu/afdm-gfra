"""Compatibility import names for retained studies; use the canonical modules."""
from _module_aliases import install
from workspace import ROOT
from experiment.definitions import NAMES, ARCHIVED_NAMES, get
__path__ = [str(ROOT/'archive/paper_code_20261204/experiments')]
install(__name__, {'activity_probability': 'experiment.activity_probability', 'channel_denoising': 'experiment.channel_denoising', 'cross_channel': 'experiment.cross_channel', 'pilot_frames': 'experiment.pilot_frames', 'snr_comparison': 'experiment.snr_comparison', 'user_count': 'experiment.user_count'})
