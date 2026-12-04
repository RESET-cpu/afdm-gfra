"""Explicit access to archived study protocols; importing starts no computation."""
import argparse
from importlib import import_module
import sys

STUDIES = {
    'density-ratio-sweep': 'legacy:density_ratio_ablation',
    'runtime-sweep': 'legacy:runtime_comparison',
    'white-followup': 'white_followup.run',
    'convergence': 'convergence.run',
    'figure-extension': 'figure_extension.batch',
    'figure-extension-windows': 'figure_extension.windows_resume_v3',
    'nmse-followup': 'nmse_followup.run',
    'activity-ablation': 'activity_training_ablation.run',
    'activity-runtime': 'activity_training_performance.run',
}


def main(argv=None):
    tokens = list(sys.argv[1:] if argv is None else argv)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('study', nargs='?', choices=tuple(STUDIES))
    parser.add_argument('--list', action='store_true', help='List retained study entry points')
    args = parser.parse_args(tokens[:1] if tokens and tokens[0] in STUDIES else tokens)
    if args.list or args.study is None:
        print('\n'.join(STUDIES))
        return 0
    if STUDIES[args.study].startswith('legacy:'):
        from experiment.definitions import get
        return get(STUDIES[args.study].split(':', 1)[1]).main(tokens[1:])
    module = import_module('experiment.studies.' + STUDIES[args.study])
    # Original batch parsers consume sys.argv; preserve them without rewriting
    # their source, parameters, saved plans, or resume logic.
    previous = sys.argv
    try:
        sys.argv = [module.__file__, *tokens[1:]]
        return module.main()
    finally:
        sys.argv = previous
