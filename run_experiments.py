"""Entry point for the paper experiments and figures."""
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent / 'src'))
from experiment.run import main

if __name__ == '__main__':
    raise SystemExit(main())
