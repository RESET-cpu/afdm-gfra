"""Compatibility import names for retained studies; use the canonical modules."""
from _module_aliases import install
__path__ = []
install(__name__, {'cli': 'experiment.paper', 'render': 'plotting.paper'})
