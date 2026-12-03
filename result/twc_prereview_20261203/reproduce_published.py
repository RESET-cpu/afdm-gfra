"""Explicit opt-in rerun into a NEW directory; never overwrite published results."""
import argparse
import sys
from pathlib import Path


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', required=True, help='New, nonexistent output directory')
    args = parser.parse_args()
    output = Path(args.output).resolve()
    if output.exists():
        parser.error('Output already exists; choose a new directory.')
    import run_common_stopping as common
    run = common.normal.run
    run.OUT = output
    run.TASKS = [(m,16) for m in run.A_METHODS]
    run.TASKS += [(m,16) for m in run.B_METHODS if m not in run.A_METHODS]
    run.TASKS += [('GP_L2',16),('GP_L4',16)]
    output.mkdir(parents=True)
    sys.argv = [sys.argv[0]]
    run.main()


if __name__ == '__main__':
    main()
