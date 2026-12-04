"""Compatibility import names for retained studies; use the canonical modules."""
from _module_aliases import install
__path__ = []
install(__name__, {'denoiser': 'receiver.baseline.stmp_ablation.denoiser', 'receiver': 'receiver.baseline.stmp_ablation.receiver'})
