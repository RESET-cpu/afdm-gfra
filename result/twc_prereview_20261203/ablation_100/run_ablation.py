"""Extend the approved five configurations to 100 paired scenes, without training.

Existing 30-scene results and frozen receiver code remain read-only. Historical
300-step traces are reusable only after input/configuration/hash verification.
"""
import sys
sys.dont_write_bytecode = True
from pathlib import Path
from copy import deepcopy
import importlib.util
import json, math, traceback, warnings

OUT = Path(__file__).resolve().parent
ROOT = next(p for p in OUT.parents if (p/'FINAL.json').exists())
BASE = OUT.parent
spec = importlib.util.spec_from_file_location('approved_q16_runner', BASE/'q16_main_ablation/run_ablation.py')
approved = importlib.util.module_from_spec(spec)
spec.loader.exec_module(approved)
q8 = approved.q8
native, np, torch = q8.native, q8.np, q8.torch
P16 = native.read(BASE/'q16_main_ablation/PROTOCOL.json')
P8 = native.read(BASE/'q8_three_factor_ablation/PROTOCOL_120.json')
ARMS = [(16, 'GP_full'), (16, 'GP_var_second'), (16, 'GP_gaussian'),
        (8, 'GP_full'), (8, 'GP_no_kappa')]

def arm_id(q, method): return f'Q{q}_{method}'
def rows_at(path):
    return [json.loads(s) for s in path.read_text(encoding='utf-8').splitlines()] if path.exists() else []
def configuration(q, method):
    if q == 16:
        return deepcopy(P16['second_score_configuration' if method == 'GP_var_second' else 'GP_configuration'])
    return deepcopy(P8['GP_configuration'])
def adaptive(q, method): return method not in ('GP_no_kappa', 'GP_var_second')
def receiver(q, method):
    cfg = configuration(q, method)
    if method == 'GP_var_second': native.ST = cfg
    else: native.GP = cfg
    model = q8.Receiver(method)
    model.adapt = adaptive(q, method)
    assert model.controls.iterations == 150 and model.controls.convergence_patience == 151
    assert model.cfg == cfg
    return model

def protected():
    result = q8.protected()
    for folder in ['q16_main_ablation', 'q8_three_factor_ablation']:
        for p in (BASE/folder).rglob('*'):
            if p.is_file() and '__pycache__' not in p.parts:
                result[p.relative_to(ROOT).as_posix()] = native.sha256(p)
    return result

def save_case(q, scene, meta):
    cp = OUT/'cases'/f'Q{q}'/f'scene{scene:04d}.json'
    if cp.exists(): assert native.read(cp) == meta
    else: native.write_new(cp, meta)

def add_reused(q, method, row):
    path = OUT/(arm_id(q, method)+'.jsonl')
    previous = {r['scene']:r for r in rows_at(path)}
    if row['scene'] in previous: assert previous[row['scene']] == row
    else: native.append(path, row)

