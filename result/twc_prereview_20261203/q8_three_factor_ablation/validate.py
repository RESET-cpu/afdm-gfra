"""Independent input, final-prediction, per-step aggregation and control checks."""
import sys,json,math
sys.dont_write_bytecode=True
from pathlib import Path
from copy import deepcopy
OUT=Path(__file__).resolve().parent
ROOT=next(p for p in OUT.parents if (p/'FINAL.json').exists())
sys.path.insert(0,str(OUT))
import run_ablation as run
native,np=run.native,run.np
def close(a,b):assert math.isclose(a,b,rel_tol=1e-12,abs_tol=1e-8),(a,b)
def main():
    data=native.read(OUT/'SUMMARY_CONVERGENCE_Q8.json');assert data['status']=='COMPLETE' and data['attempted']==120
    before=native.read(OUT/'ASSETS_BEFORE.json');assert before==native.read(OUT/'ASSETS_AFTER.json')==run.protected()
    p=data['protocol'];assert p['script_sha256']==native.sha256(OUT/'run_ablation.py')
    assert native.read(OUT/'PREFLIGHT_120.json')['status']=='PASSED'
    for name,source in [('GP_configuration','GP_configuration'),('shared_score_configuration','STMP_configuration')]:
        expected=deepcopy(run.SOURCE[source]);expected['ep'].update(iterations=150,damping=.3,min_iterations=1,convergence_tolerance=5e-4,convergence_patience=151)
        assert p[name]==expected
    native.torch.set_num_threads(2)
    with native.threadpool_limits(limits=2):
        truths={};hashes={}
        for scene in range(30):
            _,_,truth,meta=native.make_case(scene,8,verify_main=False);truths[scene]=truth;hashes[scene]=meta['hashes']
    records={};totals=dict(attempted=0,successful=0,failed=0,verified_steps=0)
    for method,c in data['curves'].items():
        path=OUT/(method+'.jsonl');assert native.sha256(path)==c['jsonl_sha256']
        rows=[json.loads(s) for s in path.read_text(encoding='utf-8').splitlines()];assert sorted(r['scene'] for r in rows)==list(range(30))
        for row in rows:
            totals['attempted']+=1;scene=row['scene'];assert row['input_hashes']==hashes[scene]
            assert row['seed']==202610219100001+scene and row['Q']==8
            close(row['signal_energy'],float(np.sum(abs(truths[scene]['channel'])**2)))
            rp=OUT/'records'/method/f'scene{scene:04d}.json';assert native.sha256(rp)==row['record_sha256']
            r=native.read(rp);records[method,scene]=r
            assert r['ep']==p['GP_configuration']['ep']
            assert r['adapt']==(method!='GP_no_kappa')
            assert r['second_network_loaded']==(method=='GP_var_second')
            assert r['classifier_loaded']==(method!='GP_gaussian')
            n=row['completed_iterations'];totals['verified_steps']+=n
            for k in ('full_error_by_iteration','misses_by_iteration','false_alarms_by_iteration'):
                assert len(row[k])==150 and all(v is not None and math.isfinite(v) for v in row[k][:n]) and all(v is None for v in row[k][n:])
            if row['status']=='FAILED':
                totals['failed']+=1;assert row['failure_iteration']==n+1 and row['error'];continue
            totals['successful']+=1;assert n==150 and r['iterations']==150 and r['stopping_reason']=='MAX_ITERATIONS'
            assert len(r['trace'])==150 and not any(t['converged'] for t in r['trace'])
            assert not r['noise_estimation']['supplied_noise_variance_used']
            if not r['adapt']:assert all(t['query_variance_ratio']==1 and t['next_query_variance_ratio']==1 for t in r['trace'])
            if method=='GP_gaussian':assert r['classifier_calls']==0
            pred=rp.with_suffix('.npz');assert native.sha256(pred)==row['prediction_sha256']
            with np.load(pred) as z:metrics=native.score_arrays(z,truths[scene])
            close(metrics['full_error'],row['full_error_by_iteration'][-1]);close(metrics['signal_energy'],row['signal_energy'])
            assert (metrics['misses'],metrics['false_alarms'])==(row['misses_by_iteration'][-1],row['false_alarms_by_iteration'][-1])
        for i in range(150):
            available=[r for r in rows if r['full_error_by_iteration'][i] is not None]
            assert len(available)==c['finite_scene_counts'][i]
            if len(available)!=30:assert c['nmse_db'][i] is None and c['aer_pct'][i] is None;continue
            close(10*math.log10(sum(r['full_error_by_iteration'][i] for r in rows)/sum(r['signal_energy'] for r in rows)),c['nmse_db'][i])
            close(100*sum(r['misses_by_iteration'][i]+r['false_alarms_by_iteration'][i] for r in rows)/1200,c['aer_pct'][i])
    for scene in range(30):
        a=records['GP_full',scene]['first_moment_call']
        for k in ('GP_no_kappa','GP_gaussian'):assert records[k,scene]['first_moment_call']==a
        e=records['GP_var_second',scene]
        assert e['adapt'] and e['second_network_loaded']
        assert e['first_checkpoint_sha256']==p['shared_score_configuration']['first_checkpoint_sha256']
        assert e['evidence_checkpoint_sha256']==p['shared_score_configuration']['evidence_checkpoint_sha256']
        assert e['second_checkpoint_sha256']==p['shared_score_configuration']['second_checkpoint_sha256']
    result=dict(status='PASSED',totals=totals,protected_files=len(before),
        inputs_regenerated_and_matched=True,final_predictions_rescored=True,all_step_aggregates_checked=True,
        classifier_and_kappa_shared_first_query_checks=True,variance_scheme_checkpoint_bindings_checked=True,
        all_damping_point3=True,old_Q8_data_used=False,
        protected_reference_hashes={k:v for k,v in before.items() if k.endswith(('REPORT.md','SUMMARY.json','convergence.pdf'))})
    native.write_new(OUT/'VALIDATION.json',result);print(json.dumps(result))
if __name__=='__main__':main()
