"""Run paper experiments, verify frozen models, or draw saved results."""
import argparse
import sys

COMMANDS = ('channel_denoising', 'ablation', 'snr_comparison', 'pilot_frames',
    'user_count', 'activity_probability', 'cross_channel', 'runtime', 'probe_count', 'plot', 'assets')


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('command', choices=COMMANDS)
    parser.add_argument('arguments', nargs=argparse.REMAINDER)
    args = parser.parse_args(argv)
    if args.command == 'plot':
        from plotting.cli import main
        return main(args.arguments)
    if args.command == 'assets':
        from experiment.assets import main
        return main(args.arguments)
    if args.command in ('runtime', 'probe_count'):
        from experiment.timing import main
        return main(args.arguments, probes=args.command=='probe_count')
    if args.command == 'ablation':
        from experiment.ablation import main
        return main(args.arguments)
    if args.command == 'channel_denoising':
        from experiment.channel_denoising import main
        return main(args.arguments)
    from experiment.performance import main
    return main(args.command, args.arguments)
