"""Three controlled Q8 comparisons; frozen numerical kernels and weights only."""
import sys
sys.dont_write_bytecode=True
from pathlib import Path
from copy import deepcopy
from dataclasses import replace,asdict
import json,math,time,traceback,warnings
OUT=Path(__file__).resolve().parent
ROOT=next(p for p in OUT.parents if (p/'FINAL.json').exists())
BASE=ROOT/'result/twc_prereview_20261203'
sys.path.insert(0,str(BASE))
import run as native
from receiver.gp_mp.configuration import verify as verify_gp
from receiver.gp_mp.moments import Moments
from receiver.stmp.moments import FullChannelMoments
from receiver.stmp_ablation.denoiser import Denoiser as GaussianDenoiser
np,torch=native.np,native.torch
SOURCE=native.read(BASE/'normal_stopping/PROTOCOL_COMMON_TOLERANCE.json')
native.GP=deepcopy(SOURCE['GP_configuration']);native.ST=deepcopy(SOURCE['STMP_configuration'])
for c in (native.GP,native.ST):
    c['ep'].update(iterations=150,damping=.3,min_iterations=1,convergence_tolerance=5e-4,convergence_patience=151)
assert native.GP['ep']==native.ST['ep']
METHODS=['GP_full','GP_no_kappa','GP_gaussian','GP_var_second']
LABELS=dict(GP_full='GP-MP',GP_no_kappa='GP-MP w/o κ',GP_gaussian='GP-MP with Gaussian activity evidence',
            GP_var_div='GP-MP variance ablation: divergence',GP_var_second='GP-MP variance ablation: second-order score')
PAIRS=dict(kappa=['GP_full','GP_no_kappa'],classifier=['GP_full','GP_gaussian'],variance=['GP_full','GP_var_second'])

class AuditedMoments:
    def __init__(self,model):self.model=model;self.first=None
    def __getattr__(self,key):return getattr(self.model,key)
    def reset(self):
        self.first=None
        if hasattr(self.model,'reset'):self.model.reset()
    def infer(self,r,v):
        result=self.model.infer(r,v)
        if self.first is None:
            self.first={k:native.array_sha256(np.asarray(a)) for k,a in
                [('query',r),('variance_input',v),('conditional_mean',result.mean),('conditional_variance',result.variance)]}
        return result

class Receiver:
    def __init__(self,method):
        self.method=method;self.shared_score=method.startswith('GP_var_')
        self.cfg=deepcopy(native.ST if self.shared_score else native.GP)
        c=self.cfg;self.controls=native.SpatialConfig(**c['ep'])
        self.adapt=method!='GP_no_kappa'
        self.gaussian=method=='GP_gaussian'
        if not self.shared_score:
            verify_gp(c)
            model=Moments(ROOT/c['first_checkpoint'],device='cuda',batch_size=c['batch_size'],**c['variance_estimator'])
        elif method=='GP_var_div':model=native.FirstScoreDivergence()
        else:model=FullChannelMoments(c['scale'],ROOT/c['first_checkpoint'],ROOT/c['second_checkpoint'],device='cuda',batch_size=c['batch_size'])
        self.model=AuditedMoments(model)
        self.evidence=None if self.gaussian else native.FrozenEvidence(ROOT/c['evidence_checkpoint'],device='cuda')
        if self.evidence is not None:assert self.evidence.first_sha256==c['first_checkpoint_sha256']
        self.last_trace=[];self.denoiser=None
    def binding(self):
        c=self.cfg
        return dict(method=self.method,label=LABELS[self.method],configuration=c,ep=asdict(self.controls),adapt=self.adapt,
            activity_evidence='gaussian_site' if self.gaussian else 'learned_density_ratio',classifier_loaded=not self.gaussian,
            mean_parameterization='score converted to mean' if self.shared_score else 'preconditioned conditional mean',
            first_checkpoint_sha256=c['first_checkpoint_sha256'],
            evidence_checkpoint_sha256=None if self.gaussian else c['evidence_checkpoint_sha256'],
            second_network_loaded=self.method=='GP_var_second',
            second_checkpoint_sha256=c['second_checkpoint_sha256'] if self.method=='GP_var_second' else None,
            variance_source='second_order_score' if self.method=='GP_var_second' else 'rademacher_central_difference')
    def infer(self,inputs,*,observer=None):
        c=self.cfg;noise,nr=native.estimate_spatial_noise(inputs.observation)
        self.model.reset();self.last_trace=[]
        factory=GaussianDenoiser if self.gaussian else native.Denoiser
        self.denoiser=factory(self.model,self.evidence,activity_prior=inputs.activity_prior,
            conditional_variance_floor=c['conditional_variance_floor_checkpoint_normalized']/self.model.scale_ratio**2,
            raw_site_residual_tolerance=self.controls.raw_site_residual_tolerance,
            activity_weight_residual_tolerance=self.controls.activity_weight_residual_tolerance,
            activity_stopping_reference=self.controls.activity_stopping_reference)
        def observe(row,*state):
            self.last_trace.append(dict(row))
            if observer:observer(row,*state)
        result=native.run_spatial_score(replace(inputs,noise_variance=noise),self.denoiser,scale=c['scale'],
            initial_variance=inputs.activity_prior*c['initialization']['normalized_training_second_moment'],
            config=self.controls,observer=observe,decision_threshold=c['decision_threshold'],adapt=self.adapt)
        arrays=dict(estimate=result.estimate,activity_decision=result.probabilities>=c['decision_threshold'],
                    probabilities=result.probabilities,noise_variance_estimate=np.asarray(noise))
        record=self.binding();record.update(iterations=len(result.trace),stopping_reason=result.stopping_reason,
            trace=self.last_trace,noise_estimation=nr,first_moment_call=self.model.first,
            classifier_calls=self.denoiser.classifier_calls,truth_used_in_inference=False)
        return arrays,record

