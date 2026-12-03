"""Final integrity, pairing, stopping-policy and aggregation checks; no inference."""
import sys
sys.dont_write_bytecode = True
from pathlib import Path
import json, hashlib, math, statistics
OUT=Path(__file__).resolve().parent
ROOT=next(p for p in OUT.parents if (p/'FINAL.json').exists())
sys.path.insert(0,str(ROOT/'src'))
from fileio import sha256

def read(p): return json.loads(Path(p).read_text(encoding='utf-8'))
def check_close(a,b): assert math.isclose(a,b,rel_tol=1e-12,abs_tol=1e-10),(a,b)

def main():
    summary=read(OUT/'SUMMARY.json')
    assert summary['status']=='COMPLETE' and summary['planned_unique_cases']==1400
    scope=read(OUT/'SCOPE_COMMON_STOPPING.json')
    before=read(OUT/'ASSETS_BEFORE.json')
    assert before==read(OUT/'normal_stopping/ASSETS_BEFORE.json')
    assert before==read(OUT/'normal_stopping/ASSETS_AFTER.json')
    for name,digest in before.items(): assert sha256(ROOT/name)==digest,name
    for item in scope['baseline_reuse'].values(): assert sha256(OUT/item['path'])==item['sha256']
    cpu=set(scope['baseline_reuse'])
    reference={}
    totals=dict(attempted=0,successful=0,failed=0,checked_prediction_files=0,checked_record_files=0)
    timing={}
    configs={}
    for key,aggregate in summary['results'].items():
        method=aggregate['method']
        base=OUT if method in cpu else OUT/'normal_stopping'
        log=base/(key+'.jsonl')
        assert sha256(log)==aggregate['jsonl_sha256']
        rows=[json.loads(line) for line in log.read_text(encoding='utf-8').splitlines()]
        assert sorted(r['scene'] for r in rows)==list(range(100)),key
        good=[]
        for row in rows:
            totals['attempted']+=1
            assert row['Q']==16 and row['method']==method
            assert row['seed']==202610219100001+row['scene']
            if row['scene'] in reference:
                assert row['input_hashes']==reference[row['scene']],(key,row['scene'],'pairing')
            else:reference[row['scene']]=row['input_hashes']
            if row['status']=='FAILED':
                assert row.get('error') and row.get('traceback')
                totals['failed']+=1
                continue
            assert row['status']=='COMPLETE'
            totals['successful']+=1;good.append(row)
            path=base/'records'/key/f"scene{row['scene']:04d}.json"
            assert sha256(path)==row['record_sha256'],path
            assert sha256(path.with_suffix('.npz'))==row['prediction_sha256'],path
            totals['checked_prediction_files']+=1;totals['checked_record_files']+=1
            record=read(path)
            assert record['iterations']==row['iterations'] and record['stopping_reason']==row['stopping_reason']
            assert math.isfinite(row['seconds']) and row['seconds']>0
            assert not record.get('noise_truth_used',False)
            if method not in cpu:
                ep=record['ep'] if method.startswith('ST_div') else record['configuration']['ep']
                assert ep['min_iterations']==1 and ep['convergence_tolerance']==.0005
                assert ep['iterations']==600 and ep['convergence_patience']==5
                assert ep['decision_stability_window']==10
                expected_damping=.2 if method=='STMP' or method.startswith('ST_div') else .4
                assert ep['damping']==expected_damping
                configs[method]=ep
                assert row['iterations']==len(record['trace'])
                if row['stopping_reason']=='CONVERGED':
                    last=record['trace'][-1]
                    assert last['stable_iterations']>=5 and last['fresh_iterations']>=5
                    assert last['decision_stable_iterations']>=10
                if method.startswith('ST_div'):
                    assert record['second_network_loaded'] is False
                    assert record['adapt']==(method=='ST_div_adapt')
                elif method!='STMP':
                    c=record['configuration']
                    assert c['query_variance_update']['enabled']==(method!='GP_noadapt')
                    assert c['variance_estimator']==dict(probes={'GP_L2':2,'GP_L4':4}.get(method,1),epsilon=.01,seed=2026102407)
                    assert c['first_checkpoint_sha256']==read(ROOT/'FINAL.json')['checkpoint_sha256']
                if method=='GP_MP_PE':
                    assert not record['oracle_phase_supplied'] and not record['supplied_phase_operator_used']
                    check_close(row['phase_seconds']+row['mp_seconds'],row['seconds'])
            if row['I_max'] is not None:
                assert row['hit_cap']==(row['iterations']>=row['I_max'])
        assert len(good)==aggregate['successful']
        if good:
            times=[r['seconds']*1000 for r in good]
            check_close(statistics.mean(times),aggregate['time_ms']['mean'])
            check_close(statistics.stdev(times),aggregate['time_ms']['std'])
            check_close(statistics.median(times),aggregate['time_ms']['median'])
            check_close(statistics.mean(r['iterations'] for r in good),aggregate['mean_iterations'])
            errors=sum(r['metrics']['full_error'] for r in good)
            energy=sum(r['metrics']['signal_energy'] for r in good)
            check_close(10*math.log10(errors/energy),aggregate['nmse_db'])
            decisions=sum(r['metrics']['misses']+r['metrics']['false_alarms'] for r in good)
            check_close(100*decisions/(40*len(good)),aggregate['aer_pct'])
            key_time='mp_seconds' if method=='GP_MP_PE' else 'seconds'
            ordered=sorted(good,key=lambda r:r['scene'])
            per_iteration=[r[key_time]/r['iterations'] for r in ordered]
            timing[method]=dict(mean_ms=statistics.mean(times),median_ms=statistics.median(times),std_ms=statistics.stdev(times),
                min_ms=min(times),max_ms=max(times),slowest_scene=max(good,key=lambda r:r['seconds'])['scene'],
                first20_mean_seconds_per_iteration=statistics.mean(per_iteration[:20]),
                last20_mean_seconds_per_iteration=statistics.mean(per_iteration[-20:]),
                interpretation='Descriptive temporal check; no causal attribution to hardware state; no observations removed.')
    assert totals['attempted']==1400
    for method in ['GP_MP','GP_noadapt','ST_div_adapt','ST_div_noadapt','STMP']:
        assert not (OUT/(method+'_Q8.jsonl')).exists()
        assert not (OUT/'normal_stopping'/(method+'_Q8.jsonl')).exists()
    validation=dict(status='PASSED',totals=totals,protected_assets_checked=len(before),
        paired_scene_ids=list(range(100)),input_hashes_identical_across_all_methods=True,
        public_stopping_controls='Verified in every successful neural receiver record',
        effective_ep=configs,scope='Q16 only; no extra minimum iteration floor; common tolerance 5e-4',
        reused_cpu_rows=600,summary_sha256=sha256(OUT/'SUMMARY.json'),report_sha256=sha256(OUT/'REPORT.md'),
        no_inference_rerun=True)
    for name,value in [('FINAL_VALIDATION.json',validation),('TIMING_AUDIT.json',timing)]:
        with (OUT/name).open('x',encoding='utf-8') as f:json.dump(value,f,ensure_ascii=False,indent=2)
    print(json.dumps(validation,ensure_ascii=False))

if __name__=='__main__':main()
