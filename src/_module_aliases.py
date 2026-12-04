"""Lazy, identity-preserving aliases for imports recorded by frozen studies.

Current code uses canonical modules. These explicit aliases load the same module
object, so monkeypatches, class identities and checkpoint imports are consistent.
"""
from importlib import import_module
from importlib.abc import Loader, MetaPathFinder
from importlib.util import spec_from_loader
import sys


class _AliasLoader(Loader):
    def __init__(self, target):
        self.target = target

    def create_module(self, spec):
        return import_module(self.target)

    def exec_module(self, module):
        pass


class _Aliases(MetaPathFinder):
    def __init__(self):
        self.targets = {}

    def find_spec(self, fullname, path=None, target=None):
        canonical = self.targets.get(fullname)
        if canonical is not None:
            return spec_from_loader(fullname, _AliasLoader(canonical))
        return None


_finder = _Aliases()


def install(package, targets):
    if _finder not in sys.meta_path:
        sys.meta_path.insert(0, _finder)
    _finder.targets.update({package+'.'+old: new for old, new in targets.items()})
