"""Independent checks of saved metrics, predictions, pairing and frozen assets."""
import sys
sys.dont_write_bytecode = True
from pathlib import Path
import json, math
OUT = Path(__file__).resolve().parent
ROOT = next(p for p in OUT.parents if (p/'FINAL.json').exists())
BASE = OUT.parent
sys.path.insert(0, str(BASE))
import run as native
sys.path.insert(0, str(OUT))
import summarize
np = native.np


def main():
    protocol = native.read(OUT/'PROTOCOL.json')
    native.GP = protocol['GP_configuration']; native.ST = protocol['second_score_configuration']
    before = native.read(OUT/'ASSETS_BEFORE.json')
    assert before == native.read(OUT/'ASSETS_AFTER.json')
    for rel, expected in before.items(): assert native.sha256(ROOT/rel) == expected, rel
    rows = {m:[json.loads(s) for s in (OUT/(m+'.jsonl')).read_text(encoding='utf-8').splitlines()] for m in summarize.METHODS}
    for m, values in rows.items():
        assert sorted(r['scene'] for r in values) == list(range(30))
        assert len(values) == 30
    for scene in range(30):
        public, _, truth, meta = native.make_case(scene, 16, verify_main=True)
        noise, _ = native.estimate_spatial_noise(public.observation)
        for method, values in rows.items():
            r = next(r for r in values if r['scene']==scene)
            assert r['input_hashes'] == meta['hashes']
            assert math.isclose(r['signal_energy'], float(np.sum(abs(truth['channel'])**2)), rel_tol=1e-12)
            for key in ['full_error_by_iteration','misses_by_iteration','false_alarms_by_iteration']:
                assert len(r[key]) == 150
                if r['status'] == 'COMPLETE': assert all(v is not None for v in r[key])
                else: assert r[key][r['failure_iteration']-1:] == [None]*(151-r['failure_iteration'])
            if method != 'GP_gaussian':
                old = ROOT/r['provenance']['source']
                assert native.sha256(old/'TRACE.json') == r['provenance']['source_trace_sha256']
                t = native.read(old/'TRACE.json')[:150]
                for key, original in [('full_error_by_iteration','error_energy'),('misses_by_iteration','misses'),('false_alarms_by_iteration','false_alarms')]:
                    assert r[key] == [a[original] for a in t]
            else:
                rp = OUT/'records/GP_gaussian'/f'scene{scene:04d}.json'
                assert native.sha256(rp) == r['record_sha256']
                rec = native.read(rp)
                assert rec['adapt'] is True and rec['ep']['damping'] == .4 and rec['ep']['convergence_patience'] == 151
                assert rec['first_checkpoint_sha256'] == native.GP['first_checkpoint_sha256']
                assert rec['activity_evidence'] == 'gaussian_site' and not rec['classifier_loaded']
                assert rec.get('classifier_calls',0) == 0
                if r['status'] == 'COMPLETE':
                    assert rec['iterations'] == 150 and rec['stopping_reason'] == 'MAX_ITERATIONS'
                    assert math.isclose(noise, rec['noise_estimation']['noise_variance_estimate'], rel_tol=1e-12)
                    assert native.sha256(rp.with_suffix('.npz')) == r['prediction_sha256']
                    with np.load(rp.with_suffix('.npz')) as z: metrics = native.score_arrays(dict(z), truth)
                    assert math.isclose(metrics['full_error'],r['full_error_by_iteration'][-1],rel_tol=1e-12)
                    assert metrics['misses'] == r['misses_by_iteration'][-1]
                    assert metrics['false_alarms'] == r['false_alarms_by_iteration'][-1]
                assert all(t['classifier_calls']==0 for t in rec['trace'])
        # At the first identical query, replacing activity evidence preserves both neural moments.
        if scene == 0:
            replay = native.read(OUT/'replay/GP_full.json')['record']['first_moment_call']
            gaussian = native.read(OUT/'records/GP_gaussian/scene0000.json')['first_moment_call']
            assert replay == gaussian
    summarize.main()
    data = native.read(OUT/'SUMMARY_Q16_MAIN.json')
    for method, values in rows.items():
        c = data['curves'][method]
        for i in range(150):
            if any(r['full_error_by_iteration'][i] is None for r in values):
                assert c['nmse_db'][i] is None and c['aer_pct'][i] is None
            else:
                error = math.fsum(r['full_error_by_iteration'][i] for r in values)
                energy = math.fsum(r['signal_energy'] for r in values)
                assert math.isclose(c['nmse_db'][i],10*math.log10(error/energy),abs_tol=1e-10)
                assert c['aer_pct'][i] == 100*sum(r['misses_by_iteration'][i]+r['false_alarms_by_iteration'][i] for r in values)/1200
    validation = dict(status='PASSED', q16_cases=90, q16_reused=60, q16_new=30,
        q8_reused=60, q16_failures=sum(c['failed'] for c in data['curves'].values()),
        metric_steps_checked=90*150, input_pairs_checked=30, protected_files_unchanged=len(before),
        final_predictions_rescored=True, classifier_calls_zero=True,
        first_query_mean_variance_identical=True, old_trajectories_exact_prefixes=True,
        finite_prefix_and_failure_handling_checked=True, summary_full_batch_aggregates_checked=True)
    native.write_new(OUT/'VALIDATION.json', validation)
    summarize.main()
    print(json.dumps(validation))


if __name__ == '__main__': main()
