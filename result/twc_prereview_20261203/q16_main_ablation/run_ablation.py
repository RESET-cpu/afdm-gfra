"""Q16 main ablation: validate/reuse saved trajectories and collect missing data.

Frozen numerical kernels and the previously validated Q8 observer are reused.
Only in-memory controls are changed. No runtime benchmark or training.
"""
import sys
sys.dont_write_bytecode = True
from pathlib import Path
from copy import deepcopy
import json, math, traceback, warnings

OUT = Path(__file__).resolve().parent
ROOT = next(p for p in OUT.parents if (p / 'FINAL.json').exists())
BASE = ROOT / 'result/twc_prereview_20261203'
sys.path.insert(0, str(BASE / 'q8_three_factor_ablation'))
import run_ablation as q8

native, np, torch = q8.native, q8.np, q8.torch
SOURCE = native.read(BASE / 'normal_stopping/PROTOCOL_COMMON_TOLERANCE.json')
native.GP = deepcopy(SOURCE['GP_configuration'])
native.ST = deepcopy(SOURCE['STMP_configuration'])
for c in (native.GP, native.ST):
    c['ep'].update(iterations=150, min_iterations=1, convergence_patience=151)
assert native.GP['ep']['damping'] == .4 and native.ST['ep']['damping'] == .2
METHODS = ['GP_full', 'GP_var_second', 'GP_gaussian']
OLD = ROOT / 'results/snr_comparison/records/data/convergence_50x300_20261105'
OLD_NAMES = dict(GP_full='GP-MP', GP_var_second='STMP')


class Receiver(q8.Receiver):
    def __init__(self, method):
        super().__init__(method)
        self.adapt = method != 'GP_var_second'


def protected():
    result = q8.protected()
    for name in ['SUMMARY_CONVERGENCE_Q8.json', 'REPORT_CONVERGENCE_Q8.md',
                 'convergence_q8.pdf', 'run_ablation.py', 'PROTOCOL_120.json']:
        p = BASE / 'q8_three_factor_ablation' / name
        result[str(p.relative_to(ROOT)).replace('\\', '/')] = native.sha256(p)
    return result


def collect(model, scene):
    public, _, truth, meta = native.make_case(scene, 16, verify_main=True)
    active = np.asarray(truth['activity'], bool)
    errors, misses, false_alarms = [], [], []
    failure_step = None

    def observe(row, state, *unused):
        nonlocal failure_step
        step = int(row['iteration'])
        assert step == len(errors) + 1
        try:
            with np.errstate(over='raise', invalid='raise'):
                estimate = state.mean * model.cfg['scale']
                if not np.isfinite(estimate).all() or not np.isfinite(state.activity).all():
                    raise FloatingPointError('Nonfinite estimate/activity')
                error = float(np.sum(abs(estimate - truth['channel'])**2))
                if not math.isfinite(error):
                    raise FloatingPointError('Nonfinite full error')
        except FloatingPointError:
            failure_step = step
            raise
        decision = state.activity >= .5
        errors.append(error)
        misses.append(int(np.sum(active & ~decision)))
        false_alarms.append(int(np.sum(~active & decision)))

    row = dict(method=model.method, scene=scene, seed=native.BASE_SEED + scene, Q=16,
               input_hashes=meta['hashes'], signal_energy=float(np.sum(abs(truth['channel'])**2)),
               provenance='new inference; two-thread eager backend')
    arrays = None
    caught = []
    try:
        with warnings.catch_warnings(record=True) as caught:
            warnings.simplefilter('always', RuntimeWarning)
            arrays, record = model.infer(public, observer=observe)
        torch.cuda.synchronize()
        assert len(errors) == record['iterations'] == 150
        assert record['stopping_reason'] == 'MAX_ITERATIONS'
        metrics = native.score_arrays(arrays, truth)
        assert math.isclose(metrics['full_error'], errors[-1], rel_tol=1e-12, abs_tol=1e-8)
        assert (metrics['misses'], metrics['false_alarms']) == (misses[-1], false_alarms[-1])
        row.update(status='COMPLETE', failure_iteration=None, error=None, final_metrics=metrics)
    except (FloatingPointError, np.linalg.LinAlgError, OverflowError) as exc:
        step = failure_step or len(errors) + 1
        assert 1 <= step <= 150
        row.update(status='FAILED', failure_iteration=step, error=repr(exc), traceback=traceback.format_exc())
        record = model.binding()
        record.update(trace=model.last_trace, first_moment_call=model.model.first)
    row.update(completed_iterations=len(errors), full_error_by_iteration=errors + [None]*(150-len(errors)),
               misses_by_iteration=misses + [None]*(150-len(misses)),
               false_alarms_by_iteration=false_alarms + [None]*(150-len(false_alarms)),
               warnings=[str(w.message) for w in caught])
    return row, record, arrays, meta


