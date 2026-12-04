"""Compatibility import names for retained studies; use the canonical modules."""
from _module_aliases import install
__path__ = []
install(__name__, {'ablation': 'plotting.ablation', 'experiments': 'plotting.curves', 'factor': 'plotting.factor', 'receiver': 'plotting.receiver', 'system': 'plotting.system', 'vector': 'plotting.vector'})