def prepare_reuse():
    """Retain all original 150 cases; verify another 40 saved prefixes."""
    if (OUT/'REUSE_VALIDATION.json').exists(): return
    for q, method in ARMS:
        folder = BASE/('q16_main_ablation' if q == 16 else 'q8_three_factor_ablation')
        source = folder/(method+'.jsonl')
        rows = rows_at(source)
        assert sorted(r['scene'] for r in rows) == list(range(30))
        for old in rows:
            row = deepcopy(old)
            assert row['Q'] == q and row['completed_iterations'] == 150 and row['status'] == 'COMPLETE'
            row['reused_from'] = dict(jsonl=source.relative_to(ROOT).as_posix(),
                jsonl_sha256=native.sha256(source), scene=row['scene'], source_scope='approved 30-scene batch')
            add_reused(q, method, row)
    plan_path = approved.OLD/'PLAN.json'
    plan = native.read(plan_path)
    audit = []
    for scene in range(30, 50):
        public, _, truth, meta = native.make_case(scene, 16, verify_main=True)
        save_case(16, scene, meta)
        energy = float(np.sum(abs(truth['channel'])**2))
        noise, _ = native.estimate_spatial_noise(public.observation)
        source_input = next(v for v in plan['inputs'] if v['scene'] == scene)
        manifest = native.read(ROOT/f'results/snr_comparison/GP_MP/predictions/scene{scene:04d}_condition02/INPUT_MANIFEST.json')['case']
        assert source_input['files'] == manifest['files']
        for method, old_name in approved.OLD_NAMES.items():
            folder = ROOT/'archive/convergence_unused_20261106/cases'/f'{old_name}_scene{scene:04d}'
            result, rec, trace = [native.read(folder/f) for f in ['RESULT.json','RECORD.json','TRACE.json']]
            for name in ['RECORD.json','TRACE.json']: assert native.sha256(folder/name) == result['files'][name]
            assert result['status'] == 'COMPLETE' and result['iterations'] == len(trace) == 300
            assert result['input_hashes'] == source_input['files']
            assert rec['early_stopping_enabled'] is False and rec['tf32'] is False
            assert rec['phase_mode'] == 'known' and rec['noise_mode'] == 'estimated'
            assert not rec['truth_used_in_inference']
            assert math.isclose(noise,rec['noise_estimation']['noise_variance_estimate'],rel_tol=1e-12)
            cfg = configuration(16, method)
            for key in ['scale','batch_size','conditional_variance_floor_checkpoint_normalized',
                        'decision_threshold','initialization','first_checkpoint_sha256','evidence_checkpoint_sha256']:
                assert rec['configuration'][key] == cfg[key], (method,scene,key)
            if method == 'GP_var_second':
                assert rec['configuration']['second_checkpoint_sha256'] == cfg['second_checkpoint_sha256']
                assert all(t['diagnostics'].get('query_variance_ratio',1.) == 1. for t in trace)
            else:
                assert rec['configuration']['variance_estimator'] == cfg['variance_estimator']
                assert rec['configuration']['query_variance_update']['enabled'] is True
            for key,value in cfg['ep'].items():
                if key not in ['iterations','min_iterations','convergence_patience']:
                    assert rec['configuration']['ep'][key] == value, (method,scene,key)
            for i,t in enumerate(trace):
                assert t['iteration'] == i+1 and math.isclose(t['signal_energy'],energy,rel_tol=1e-12)
                assert math.isfinite(t['error_energy']) and t['error_energy'] >= 0
                assert 0 <= t['misses'] <= 40 and 0 <= t['false_alarms'] <= 40
                assert math.isclose(t['nmse_db'],10*math.log10(t['error_energy']/energy),abs_tol=1e-10)
            provenance = dict(source=folder.relative_to(ROOT).as_posix(),
                source_result_sha256=native.sha256(folder/'RESULT.json'),
                source_record_sha256=native.sha256(folder/'RECORD.json'),
                source_trace_sha256=native.sha256(folder/'TRACE.json'),
                original_iterations=300,selected_prefix=[1,150],old_threads=1)
            row = dict(method=method,scene=scene,seed=native.BASE_SEED+scene,Q=16,status='COMPLETE',
                failure_iteration=None,error=None,completed_iterations=150,input_hashes=meta['hashes'],
                signal_energy=energy,provenance=provenance,reused_from=dict(source_scope='archived 300-step trajectory',**provenance),
                full_error_by_iteration=[t['error_energy'] for t in trace[:150]],
                misses_by_iteration=[t['misses'] for t in trace[:150]],
                false_alarms_by_iteration=[t['false_alarms'] for t in trace[:150]])
            add_reused(16,method,row)
            audit.append(dict(method=method,scene=scene,**provenance))
    # An additional fixed scene checks current two-thread inference against this archive.
    replay = {}
    for method in approved.OLD_NAMES:
        path = OUT/'replay'/f'Q16_{method}_scene0030.json'
        if path.exists(): r = native.read(path)['row']
        else:
            model = receiver(16,method)
            r,rec,_,_ = collect(model,30,16)
            native.write_new(path,dict(row=r,record=rec))
            del model
        old = next(r for r in rows_at(OUT/(arm_id(16,method)+'.jsonl')) if r['scene']==30)
        assert r['status'] == 'COMPLETE'
        delta = np.abs(10*np.log10(np.asarray(r['full_error_by_iteration'])/np.asarray(old['full_error_by_iteration'])))
        activity_equal = all(r[k] == old[k] for k in ['misses_by_iteration','false_alarms_by_iteration'])
        assert delta.max() < .01 and activity_equal
        replay[method] = dict(scene=30,max_abs_nmse_difference_db=float(delta.max()),activity_counts_identical=activity_equal)
    native.write_new(OUT/'REUSE_VALIDATION.json',dict(status='PASSED',reused_cases=190,approved_cases=150,
        extra_archived_cases=40,source_plan_sha256=native.sha256(plan_path),cases=audit,replay=replay,
        previous_reuse_validation_sha256=native.sha256(BASE/'q16_main_ablation/REUSE_VALIDATION.json'),
        note='Archived trajectories used one CPU/BLAS thread; new inference uses two. Replays validate numerical parity; historical values are retained. No timing comparison.'))
    print('REUSE_PASSED 190/500; NEW_INFERENCE_REQUIRED 310',flush=True)