def prepare_reuse():
    """Check all 60 saved cases, then reproduce a full trajectory per method."""
    plan = native.read(OLD / 'PLAN.json')
    report = dict(source=str(OLD.relative_to(ROOT)).replace('\\', '/'),
                  source_plan_sha256=native.sha256(OLD / 'PLAN.json'),
                  old_runtime=plan['runtime'], scenes=list(range(30)), cases=[], replay={})
    rows = {m: [] for m in OLD_NAMES}
    for scene in range(30):
        public, _, truth, meta = native.make_case(scene, 16, verify_main=True)
        energy = float(np.sum(abs(truth['channel'])**2))
        noise, _ = native.estimate_spatial_noise(public.observation)
        source_input = next(v for v in plan['inputs'] if v['scene'] == scene)
        manifest = native.read(ROOT / f'results/snr_comparison/GP_MP/predictions/scene{scene:04d}_condition02/INPUT_MANIFEST.json')['case']
        assert source_input['files'] == manifest['files']
        native.write_new(OUT / 'cases' / f'scene{scene:04d}.json', meta)
        for method, old_name in OLD_NAMES.items():
            folder = OLD / 'cases' / f'{old_name}_scene{scene:04d}'
            result, rec, trace = [native.read(folder / f) for f in ['RESULT.json', 'RECORD.json', 'TRACE.json']]
            for f in ['RECORD.json', 'TRACE.json']:
                assert native.sha256(folder / f) == result['files'][f]
            assert result['status'] == 'COMPLETE' and result['iterations'] == len(trace) == 300
            assert result['input_hashes'] == source_input['files']
            assert rec['early_stopping_enabled'] is False and rec['tf32'] is False
            assert rec['phase_mode'] == 'known' and rec['noise_mode'] == 'estimated'
            assert math.isclose(noise, rec['noise_estimation']['noise_variance_estimate'], rel_tol=1e-12)
            cfg = native.GP if method == 'GP_full' else native.ST
            for key in ['scale', 'batch_size', 'conditional_variance_floor_checkpoint_normalized',
                        'decision_threshold', 'initialization', 'first_checkpoint_sha256', 'evidence_checkpoint_sha256']:
                assert rec['configuration'][key] == cfg[key], (method, scene, key)
            if method == 'GP_var_second':
                assert rec['configuration']['second_checkpoint_sha256'] == cfg['second_checkpoint_sha256']
                assert all(t['diagnostics'].get('query_variance_ratio', 1.) == 1. for t in trace)
            else:
                assert rec['configuration']['variance_estimator'] == cfg['variance_estimator']
                assert rec['configuration']['query_variance_update']['enabled'] is True
            for key, value in cfg['ep'].items():
                if key not in ['iterations', 'min_iterations', 'convergence_patience']:
                    assert rec['configuration']['ep'][key] == value, (method, key)
            for i, t in enumerate(trace):
                assert t['iteration'] == i+1 and math.isclose(t['signal_energy'], energy, rel_tol=1e-12)
                assert math.isfinite(t['error_energy']) and t['error_energy'] >= 0
                assert 0 <= t['misses'] <= 40 and 0 <= t['false_alarms'] <= 40
                assert math.isclose(t['nmse_db'], 10*math.log10(t['error_energy']/energy), abs_tol=1e-10)
            provenance = dict(source=str(folder.relative_to(ROOT)).replace('\\', '/'),
                              source_result_sha256=native.sha256(folder / 'RESULT.json'),
                              source_record_sha256=native.sha256(folder / 'RECORD.json'),
                              source_trace_sha256=native.sha256(folder / 'TRACE.json'),
                              original_iterations=300, selected_prefix=[1, 150], old_threads=1)
            row = dict(method=method, scene=scene, seed=native.BASE_SEED+scene, Q=16,
                       status='COMPLETE', failure_iteration=None, error=None, completed_iterations=150,
                       input_hashes=meta['hashes'], signal_energy=energy, provenance=provenance,
                       full_error_by_iteration=[t['error_energy'] for t in trace[:150]],
                       misses_by_iteration=[t['misses'] for t in trace[:150]],
                       false_alarms_by_iteration=[t['false_alarms'] for t in trace[:150]])
            rows[method].append(row)
            report['cases'].append(dict(method=method, scene=scene, **provenance))
    for method in OLD_NAMES:
        print('REPLAY_150', method, flush=True)
        model = Receiver(method)
        row, rec, arrays, _ = collect(model, 0)
        assert row['status'] == 'COMPLETE'
        old = rows[method][0]
        delta = np.abs(10*np.log10(np.asarray(row['full_error_by_iteration'])/np.asarray(old['full_error_by_iteration'])))
        equal_activity = all(row[k] == old[k] for k in ['misses_by_iteration', 'false_alarms_by_iteration'])
        report['replay'][method] = dict(scene=0, iterations=150, max_abs_nmse_difference_db=float(delta.max()),
                                       final_nmse_difference_db=float(delta[-1]), activity_counts_identical=equal_activity)
        native.write_new(OUT / 'replay' / f'{method}.json', dict(row=row, record=rec))
        # A numerical parity audit, not tuning on the result: <0.01 dB and identical activity decisions.
        assert float(delta.max()) < .01 and equal_activity, report['replay'][method]
        del model
    report.update(status='PASSED', reused_cases=60,
                  note='Historical runs used one CPU/BLAS thread; new runs use two. Full 150-step replay of scene 0 for each reused receiver checks numerical parity. No timing data are compared. No replay values replace the historical traces.')
    native.write_new(OUT / 'REUSE_VALIDATION.json', report)
    for method, values in rows.items():
        for row in values:
            native.append(OUT / (method + '.jsonl'), row)
    print('REUSED_60_CASES', flush=True)


