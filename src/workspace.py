"""Repository paths for the published paper implementation."""

from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SOURCE = ROOT / 'src'
CONFIGS = SOURCE / 'configs'
RESULT = ROOT / 'results'


def repository_path(value):
    path = Path(value)
    if path.is_absolute():
        return path
    if path.parts and path.parts[0] == 'result':
        return RESULT.joinpath(*path.parts[1:])
    return ROOT / path


def physical_source_files():
    return sorted(
        path
        for name in ('scenario', 'waveform', 'channel', 'receiver/frontend')
        for path in (SOURCE / name).rglob('*.py')
    )
