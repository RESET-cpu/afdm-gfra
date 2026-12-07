"""Entry point for the standalone Luo implementation."""

import os
import sys
from pathlib import Path


def main():
    root = Path(__file__).resolve().parent
    os.chdir(root)
    sys.path.insert(0, str(root / "src"))
    from experiment.cli import main as dispatch

    return dispatch()


if __name__ == "__main__":
    raise SystemExit(main())
