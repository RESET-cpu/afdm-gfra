"""Fig. 4: direct AWGN denoising on the original 500-scene panel."""

import argparse
from pathlib import Path
import numpy as np
from threadpoolctl import threadpool_limits

from scenario.channel_samples import clean_channels
from channel.observation import array_sha256
from receiver.gp_mp.denoising import Denoiser
from receiver.denoising import PretrainedFirst, GaussianMean, GenieMean, NoisyQuery
from receiver.baseline.denoising import Denoisers
from experiment.protocol import denoising_metrics
from experiment import protocol
from workspace import CONFIGS
from fileio import read_json, write_json

BASELINES = ('offgrid_sbl', 'gnn', 'gamp', 'somp')


def case(seed, variance, scale):
    physical, selected, priors = clean_channels(seed, 40, 4, genie_scale=scale)
    truth = physical / scale
    rng = np.random.default_rng(np.random.SeedSequence([seed, 8240]))
    epsilon = (rng.normal(size=truth.shape) + 1j * rng.normal(size=truth.shape)) / np.sqrt(2)
    query = truth + np.sqrt(variance) * epsilon
    identity = dict(
        seed=seed,
        users=selected.tolist(),
        variance=variance,
        scale=scale,
        truth_sha256=array_sha256(truth),
        query_sha256=array_sha256(query),
        standard_noise_sha256=array_sha256(epsilon),
    )
    return query, truth, priors, identity


def build(method, device):
    gp, st = protocol.configurations()
    if method in BASELINES:
        return Denoisers(gp['scale'])
    if method == 'pretrained_white_first':
        return Denoiser(CONFIGS / 'gp_mp.json', device=device, batch_size=4)
    if method == 'pretrained_first':
        return PretrainedFirst(st, device=device)
    if method == 'gaussian':
        return GaussianMean(st)
    return GenieMean() if method == 'genie_bound' else NoisyQuery()


def infer(model, method, query, variance, priors):
    if method in BASELINES:
        outputs = [model.infer(method, channel, variance)[0] for channel in query]
        return np.stack(outputs), {}
    return model.infer(query, variance, priors=priors if method == 'genie_bound' else None)


def main(argv=None):
    settings = read_json(CONFIGS / 'experiments/channel_denoising.json')
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--scenes', type=int, default=500)
    parser.add_argument('--methods', nargs='+', choices=settings['methods'])
    parser.add_argument('--device', choices=['cpu', 'cuda'], default='cuda')
    args = parser.parse_args(argv)
    if not 1 <= args.scenes <= 500:
        parser.error('Select 1..500 paired scenes')
    methods = args.methods or settings['methods']
    out = protocol.prepare(
        args.output,
        dict(
            settings, scenes=args.scenes, methods=methods, environment=protocol.backend(args.device)
        ),
    )
    gp, _ = protocol.configurations()
    summary = dict(experiment='channel_denoising', methods=methods, scenes=args.scenes, rows=[])
    with threadpool_limits(limits=2):
        for method in methods:
            model = build(method, args.device)
            for index, variance in enumerate(settings['variances']):
                path = out / f'{method}_{index:02d}.jsonl'
                records = protocol.rows(path)
                done = {r['scene'] for r in records}
                if len(done) != len(records):
                    raise ValueError('Duplicate scene records')
                for scene in range(args.scenes):
                    if scene in done:
                        continue
                    query, truth, priors, identity = case(
                        settings['base_seed'] + scene, variance, gp['scale']
                    )
                    row = dict(scene=scene, method=method, input=identity)
                    try:
                        mean, metadata = infer(model, method, query, variance, priors)
                        if not np.isfinite(mean).all():
                            raise FloatingPointError('Nonfinite denoised channel')
                        metrics = denoising_metrics(mean, truth)
                        error = metadata.get('analytic_error', metrics['error'])
                        if not np.isfinite(error).all() or not np.isfinite(metrics['energy']).all():
                            raise FloatingPointError('Nonfinite error or signal energy')
                        if scene == 0 and method == 'pretrained_white_first':
                            np.savez_compressed(
                                out / f'example_{index:02d}.npz', query=query, estimate=mean
                            )
                        row.update(
                            status='COMPLETE',
                            error=float(np.sum(error)),
                            energy=float(np.sum(metrics['energy'])),
                            truth_used=method == 'genie_bound',
                            error_kind=(
                                'analytic_conditional_mmse'
                                if method == 'genie_bound'
                                else 'realized_squared_error'
                            ),
                        )
                    except (FloatingPointError, np.linalg.LinAlgError, OverflowError) as exc:
                        row.update(status='FAILED', error_message=repr(exc))
                    protocol.append(path, row)
                    records.append(row)
                    print(
                        f'{method} variance={variance}: {scene+1}/{args.scenes} {row["status"]}',
                        flush=True,
                    )
                good = [r for r in records if r['status'] == 'COMPLETE']
                failures = [
                    dict(scene=r['scene'], error=r['error_message'])
                    for r in records
                    if r['status'] != 'COMPLETE'
                ]
                error = sum(r['error'] for r in good)
                energy = sum(r['energy'] for r in good)
                nmse = float(10 * np.log10(error / energy)) if good else None
                summary['rows'].append(
                    dict(
                        method=method,
                        variance=variance,
                        snr_db=float(-10 * np.log10(variance)),
                        parameters=dict(variance=variance, snr_db=float(-10 * np.log10(variance))),
                        scenes=len(records),
                        completed=len(good),
                        failures=failures,
                        error=error,
                        energy=energy,
                        nmse_db=nmse if not failures else None,
                        nmse_db_successful_returns=nmse,
                    )
                )
                write_json(out / 'SUMMARY.json', summary)
            del model
    if 'pretrained_white_first' in methods:
        paths = [out / f'example_{i:02d}.npz' for i in range(len(settings['variances']))]
        if all(p.exists() for p in paths):
            examples = [dict(np.load(p)) for p in paths]
            np.savez_compressed(
                out / 'scene000_example.npz',
                **{key: np.stack([e[key] for e in examples]) for key in ('query', 'estimate')},
            )
    return 0
