"""Compatibility namespace; retained research workflows live in archive/."""
from importlib.util import module_from_spec, spec_from_file_location
from workspace import ROOT

_archive = ROOT / 'archive/experiment'
__path__.append(str(_archive / 'studies'))
_spec = spec_from_file_location('_afdm_research_compat', _archive / 'compat.py')
_compat = module_from_spec(_spec)
_spec.loader.exec_module(_compat)
_compat.install()
