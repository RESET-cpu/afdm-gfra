"""Collect local module dependencies; report code is recorded separately.

Factories and dynamically selected experiment modules are explicit roots. Imports
are followed at module granularity (including local imports), without importing
models or scanning unrelated packages. Dynamic data assets stay in the catalog.
"""
import ast
from importlib.util import resolve_name
from pathlib import Path

from workspace import ROOT, SOURCE, CONFIGS


def local_dependencies(roots, *, include_reporting=False):
    pending = [Path(p).resolve() for p in roots]
    files = set()

    def add_module(name):
        parts = name.split('.')
        for end in range(1, len(parts)+1):
            package = SOURCE.joinpath(*parts[:end])/'__init__.py'
            if package.is_file():
                pending.append(package.resolve())
        module = SOURCE.joinpath(*parts).with_suffix('.py')
        if module.is_file():
            pending.append(module.resolve())

    while pending:
        path = pending.pop()
        if path in files:
            continue
        if path.is_relative_to(SOURCE/'training'):
            continue
        if not include_reporting and (path.is_relative_to(SOURCE/'plotting')
                                      or path == SOURCE/'experiment/reporting.py'):
            continue
        files.add(path)
        if path.suffix != '.py':
            continue
        if path.is_relative_to(SOURCE):
            relative = path.relative_to(SOURCE).with_suffix('')
            package = '.'.join(relative.parts[:-1])
        else:
            package = ''
        for node in ast.walk(ast.parse(path.read_text(encoding='utf-8-sig'))):
            if isinstance(node, ast.Import):
                for item in node.names:
                    add_module(item.name)
            elif isinstance(node, ast.ImportFrom):
                base = node.module or ''
                if node.level:
                    if not package:
                        continue
                    base = resolve_name('.'*node.level+base, package)
                if base:
                    add_module(base)
                    for item in node.names:
                        if item.name != '*':
                            add_module(base+'.'+item.name)
            # Literal runtime configuration reads are dependencies as well.
            elif (isinstance(node, ast.BinOp) and isinstance(node.op, ast.Div)
                  and isinstance(node.left, ast.Name)
                  and node.left.id in ('ROOT','CONFIGS')
                  and isinstance(node.right, ast.Constant) and isinstance(node.right.value,str)):
                asset = (ROOT if node.left.id == 'ROOT' else CONFIGS)/node.right.value
                if asset.suffix == '.json' and asset.is_file():
                    files.add(asset.resolve())
    return files
