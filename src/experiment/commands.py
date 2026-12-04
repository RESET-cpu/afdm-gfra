"""Public entry points for evaluation, plotting, training and retained studies."""
import sys


def main(argv=None):
    try:
        return dispatch(argv)
    except FileNotFoundError as error:
        print(f'Missing resource: {error.filename or error}. '
              'Run "python run_experiments.py assets --scope gp-mp" for the required files; '
              'see REPRODUCING.md for installation and asset preparation.', file=sys.stderr)
        return 2


def dispatch(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    if argv and argv[0] == 'paper':
        from experiment.paper import main as paper
        return paper(argv[1:])
    if argv and argv[0] == 'demo':
        from experiment.demo import main as demo
        return demo(argv[1:])
    if argv and argv[0] == 'assets':
        from experiment.assets import main as assets
        return assets(argv[1:])
    if argv and argv[0] == 'train':
        from training.cli import main as train
        return train(argv[1:])
    if argv and argv[0] == 'history':
        from experiment.history import main as history
        return history(argv[1:])
    if argv in (['-h'], ['--help']):
        print('Additional commands:')
        print('  paper list / check         Current GitHub manuscript experiments and source hashes')
        print('  paper render --help        Render adopted data into a new directory')
        print('  demo --output <directory>  One synthetic CPU example; no weights')
        print('  assets --scope gp-mp       Inspect required assets; no downloads or inference')
        print('  train --help               Explicit GP-MP, STMP and GNN training commands')
        print('  plot --list / --check       Read saved figures or compare temporary renders')
        print('  history --list             Retained research protocols in archive/')
        print()
    if argv and argv[0] == 'white_followup':
        from experiment.history import main as history
        return history(['white-followup', *argv[1:]])
    if argv and argv[0] == 'convergence':
        from experiment.history import main as history
        return history(['convergence', *argv[1:]])
    if argv and argv[0] == 'plot':
        from plotting.render_paper import main as plot
        return plot(argv[1:])
    from experiment.cli import main as experiment
    return experiment(argv)