def protected():
    result=native.snapshot()
    for rel in ['paper/figures/convergence.pdf','result/twc_prereview_20261203/REPORT.md',
                'result/twc_prereview_20261203/SUMMARY.json','result/twc_prereview_20261203/run.py',
                'result/twc_prereview_20261203/normal_stopping/PROTOCOL_COMMON_TOLERANCE.json']:
        result[rel]=native.sha256(ROOT/rel)
    return result

def preflight():
    """Check wrapper parity and the first-query controls, without using trial results for tuning."""
    original=deepcopy(native.GP['ep'])
    native.GP['ep']['iterations']=7;native.ST['ep']['iterations']=7
    public,_,_,_=native.make_case(80000,8,verify_main=False)
    records={}
    for method in METHODS:
        model=Receiver(method);arrays,record=model.infer(public);records[method]=record
        assert record['iterations']==7 and record['stopping_reason']=='MAX_ITERATIONS'
        if method=='GP_full':
            reference=native.build('GP_MP')
            ref,_=reference.infer(public)
            np.testing.assert_allclose(arrays['estimate'],ref['estimate'],rtol=1e-6,atol=1e-8)
            np.testing.assert_array_equal(arrays['activity_decision'],ref['activity_decision'])
            del reference
        del model
    a=records['GP_full']['first_moment_call']
    for k in ('GP_no_kappa','GP_gaussian'):assert records[k]['first_moment_call']==a
    assert records['GP_var_second']['adapt'] and records['GP_var_second']['second_network_loaded']
    assert records['GP_gaussian']['classifier_calls']==0
    native.GP['ep']=deepcopy(original);native.ST['ep']=deepcopy(original)
    native.write_new(OUT/'PREFLIGHT_120.json',dict(status='PASSED',scene=80000,iterations=7,
        GP_wrapper_matches_original=True,second_score_kappa_enabled=True,
        paired_first_query_mean_and_variance_checks=True,no_parameter_tuning=True))