def collect(model, scene, q):
    public, _, truth, meta = native.make_case(scene,q,verify_main=(q==16))
    active = np.asarray(truth['activity'],bool)
    errors,misses,false_alarms = [],[],[]
    failure_step = None
    def observe(row,state,*unused):
        nonlocal failure_step
        step = int(row['iteration']); assert step == len(errors)+1
        try:
            with np.errstate(over='raise',invalid='raise'):
                estimate = state.mean*model.cfg['scale']
                if not np.isfinite(estimate).all() or not np.isfinite(state.activity).all():
                    raise FloatingPointError('Nonfinite estimate/activity')
                error = float(np.sum(abs(estimate-truth['channel'])**2))
                if not math.isfinite(error): raise FloatingPointError('Nonfinite full error')
        except FloatingPointError:
            failure_step = step; raise
        decision = state.activity >= model.cfg['decision_threshold']
        errors.append(error); misses.append(int(np.sum(active & ~decision)))
        false_alarms.append(int(np.sum(~active & decision)))
    row = dict(method=model.method,scene=scene,seed=native.BASE_SEED+scene,Q=q,input_hashes=meta['hashes'],
        signal_energy=float(np.sum(abs(truth['channel'])**2)),provenance='new inference; two-thread eager backend')
    arrays = None; caught = []
    try:
        with warnings.catch_warnings(record=True) as caught:
            warnings.simplefilter('always',RuntimeWarning)
            arrays,record = model.infer(public,observer=observe)
        torch.cuda.synchronize()
        assert len(errors) == record['iterations'] == 150 and record['stopping_reason'] == 'MAX_ITERATIONS'
        metrics = native.score_arrays(arrays,truth)
        assert math.isclose(metrics['full_error'],errors[-1],rel_tol=1e-12,abs_tol=1e-8)
        assert (metrics['misses'],metrics['false_alarms']) == (misses[-1],false_alarms[-1])
        row.update(status='COMPLETE',failure_iteration=None,error=None,final_metrics=metrics)
    except (FloatingPointError,np.linalg.LinAlgError,OverflowError) as exc:
        step = failure_step or len(errors)+1; assert 1 <= step <= 150
        row.update(status='FAILED',failure_iteration=step,error=repr(exc),traceback=traceback.format_exc())
        record = model.binding()
        record.update(trace=model.last_trace,first_moment_call=model.model.first,failure_iteration=step,error=repr(exc))
    row.update(completed_iterations=len(errors),full_error_by_iteration=errors+[None]*(150-len(errors)),
        misses_by_iteration=misses+[None]*(150-len(misses)),false_alarms_by_iteration=false_alarms+[None]*(150-len(false_alarms)),
        warnings=[str(w.message) for w in caught])
    return row,record,arrays,meta

def main():
    torch.set_num_threads(2); torch.set_num_interop_threads(1)
    torch.backends.cuda.matmul.allow_tf32=False; torch.backends.cudnn.allow_tf32=False
    torch.backends.cudnn.benchmark=False
    with native.threadpool_limits(limits=2):
        before = OUT/'ASSETS_BEFORE.json'
        if not before.exists(): native.write_new(before,protected())
        else: assert native.read(before) == protected()
        protocol = OUT/'PROTOCOL.json'
        if not protocol.exists():
            native.write_new(protocol,dict(environment=native.environment(),scene_ids=list(range(100)),
                parameters=dict(channel_model='NTN-TDL-D',snr_db=0,K=40,p=.1),base_seed=native.BASE_SEED,
                iterations=150,early_stopping=False,planned=500,
                arms={arm_id(q,m):dict(Q=q,method=m,adapt=adaptive(q,m),configuration=configuration(q,m)) for q,m in ARMS},
                source_protocol_sha256={p.relative_to(ROOT).as_posix():native.sha256(p) for p in
                    [BASE/'q16_main_ablation/PROTOCOL.json',BASE/'q8_three_factor_ablation/PROTOCOL_120.json']},
                script_sha256=native.sha256(__file__),
                observer_wrapper_sha256=native.sha256(BASE/'q8_three_factor_ablation/run_ablation.py'),
                failure_policy='Retain finite prefixes and first exception; full 100-scene metrics null after any missing sample.',
                scope='Only sample count increases. No runtime benchmark, training, retuning, or changes to existing results.'))
        assert native.read(protocol)['script_sha256'] == native.sha256(__file__)
        prepare_reuse()
        for q,method in ARMS:
            key = arm_id(q,method); log = OUT/(key+'.jsonl')
            done = {r['scene'] for r in rows_at(log)}
            assert done <= set(range(100)) and len(done) == len(rows_at(log))
            if len(done) == 100: continue
            print('BUILD',key,'remaining',100-len(done),flush=True)
            model = receiver(q,method)
            for scene in range(100):
                if scene in done: continue
                row,record,arrays,meta = collect(model,scene,q)
                save_case(q,scene,meta)
                assert record['adapt'] == adaptive(q,method) and record['configuration'] == configuration(q,method)
                if method == 'GP_gaussian': assert record.get('classifier_calls',0) == 0
                rp = OUT/'records'/key/f'scene{scene:04d}.json'
                if rp.exists(): assert native.read(rp) == record
                else: native.write_new(rp,record)
                row['record_sha256'] = native.sha256(rp)
                if row['status'] == 'COMPLETE':
                    if not rp.with_suffix('.npz').exists(): np.savez_compressed(rp.with_suffix('.npz'),**arrays)
                    row['prediction_sha256'] = native.sha256(rp.with_suffix('.npz'))
                native.append(log,row)
                print(key,scene,row['status'],row['completed_iterations'],flush=True)
            del model
        assert protected() == native.read(before)
        if not (OUT/'ASSETS_AFTER.json').exists(): native.write_new(OUT/'ASSETS_AFTER.json',protected())
        print('ALL_500_ATTEMPTED; 190_REUSED_310_NEW',flush=True)

if __name__ == '__main__': main()
