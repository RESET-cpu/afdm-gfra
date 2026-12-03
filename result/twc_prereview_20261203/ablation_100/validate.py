"""Independently rescore saved predictions and verify every paired input."""
import sys
sys.dont_write_bytecode=True
from pathlib import Path
import importlib.util, json, math
OUT=Path(__file__).resolve().parent
spec=importlib.util.spec_from_file_location('expanded_runner',OUT/'run_ablation.py')
run=importlib.util.module_from_spec(spec);spec.loader.exec_module(run)
native,np=run.native,run.np
spec=importlib.util.spec_from_file_location('expanded_summary',OUT/'summarize.py')
summary=importlib.util.module_from_spec(spec);spec.loader.exec_module(summary)

def main():
    before=native.read(OUT/'ASSETS_BEFORE.json')
    assert before==native.read(OUT/'ASSETS_AFTER.json')==run.protected()
    protocol=native.read(OUT/'PROTOCOL.json')
    assert protocol['script_sha256']==native.sha256(OUT/'run_ablation.py')
    rows={run.arm_id(q,m):run.rows_at(OUT/(run.arm_id(q,m)+'.jsonl')) for q,m in run.ARMS}
    for values in rows.values(): assert sorted(r['scene'] for r in values)==list(range(100))
    rescores=0; exact_reuse=0; input_pairs=0; moment_pairs=0
    source_cache={}
    for q in [16,8]:
        native.GP=run.configuration(q,'GP_full')
        for scene in range(100):
            public,_,truth,meta=native.make_case(scene,q,verify_main=(q==16))
            noise,_=native.estimate_spatial_noise(public.observation)
            energy=float(np.sum(abs(truth['channel'])**2))
            first_moments={}
            for qq,method in run.ARMS:
                if qq!=q:continue
                key=run.arm_id(q,method)
                row=next(r for r in rows[key] if r['scene']==scene)
                assert row['Q']==q and row['seed']==native.BASE_SEED+scene
                assert row['input_hashes']==meta['hashes']
                assert math.isclose(row['signal_energy'],energy,rel_tol=1e-12)
                steps=row['completed_iterations']
                assert 0<=steps<=150
                for name in ['full_error_by_iteration','misses_by_iteration','false_alarms_by_iteration']:
                    a=row[name];assert len(a)==150
                    assert all(v is not None and math.isfinite(v) and v>=0 for v in a[:steps])
                    assert a[steps:]==[None]*(150-steps)
                if row['status']=='COMPLETE': assert steps==150 and row['failure_iteration'] is None
                else: assert row['status']=='FAILED' and row['failure_iteration']==steps+1
                if 'reused_from' in row:
                    reuse=row['reused_from']
                    if 'jsonl' in reuse:
                        src=run.ROOT/reuse['jsonl']
                        if str(src) not in source_cache:
                            assert native.sha256(src)==reuse['jsonl_sha256']
                            source_cache[str(src)]={r['scene']:r for r in run.rows_at(src)}
                        assert {k:v for k,v in row.items() if k!='reused_from'}==source_cache[str(src)][scene]
                    else:
                        src=run.ROOT/reuse['source']
                        for f,k in [('TRACE.json','source_trace_sha256'),('RECORD.json','source_record_sha256'),('RESULT.json','source_result_sha256')]:
                            assert native.sha256(src/f)==reuse[k]
                        trace=native.read(src/'TRACE.json')[:150]
                        for k,t in [('full_error_by_iteration','error_energy'),('misses_by_iteration','misses'),('false_alarms_by_iteration','false_alarms')]:
                            assert row[k]==[r[t] for r in trace]
                    exact_reuse+=1
                    continue
                rp=OUT/'records'/key/f'scene{scene:04d}.json'
                assert native.sha256(rp)==row['record_sha256']
                rec=native.read(rp);cfg=run.configuration(q,method)
                assert rec['configuration']==cfg and rec['ep']==cfg['ep']
                assert rec['adapt']==run.adaptive(q,method)
                if not rec['adapt']:
                    assert all(t['query_variance_ratio']==1. and t['next_query_variance_ratio']==1. for t in rec['trace'])
                assert rec['first_checkpoint_sha256']==cfg['first_checkpoint_sha256']
                assert rec['second_network_loaded']==(method=='GP_var_second')
                assert rec['classifier_loaded']==(method!='GP_gaussian')
                if method=='GP_gaussian':
                    assert rec.get('classifier_calls',0)==0
                    assert all(t['classifier_calls']==0 for t in rec['trace'])
                first_moments[method]=rec['first_moment_call']
                if row['status']=='COMPLETE':
                    assert rec['iterations']==len(rec['trace'])==150 and rec['stopping_reason']=='MAX_ITERATIONS'
                    assert rec['truth_used_in_inference'] is False
                    assert math.isclose(noise,rec['noise_estimation']['noise_variance_estimate'],rel_tol=1e-12)
                    assert native.sha256(rp.with_suffix('.npz'))==row['prediction_sha256']
                    with np.load(rp.with_suffix('.npz')) as z: metrics=native.score_arrays(dict(z),truth)
                    assert math.isclose(metrics['full_error'],row['full_error_by_iteration'][-1],rel_tol=1e-12)
                    assert metrics['misses']==row['misses_by_iteration'][-1]
                    assert metrics['false_alarms']==row['false_alarms_by_iteration'][-1]
                    rescores+=1
            compare='GP_gaussian' if q==16 else 'GP_no_kappa'
            if 'GP_full' in first_moments and compare in first_moments:
                assert first_moments['GP_full']==first_moments[compare]
                moment_pairs+=1
            input_pairs+=1
            if scene%25==24:print('VALIDATED',q,scene+1,flush=True)
    summary.main()
    data=native.read(OUT/'SUMMARY_ABLATION_100.json')
    assert data['attempted']==500 and data['reused_cases']==exact_reuse==190 and data['new_cases']==310
    for q,method in run.ARMS:
        values=rows[run.arm_id(q,method)]
        c=(data['curves'] if q==16 else data['q8_kappa']['curves'])[method]
        for i in range(150):
            if any(r['full_error_by_iteration'][i] is None for r in values):
                assert c['nmse_db'][i] is None and c['aer_pct'][i] is None
            else:
                e=math.fsum(r['full_error_by_iteration'][i] for r in values)
                t=math.fsum(r['signal_energy'] for r in values)
                assert math.isclose(c['nmse_db'][i],10*math.log10(e/t),abs_tol=1e-10)
                assert c['aer_pct'][i]==100*sum(r['misses_by_iteration'][i]+r['false_alarms_by_iteration'][i] for r in values)/4000
    result=dict(status='PASSED',attempted=500,successful=data['successful'],failed=data['failed'],
        reused_rows_identical=exact_reuse,new_predictions_rescored=rescores,input_groups_checked=input_pairs,
        per_scene_metric_steps_checked=500*150,paired_first_query_moments_checked=moment_pairs,
        protected_files_unchanged=len(before),finite_prefix_and_failure_handling_checked=True,
        full_batch_energy_aggregation_checked=True,training_performed=False)
    if (OUT/'VALIDATION.json').exists():assert native.read(OUT/'VALIDATION.json')==result
    else:native.write_new(OUT/'VALIDATION.json',result)
    summary.main()
    print(json.dumps(result))

if __name__=='__main__':
    with native.threadpool_limits(limits=2):main()