def main():
    torch.set_num_threads(2)
    torch.set_num_interop_threads(1)
    torch.backends.cuda.matmul.allow_tf32 = False
    torch.backends.cudnn.allow_tf32 = False
    torch.backends.cudnn.benchmark = False
    with native.threadpool_limits(limits=2):
        before = OUT / 'ASSETS_BEFORE.json'
        if not before.exists():
            native.write_new(before, protected())
        else:
            assert native.read(before) == protected()
        if not (OUT / 'PROTOCOL.json').exists():
            native.write_new(OUT / 'PROTOCOL.json', dict(environment=native.environment(),
                parameters=dict(channel_model='NTN-TDL-D', snr_db=0, K=40, p=.1, Q=16),
                scene_ids=list(range(30)), base_seed=native.BASE_SEED, iterations=150, early_stopping=False,
                GP_configuration=native.GP, second_score_configuration=native.ST,
                methods=METHODS, adapt=dict(GP_full=True, GP_gaussian=True, GP_var_second=False),
                source_protocol_sha256=native.sha256(BASE / 'normal_stopping/PROTOCOL_COMMON_TOLERANCE.json'),
                shared_wrapper_sha256=native.sha256(BASE / 'q8_three_factor_ablation/run_ablation.py'),
                script_sha256=native.sha256(__file__),
                variance_comparison='Existing divergence-variance GP-MP implementation versus existing first/second-score implementation. Uses each stable damping/kappa setting; mean and classifier weights also differ. Not a variance-formula-only comparison.',
                kappa_evidence='Reuse Q8 GP_full and GP_no_kappa, both damping 0.3, 30 paired scenes, 150 fixed iterations.',
                failure_policy='Preserve IDs and finite prefixes; full-batch metrics become null when any scene is missing.'))
        if not (OUT / 'REUSE_VALIDATION.json').exists():
            prepare_reuse()
        log = OUT / 'GP_gaussian.jsonl'
        done = {json.loads(s)['scene'] for s in log.read_text(encoding='utf-8').splitlines()} if log.exists() else set()
        if len(done) < 30:
            model = Receiver('GP_gaussian')
            for scene in range(30):
                if scene in done:
                    continue
                row, record, arrays, meta = collect(model, scene)
                assert native.read(OUT / 'cases' / f'scene{scene:04d}.json')['hashes'] == meta['hashes']
                assert record.get('classifier_calls', 0) == 0 and record['adapt'] is True
                rp = OUT / 'records/GP_gaussian' / f'scene{scene:04d}.json'
                native.write_new(rp, record)
                row['record_sha256'] = native.sha256(rp)
                if row['status'] == 'COMPLETE':
                    np.savez_compressed(rp.with_suffix('.npz'), **arrays)
                    row['prediction_sha256'] = native.sha256(rp.with_suffix('.npz'))
                native.append(log, row)
                print('GP_gaussian', scene, row['status'], row['completed_iterations'], flush=True)
            del model
        assert protected() == native.read(before)
        native.write_new(OUT / 'ASSETS_AFTER.json', protected())
        print('ALL_90_CASES_COMPLETE_60_REUSED_30_NEW', flush=True)


if __name__ == '__main__':
    main()
