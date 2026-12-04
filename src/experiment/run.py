"""Run the numbered paper experiments, check models or plot saved results."""

import argparse
import sys
from copy import deepcopy
from dataclasses import replace
from pathlib import Path
from importlib import import_module

EXPERIMENTS = {
    'channel_denoising': '01_channel_denoising_performance',
    'ablation': '02_convergence_and_component_analysis',
    'runtime': '03_complexity_and_runtime_comparison',
    'probe_count': '03_complexity_and_runtime_comparison',
    'snr_comparison': '04_jadce_performance',
    'pilot_frames': '04_jadce_performance',
    'user_count': '04_jadce_performance',
    'activity_probability': '04_jadce_performance',
    'cross_channel': '05_comparison_across_channel_profiles',
}
JADCE = ('snr_comparison', 'pilot_frames', 'user_count', 'activity_probability')
COMMANDS = (*EXPERIMENTS, 'plot', 'assets', 'train')


def experiment_module(name):
    return import_module(f'.{EXPERIMENTS[name]}', 'experiment')


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('command', choices=COMMANDS)
    parser.add_argument('arguments', nargs=argparse.REMAINDER)
    args = parser.parse_args(argv)
    if args.command == 'plot':
        from plot.paper import main as plot

        return plot(args.arguments)
    if args.command == 'assets':
        from experiment.report import assets

        return assets(args.arguments)
    if args.command == 'train':
        from train.cli import main as train

        return train(args.arguments)
    section = experiment_module(args.command)
    if args.command in ('runtime', 'probe_count'):
        return section.main(args.arguments, probes=args.command == 'probe_count')
    if args.command in JADCE:
        return section.main(args.command, args.arguments)
    return section.main(args.arguments)


def build_for_sweep(timing, method, configuration, parameters, device):
    model = timing.build(method, device)
    if method.startswith('GP') or method == 'STMP':
        key = 'GP' if method.startswith('GP') else 'STMP'
        controls = deepcopy(configuration['controls'][key])
        if key == 'GP' and configuration.get('gp_damping_by_load'):
            controls['damping'] = (
                0.2
                if parameters['users'] == 100
                else 0.3 if parameters['users'] == 80 or parameters['frames'] == 8 else 0.4
            )
        if key == 'STMP' and 'stmp_controls_by_users' in configuration:
            controls = deepcopy(configuration['stmp_controls_by_users'][str(parameters['users'])])
        base = model.base if method == 'STMP' else model
        base.controls = replace(base.controls, **controls)
        base.configuration['ep'] = controls
    return model


def sweep(name, argv=None):
    from numpy import isfinite, linalg
    from threadpoolctl import threadpool_limits

    from experiment import protocol
    from experiment.report import summarize
    from fileio import read_json, write_json
    from workspace import CONFIGS

    timing = experiment_module('runtime')
    settings = read_json(CONFIGS / 'experiments' / f'{name}.json')
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--scenes', type=int, default=settings['scenes'])
    parser.add_argument('--methods', nargs='+', choices=settings['methods'])
    parser.add_argument('--device', choices=['cpu', 'cuda'], default='cuda')
    args = parser.parse_args(argv)
    if not 1 <= args.scenes <= 1000:
        parser.error('Select 1..1000 paired scenes')
    methods = args.methods or settings['methods']
    out = protocol.prepare(
        args.output,
        dict(
            settings, scenes=args.scenes, methods=methods, environment=protocol.backend(args.device)
        ),
    )
    summary = dict(
        experiment=name,
        methods=methods,
        scenes=args.scenes,
        rows=[],
        metric_scope='Full paired panel; null if any scene fails. Successful-return metrics and failure IDs are separate.',
    )
    with threadpool_limits(limits=2):
        for index, parameters in enumerate(settings['conditions']):
            for method in methods:
                path = out / f'{method}_{index:02d}.jsonl'
                records = protocol.rows(path)
                done = {r['scene'] for r in records}
                if len(done) != len(records):
                    raise ValueError('Duplicate scene records')
                device = args.device if method.startswith('GP') or method == 'STMP' else 'cpu'
                model = build_for_sweep(timing, method, settings, parameters, device)
                for scene in range(args.scenes):
                    if scene in done:
                        continue
                    public, raw, truth, hashes = protocol.profile_case(scene, parameters)
                    row = dict(
                        scene=scene, method=method, parameters=parameters, input_hashes=hashes
                    )
                    try:
                        arrays, record, seconds = timing.execute(
                            model,
                            'offgrid7' if method == 'offgrid_sbl' else method,
                            public,
                            raw,
                            device,
                        )
                        if not all(isfinite(v).all() for v in arrays.values()):
                            raise FloatingPointError('Nonfinite receiver output')
                        metrics = protocol.score_arrays(arrays, truth)
                        if not all(isfinite(metrics[k]) for k in ('full_error', 'signal_energy')):
                            raise FloatingPointError('Nonfinite error or signal energy')
                        row.update(
                            status='COMPLETE',
                            metrics=metrics,
                            seconds=seconds,
                            iterations=record['iterations'],
                            stopping_reason=record['stopping_reason'],
                        )
                    except (FloatingPointError, linalg.LinAlgError, OverflowError) as exc:
                        row.update(status='FAILED', error=repr(exc))
                    protocol.append(path, row)
                    records.append(row)
                    print(
                        f'{name} {index} {method}: {scene+1}/{args.scenes} {row["status"]}',
                        flush=True,
                    )
                summary['rows'].append(summarize(records, method, parameters, index))
                write_json(out / 'SUMMARY.json', summary)
                del model
    return 0