def main():
    torch.set_num_threads(2);torch.set_num_interop_threads(1)
    torch.backends.cuda.matmul.allow_tf32=False;torch.backends.cudnn.allow_tf32=False;torch.backends.cudnn.benchmark=False
    native.OUT=OUT
    with native.threadpool_limits(limits=2):
        before=OUT/'ASSETS_BEFORE.json'
        if not before.exists():native.write_new(before,protected())
        else:assert native.read(before)==protected()
        if not (OUT/'PREFLIGHT_120.json').exists():preflight()
        if not (OUT/'PROTOCOL_120.json').exists():
            native.write_new(OUT/'PROTOCOL_120.json',dict(environment=native.environment(),source_protocol_sha256=native.sha256(BASE/'normal_stopping/PROTOCOL_COMMON_TOLERANCE.json'),
                parameters=dict(channel_model='D',snr_db=0,users=40,frames=8,activity_probability=.1),
                base_seed=native.BASE_SEED,scene_ids=list(range(30)),iterations=150,early_stopping=False,
                damping_all=.3,GP_configuration=native.GP,shared_score_configuration=native.ST,methods=METHODS,comparisons=PAIRS,
                variance_pair_note='Full GP-MP single mean network with divergence variance versus the existing first/second-score networks and matched classifier from STMP.json. Kappa remains on. This compares two variance-estimation implementations; their frozen mean/classifier checkpoints differ.',
                scope='Author revised to full GP-MP plus three ablations, four configurations and 120 cases. No additional variance reference arm. No runtime benchmark or retraining.',
                resumed_records='Completed GP_full and GP_no_kappa cases from the identical Q8/damping0.3/150-step protocol are retained; original entrypoint and protocol are preserved in protocol_history_150.',
                failure_policy='Preserve finite prefix and failure ID/step. Full 30-scene curve undefined if any sample fails.',
                old_data='Not read or reused. Requested deletion was blocked by automatic approval policy; old directories remain outside this experiment.',
                script_sha256=native.sha256(__file__)))
        for method in METHODS:
            log=OUT/(method+'.jsonl')
            done={json.loads(s)['scene'] for s in log.read_text(encoding='utf-8').splitlines()} if log.exists() else set()
            if len(done)==30:continue
            print('BUILD',method,flush=True);model=Receiver(method)
            for scene in range(30):
                if scene in done:continue
                public,_,truth,meta=native.make_case(scene,8,verify_main=False)
                cp=OUT/'cases'/f'scene{scene:04d}.json'
                if not cp.exists():native.write_new(cp,meta)
                else:assert native.read(cp)['hashes']==meta['hashes']
                energy=float(np.sum(abs(truth['channel'])**2));active=np.asarray(truth['activity'],bool)
                errors=[];misses=[];false_alarms=[];failure_step=None;arrays=None
                def observe(row,state,*unused):
                    nonlocal failure_step
                    step=int(row['iteration']);assert step==len(errors)+1
                    try:
                        with np.errstate(over='raise',invalid='raise'):
                            estimate=state.mean*native.GP['scale']
                            if not np.isfinite(estimate).all() or not np.isfinite(state.activity).all():raise FloatingPointError('Nonfinite estimate/activity')
                            error=float(np.sum(abs(estimate-truth['channel'])**2))
                            if not math.isfinite(error):raise FloatingPointError('Nonfinite full error')
                    except FloatingPointError:failure_step=step;raise
                    decision=state.activity>=.5
                    errors.append(error);misses.append(int(np.sum(active&~decision)));false_alarms.append(int(np.sum(~active&decision)))
                row=dict(method=method,scene=scene,seed=native.BASE_SEED+scene,Q=8,input_hashes=meta['hashes'],signal_energy=energy)
                caught=[]
                try:
                    with warnings.catch_warnings(record=True) as caught:
                        warnings.simplefilter('always',RuntimeWarning)
                        arrays,record=model.infer(public,observer=observe)
                    torch.cuda.synchronize()
                    assert len(errors)==150 and record['iterations']==150 and record['stopping_reason']=='MAX_ITERATIONS'
                    metrics=native.score_arrays(arrays,truth)
                    assert math.isclose(metrics['full_error'],errors[-1],rel_tol=1e-12,abs_tol=1e-8)
                    assert (metrics['misses'],metrics['false_alarms'])==(misses[-1],false_alarms[-1])
                    row.update(status='COMPLETE',failure_iteration=None,error=None,final_metrics=metrics)
                except (FloatingPointError,np.linalg.LinAlgError,OverflowError) as exc:
                    step=failure_step or len(errors)+1;assert 1<=step<=150
                    row.update(status='FAILED',failure_iteration=step,error=repr(exc),traceback=traceback.format_exc())
                    record=model.binding();record.update(trace=model.last_trace,first_moment_call=model.model.first,
                        failure_iteration=step,error=repr(exc))
                row.update(completed_iterations=len(errors),full_error_by_iteration=errors+[None]*(150-len(errors)),
                    misses_by_iteration=misses+[None]*(150-len(misses)),false_alarms_by_iteration=false_alarms+[None]*(150-len(false_alarms)),
                    warnings=[str(w.message) for w in caught])
                rp=OUT/'records'/method/f'scene{scene:04d}.json';native.write_new(rp,record)
                row['record_sha256']=native.sha256(rp)
                if row['status']=='COMPLETE':
                    pred=rp.with_suffix('.npz');np.savez_compressed(pred,**arrays);row['prediction_sha256']=native.sha256(pred)
                native.append(log,row)
                print(method,scene,row['status'],len(errors),flush=True)
            del model
        after=protected();assert after==native.read(before)
        native.write_new(OUT/'ASSETS_AFTER.json',after)
        print('ALL_120_CASES_COMPLETE',flush=True)

if __name__=='__main__':main()
