"""Paired receiver sweeps used in Figs. 6--10."""
import argparse
from copy import deepcopy
from dataclasses import replace
from pathlib import Path

import numpy as np
from threadpoolctl import threadpool_limits

from channel.phase import phase_operator
from channel.observation import ReceiverInput, array_sha256
from scenario.catalog import BASE_SEED
from scenario.profiles import generate_profile_case
from experiment.observations import observation
from experiment.metrics import score_arrays
from experiment import protocol, timing
from workspace import CONFIGS
from fileio import read_json, write_json

NAMES = ('snr_comparison', 'pilot_frames', 'user_count', 'activity_probability', 'cross_channel')


def case(scene, parameters):
    gp, _ = protocol.configurations()
    raw, truth, _ = observation(BASE_SEED + scene, parameters, gp['scale'],
                                generator=generate_profile_case)
    public = ReceiverInput(raw.observation, phase_operator(raw.pilot, truth['phase_slopes']),
                           1., raw.activity_prior)
    hashes = {k: array_sha256(v) for k, v in dict(observation=raw.observation,
        operator=public.operator, pilot=raw.pilot, channel=truth['channel'], activity=truth['activity']).items()}
    return public, raw, truth, hashes


def build(method, configuration, parameters, device):
    model = timing.build(method, device)
    if method.startswith('GP') or method == 'STMP':
        key = 'GP' if method.startswith('GP') else 'STMP'
        controls = deepcopy(configuration['controls'][key])
        if key == 'GP' and configuration.get('gp_damping_by_load'):
            controls['damping'] = (.2 if parameters['users'] == 100 else
                .3 if parameters['users'] == 80 or parameters['frames'] == 8 else .4)
        if key == 'STMP' and 'stmp_controls_by_users' in configuration:
            controls = deepcopy(configuration['stmp_controls_by_users'][str(parameters['users'])])
        base = model.base if method == 'STMP' else model
        base.controls = replace(base.controls, **controls)
        base.configuration['ep'] = controls
    return model


def summarize(records, method, parameters, index):
    result = protocol.aggregate(records)
    complete = result['successful'] == result['attempted']
    return dict(method=method, parameters=parameters, **parameters, condition=index,
        scenes=len(records), completed=result['successful'],
        nmse_db=result.get('nmse_db') if complete else None,
        aer=result.get('aer_pct', 0.) / 100 if complete else None,
        successful_returns=result)


def main(name, argv=None):
    settings = read_json(CONFIGS/'experiments'/f'{name}.json')
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--scenes', type=int, default=settings['scenes'])
    parser.add_argument('--methods', nargs='+', choices=settings['methods'])
    parser.add_argument('--device', choices=['cpu', 'cuda'], default='cuda')
    args = parser.parse_args(argv)
    if not 1 <= args.scenes <= 1000:
        parser.error('Select 1..1000 paired scenes')
    methods = args.methods or settings['methods']
    out = protocol.prepare(args.output, dict(settings, scenes=args.scenes, methods=methods,
        environment=protocol.backend(args.device)))
    summary = dict(experiment=name, methods=methods, scenes=args.scenes, rows=[],
        metric_scope='Full paired panel; null if any scene fails. Successful-return metrics and failure IDs are separate.')
    with threadpool_limits(limits=2):
        for index, parameters in enumerate(settings['conditions']):
            for method in methods:
                path = out/f'{method}_{index:02d}.jsonl'
                records = protocol.rows(path)
                done = {r['scene'] for r in records}
                if len(done) != len(records):
                    raise ValueError('Duplicate scene records')
                device = args.device if method.startswith('GP') or method == 'STMP' else 'cpu'
                model = build(method, settings, parameters, device)
                for scene in range(args.scenes):
                    if scene in done:
                        continue
                    public, raw, truth, hashes = case(scene, parameters)
                    row = dict(scene=scene, method=method, parameters=parameters, input_hashes=hashes)
                    try:
                        arrays, record, seconds = timing.execute(model,
                            'offgrid7' if method == 'offgrid_sbl' else method, public, raw, device)
                        if not all(np.isfinite(v).all() for v in arrays.values()):
                            raise FloatingPointError('Nonfinite receiver output')
                        metrics = score_arrays(arrays, truth)
                        if not all(np.isfinite(metrics[k]) for k in ('full_error', 'signal_energy')):
                            raise FloatingPointError('Nonfinite error or signal energy')
                        row.update(status='COMPLETE', metrics=metrics,
                            seconds=seconds, iterations=record['iterations'], stopping_reason=record['stopping_reason'])
                    except (FloatingPointError, np.linalg.LinAlgError, OverflowError) as exc:
                        row.update(status='FAILED', error=repr(exc))
                    protocol.append(path, row)
                    records.append(row)
                    print(f'{name} {index} {method}: {scene+1}/{args.scenes} {row["status"]}', flush=True)
                summary['rows'].append(summarize(records, method, parameters, index))
                write_json(out/'SUMMARY.json', summary)
                del model
    return 0
