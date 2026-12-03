"""Isolated prereview experiments; imports existing inference code without edits."""
import os
os.environ['PYTHONDONTWRITEBYTECODE'] = '1'
os.environ['OMP_NUM_THREADS'] = '2'
os.environ['MKL_NUM_THREADS'] = '2'
os.environ['OPENBLAS_NUM_THREADS'] = '2'
import sys
sys.dont_write_bytecode = True
from pathlib import Path
OUT = Path(__file__).resolve().parent
ROOT = next(p for p in OUT.parents if (p/'FINAL.json').is_file() and (p/'src').is_dir())
sys.path.insert(0, str(ROOT/'src'))
import json, time, hashlib, platform, subprocess, traceback, warnings, argparse
from copy import deepcopy
from dataclasses import replace, asdict
from importlib.util import spec_from_file_location, module_from_spec
import numpy as np
import torch
from threadpoolctl import threadpool_limits, threadpool_info
from fileio import sha256
from workspace import repository_path
from scenario.catalog import BASE_SEED
from scenario.generate import generate_case
from scenario.unknown_phase import generate_case as generate_unknown
from channel.observation import ReceiverInput, array_sha256
from channel.unknown_phase import UnknownPhaseInput
from receiver.frontend.noise_estimation import estimate_spatial_noise
from receiver.gp_mp.receiver import Receiver as GPReceiver
from receiver.gp_mp.phase_receiver import PhaseReceiver
from receiver.gp_mp.iterations import run_spatial_score
from receiver.gp_mp.moments import trace_variance
from receiver.stmp.moments import MatrixMomentEstimate, convert_moments
from receiver.stmp.noise import EstimatedNoiseSTMPReceiver
from receiver.stmp.activity import FrozenEvidence
from receiver.stmp.denoiser import Denoiser
from receiver.stmp.records import SpatialConfig
from networks.score import load_direct_checkpoint
from experiment.metrics import score_arrays

def read(path):
    return json.loads(Path(path).read_text(encoding='utf-8-sig'))

def clean(value):
    if isinstance(value, dict): return {str(k):clean(v) for k,v in value.items()}
    if isinstance(value, (list, tuple)): return [clean(v) for v in value]
    if isinstance(value, np.ndarray): return clean(value.tolist())
    if isinstance(value, np.generic): return clean(value.item())
    if isinstance(value, float) and not np.isfinite(value): return str(value)
    return value

def write_new(path, value):
    path = Path(path); path.parent.mkdir(parents=True, exist_ok=True)
    with path.open('x', encoding='utf-8') as f:
        json.dump(clean(value), f, ensure_ascii=False, indent=2, allow_nan=False)

def append(path, value):
    with Path(path).open('a', encoding='utf-8') as f:
        f.write(json.dumps(clean(value), ensure_ascii=False, allow_nan=False)+'\n')
        f.flush(); os.fsync(f.fileno())

FINAL = read(ROOT/'FINAL.json')
GP = read(ROOT/FINAL['inference_config'])
ST = read(ROOT/'src/configs/final/STMP.json')

class FirstScoreDivergence:
    """Only STMP first score is loaded; GP-MP's exact trace_variance is reused."""
    def __init__(self):
        self.first, blob = load_direct_checkpoint(ROOT/ST['first_checkpoint'], 'cuda')
        assert blob['order'] == 1 and blob['normalization'] == 'population_rms'
        self.first.requires_grad_(False)
        self.scale_ratio = ST['scale']/float(blob['global_complex_rms'])
        self.noise_support = (.001/self.scale_ratio**2, 100/self.scale_ratio**2)
        self.device, self.batch_size = 'cuda', ST['batch_size']
        self.probes, self.epsilon, self.seed = 1, .01, 2026102407
        self.samples = self.first_calls = self.second_calls = 0
        self.probe_tensor = None
        self.last = {}

    def reset(self): self.probe_tensor = None

    @torch.inference_mode()
    def infer(self, observation, variance):
        r, v = np.asarray(observation, complex), np.asarray(variance, float)
        shape = (self.probes, len(r), 2, 16, 16, 16)
        if self.probe_tensor is None or tuple(self.probe_tensor.shape) != shape:
            rng = np.random.default_rng(self.seed)
            self.probe_tensor = torch.as_tensor(2*rng.integers(0,2,shape,dtype=np.int8)-1,
                                                dtype=torch.float32, device='cuda')
        means, variances = [], []
        c = self.scale_ratio
        for start in range(0, len(r), self.batch_size):
            stop = min(start+self.batch_size, len(r))
            x = torch.as_tensor(np.stack((r[start:stop].real,r[start:stop].imag),1),
                                dtype=torch.float32,device='cuda')
            power = torch.as_tensor(v[start:stop],dtype=x.dtype,device='cuda')
            vo = power*c*c
            def mean_function(q):
                return q+(vo/(2*c))[:,None,None,None,None]*self.first(c*q,vo)
            first = self.first(c*x,vo).cpu().numpy().astype(float)
            # Preserve original STMP's posterior mean computation in complex128.
            s1 = first[:,0]+1j*first[:,1]
            means.append(r[start:stop]+(v[start:stop]*c*c/(2*c))[:,None,None,None]*s1)
            tau = trace_variance(mean_function,x,
                lambda z: (power/2).sqrt()[:,None,None,None,None]*z,
                self.probe_tensor[:,start:stop],self.epsilon)
            variances.append(tau.cpu().numpy())
            self.first_calls += 1+2*self.probes
        self.samples += len(r)
        result = MatrixMomentEstimate(np.concatenate(means),np.concatenate(variances))
        self.last = dict(raw_variance=result.variance.tolist(), covariance='vI')
        return result

class STDivReceiver:
    def __init__(self, adapt):
        self.model = FirstScoreDivergence()
        self.evidence = FrozenEvidence(ROOT/ST['evidence_checkpoint'],device='cuda')
        assert self.evidence.first_sha256 == ST['first_checkpoint_sha256']
        self.controls = SpatialConfig(**ST['ep'])
        self.adapt = adapt
        self.last_trace = []

    def infer(self, inputs):
        noise, nr = estimate_spatial_noise(inputs.observation)
        self.model.reset(); self.last_trace = []
        c = ST; controls = self.controls
        denoiser = Denoiser(self.model,self.evidence,activity_prior=inputs.activity_prior,
            conditional_variance_floor=c['conditional_variance_floor_checkpoint_normalized']/self.model.scale_ratio**2,
            raw_site_residual_tolerance=controls.raw_site_residual_tolerance,
            activity_weight_residual_tolerance=controls.activity_weight_residual_tolerance,
            activity_stopping_reference=controls.activity_stopping_reference)
        def observe(row,*args): self.last_trace.append(dict(row))
        result = run_spatial_score(replace(inputs,noise_variance=noise),denoiser,
            scale=c['scale'],initial_variance=inputs.activity_prior*c['initialization']['normalized_training_second_moment'],
            config=controls,observer=observe,decision_threshold=c['decision_threshold'],adapt=self.adapt)
        return dict(estimate=result.estimate,probabilities=result.probabilities,
                    activity_decision=result.probabilities>=.5,noise_variance_estimate=np.asarray(noise)), dict(
            iterations=len(result.trace),stopping_reason=result.stopping_reason,trace=self.last_trace,
            noise_estimation=nr,adapt=self.adapt,second_network_loaded=False,ep=asdict(controls))

class TimedPhaseReceiver(PhaseReceiver):
    def _infer_conditioned(self,*args,**kwargs):
        torch.cuda.synchronize(); begin=time.perf_counter()
        result=super()._infer_conditioned(*args,**kwargs)
        torch.cuda.synchronize(); self.mp_seconds=time.perf_counter()-begin
        return result

def adopted_readout():
    path=ROOT/'result/snr_comparison/data/adopted_baseline_readout_20261025/readout.py'
    spec=spec_from_file_location('adopted_readout',path)
    module=module_from_spec(spec); spec.loader.exec_module(module)
    module.load_policy()
    return module

READOUT=adopted_readout()
GPU_METHODS=['GP_MP','GP_MP_PE','STMP','GP_noadapt','ST_div_adapt','ST_div_noadapt','GP_L2','GP_L4']
A_METHODS=['GP_MP','GP_MP_PE','STMP','gnn','offgrid7','offgrid13','offgrid25','gamp','somp']
B_METHODS=['GP_MP','GP_noadapt','ST_div_adapt','ST_div_noadapt','STMP']
LABELS=dict(GP_MP='GP-MP',GP_MP_PE='GP-MP-PE',STMP='Adapted STMP',gnn='GNN-ASPL',
    offgrid7='Off-grid SBL (7)',offgrid13='Off-grid SBL (13)',offgrid25='Off-grid SBL (25)',
    gamp='GAMP-SBL',somp='SOMP',GP_noadapt='B. GP-MP w/o κ',ST_div_adapt='C. STMP + Div. var. + κ',
    ST_div_noadapt='D. STMP + Div. var. (w/o κ)',GP_L2='2',GP_L4='4')
TASKS=[(m,16) for m in A_METHODS]+[(m,16) for m in B_METHODS if m not in A_METHODS]+[(m,8) for m in B_METHODS]+[('GP_L2',16),('GP_L4',16)]

def build(method):
    if method=='GP_MP_PE': return TimedPhaseReceiver(ROOT/FINAL['phase_config'],device='cuda')
    if method.startswith('GP'):
        cfg=deepcopy(GP)
        cfg['query_variance_update']['enabled']=method!='GP_noadapt'
        cfg['variance_estimator']['probes']={'GP_L2':2,'GP_L4':4}.get(method,1)
        return GPReceiver(cfg,device='cuda')
    if method=='STMP': return EstimatedNoiseSTMPReceiver(deepcopy(ST),device='cuda')
    if method.startswith('ST_div'): return STDivReceiver(method=='ST_div_adapt')
    if method in ('offgrid13','offgrid25'):
        from receiver.baseline.search_budget import Receiver
        return Receiver('src/configs/candidates/offgrid_sbl_budget'+method[7:]+'_20261105.json')
    from receiver.baseline._base import EstimatedNoiseBaselineReceiver
    return EstimatedNoiseBaselineReceiver('offgrid_sbl' if method=='offgrid7' else method,device='cpu')

def make_case(scene,q,verify_main=True):
    seed=BASE_SEED+scene
    kw=dict(frames=q,users=40,activity_probability=.1)
    known,truth,meta=generate_case(seed,0,GP['scale'],**kw)
    unknown,truth2,meta2=generate_unknown(seed,0,GP['scale'],**kw)
    np.testing.assert_array_equal(known['observation'],unknown['observation'])
    np.testing.assert_array_equal(truth['channel'],truth2['channel'])
    public=ReceiverInput(known['observation'],known['operator'],1.,known['activity_prior'])
    raw=UnknownPhaseInput(unknown['observation'],unknown['pilot'],1.,unknown['activity_prior'])
    hashes={k:array_sha256(v) for k,v in dict(observation=public.observation,operator=public.operator,
        pilot=raw.pilot,channel=truth['channel'],activity=truth['activity']).items()}
    paired=False; errors={}
    if verify_main and q==16:
        manifest=ROOT/f'results/snr_comparison/GP_MP/predictions/scene{scene:04d}_condition02/INPUT_MANIFEST.json'
        old=read(manifest)['case']; assert old['scene']==scene and old['snr_db']==0
        folder=repository_path(old['ready']).parent
        assert sha256(folder/'public.npz')==old['files']['public.npz']
        assert sha256(folder/'truth.npz')==old['files']['truth.npz']
        with np.load(folder/'public.npz') as z:
            for k,a,b in [('observation',public.observation,z['observation'] if 'observation' in z else z['y']),
                          ('operator',public.operator,z['operator'] if 'operator' in z else z['a'])]:
                errors[k]=float(np.max(abs(a-b)))
                np.testing.assert_allclose(a,b,rtol=1e-13,atol=1e-14)
        with np.load(folder/'truth.npz') as z:
            errors['channel']=float(np.max(abs(truth['channel']-z['channel'])))
            np.testing.assert_allclose(truth['channel'],z['channel'],rtol=1e-13,atol=1e-14)
            np.testing.assert_array_equal(truth['activity'],z['activity'])
        paired=True
    return public,raw,truth,dict(scene=scene,seed=seed,Q=q,hashes=hashes,main_snr_pairing_verified=paired,main_snr_max_abs_differences=errors,metadata=meta)

def cap(method,model):
    if method in GPU_METHODS:return 600
    if method.startswith('offgrid'):return 120
    if method=='gamp':return 1000
    if method=='somp':return 64
    return None

def execute(model,method,public,raw):
    gpu=method in GPU_METHODS
    if gpu:torch.cuda.synchronize()
    begin=time.perf_counter()
    arrays,record=model.infer(raw if method=='GP_MP_PE' else public)
    if method in ('offgrid7','gnn','gamp','somp'):
        key='offgrid_sbl' if method=='offgrid7' else method
        snr=READOUT.estimated_snr(float(np.mean(abs(public.observation)**2)),float(arrays['noise_variance_estimate']))
        threshold,node=READOUT.threshold(key,snr)
        energy=arrays['channel_energy'] if method=='offgrid7' else arrays['coefficient_energy']
        arrays['activity_decision']=READOUT.decide(arrays['activity_score'],energy,threshold)
        record['adopted_main_snr_threshold']=float(threshold)
    if gpu:torch.cuda.synchronize()
    seconds=time.perf_counter()-begin
    if method=='GP_MP_PE':
        record['timed_mp_seconds']=model.mp_seconds
        record['timed_phase_frontend_seconds']=seconds-model.mp_seconds
    return arrays,record,seconds

def environment():
    cpu=subprocess.check_output(['powershell','-NoProfile','-Command','(Get-CimInstance Win32_Processor).Name'],text=True).strip()
    return dict(cpu=cpu,gpu=torch.cuda.get_device_name(0),torch=torch.__version__,python=sys.version,
        cuda=torch.version.cuda,platform=platform.platform(),precision='networks float32/complex64; NumPy linear algebra float64/complex128; no AMP; TF32 disabled',
        torch_threads=torch.get_num_threads(),threadpools=threadpool_info(),
        matmul_tf32=torch.backends.cuda.matmul.allow_tf32,cudnn_tf32=torch.backends.cudnn.allow_tf32,
        cudnn_benchmark=torch.backends.cudnn.benchmark,inference='original eager kernels, no compilation or CUDA graph substitution',
        nvidia_smi=subprocess.check_output(['nvidia-smi','--query-gpu=name,driver_version,memory.total','--format=csv,noheader'],text=True).strip())

def snapshot():
    paths=[ROOT/'FINAL.json',ROOT/'MAINLINE.json',ROOT/FINAL['inference_config'],ROOT/FINAL['phase_config'],ROOT/'src/configs/final/STMP.json']
    paths += list((ROOT/'src').rglob('*.py'))+list((ROOT/'src/configs').rglob('*.json'))
    for c in (GP,ST):
        for k in ('first_checkpoint','second_checkpoint','evidence_checkpoint','prior_definition'):
            if k in c:
                p=ROOT/c[k]; assert sha256(p)==c[k+'_sha256'];paths.append(p)
    for name in ('readout.py','POLICY.json'):paths.append(ROOT/'result/snr_comparison/data/adopted_baseline_readout_20261025'/name)
    paths.append(ROOT/'result/models/gnn/checkpoint.pt')
    return {str(p.relative_to(ROOT)).replace('\\','/'):sha256(p) for p in sorted(set(paths))}

def main():
    parser=argparse.ArgumentParser();parser.add_argument('--smoke',action='store_true');parser.add_argument('--only');args=parser.parse_args()
    torch.set_num_threads(2);torch.set_num_interop_threads(1)
    torch.backends.cuda.matmul.allow_tf32=False;torch.backends.cudnn.allow_tf32=False
    torch.backends.cudnn.benchmark=False
    with threadpool_limits(limits=2):
        if args.smoke:
            public,raw,truth,meta=make_case(0,16)
            model=build('ST_div_noadapt')
            rng=np.random.default_rng(5);r=(rng.normal(size=(2,16,16,16))+1j*rng.normal(size=(2,16,16,16)))*.1
            moment=model.model.infer(r,np.ones(2));assert np.isfinite(moment.variance).all()
            # Central FD real-coordinate variance identity for an affine denoiser.
            x=torch.randn(2,2,16,16,16,device='cuda',dtype=torch.float64)
            z=torch.ones(1,*x.shape,device='cuda',dtype=torch.float64)
            tau=trace_variance(lambda t: .3*t,x,lambda t:t*np.sqrt(.5),z,.01)
            np.testing.assert_allclose(tau.cpu(),.3,rtol=1e-12,atol=1e-12)
            del model
            rows=[]
            for method in ['GP_MP','STMP','ST_div_adapt','ST_div_noadapt','GP_MP_PE','gnn','offgrid7','offgrid13','offgrid25','gamp','somp']:
                print('SMOKE',method,flush=True);model=build(method)
                arrays,record,seconds=execute(model,method,public,raw)
                row=dict(method=method,seconds=seconds,iterations=record['iterations'],metrics=score_arrays(arrays,truth),stop=record['stopping_reason'])
                append(OUT/'smoke.jsonl',row);print(json.dumps({k:v for k,v in row.items() if k!='metrics'}),flush=True)
                del model
            write_new(OUT/'PREFLIGHT.json',dict(status='PASSED',case=meta,fd_affine_test='PASSED',environment=environment()))
            return
        before=OUT/'ASSETS_BEFORE.json'
        if not before.exists():write_new(before,snapshot())
        else:
            for p,h in read(before).items():assert sha256(ROOT/p)==h,p
        if not (OUT/'PROTOCOL.json').exists():
            write_new(OUT/'PROTOCOL.json',dict(environment=environment(),base_seed=BASE_SEED,scene_ids=list(range(100)),
                GP_configuration=GP,STMP_configuration=ST,tasks=TASKS,warmups=5,
                timing_scope='per block wall time, noise estimation included; generation/model loading/scoring/serialization excluded; GPU synchronize before and after each inference',
                phase_timing='conditional MP measured by delegating unchanged _infer_conditioned; frontend is total minus MP, includes noise estimation and operator assembly',
                noise='estimate_spatial_noise for every method; preserve baseline internal Gamma MAP noise updates',
                phase='known for all except GP_MP_PE',metrics='NMSE=10log10(sum full_error/sum signal_energy); AER=100*(sum misses+sum false_alarms)/(40*N)',
                std_ddof=1,failures='retained individually; finite-output metrics conditional on successful cases, failure IDs explicit; no substituted values',
                GNN='fixed unfolding depth, not convergence; I_max fraction N/A',
                reuse='Q16 GP_MP reused in A/B/Lz1; Q16 STMP reused in A/B',script_sha256=sha256(__file__)))
        for method,q in TASKS:
            key=f'{method}_Q{q}'
            if args.only and args.only!=key:continue
            log=OUT/(key+'.jsonl');done={r['scene'] for r in map(json.loads,log.read_text(encoding='utf-8').splitlines())} if log.exists() else set()
            if len(done)==100:continue
            print('BUILD',key,flush=True);model=build(method)
            if method in GPU_METHODS:
                wp,wr,_,_=make_case(80000,q,verify_main=False)
                for i in range(5):
                    began=time.perf_counter(); failure=None
                    try:
                        _,record,seconds=execute(model,method,wp,wr)
                    except (FloatingPointError,np.linalg.LinAlgError) as error:
                        torch.cuda.synchronize();seconds=time.perf_counter()-began;failure=repr(error)
                    append(OUT/'warmup.jsonl',dict(task=key,warmup=i,seconds=seconds,seed=BASE_SEED+80000,error=failure))
                    print('WARMUP',key,i,round(seconds,3),flush=True)
            for scene in range(100):
                if scene in done:continue
                public,raw,truth,meta=make_case(scene,q)
                case_file=OUT/'cases'/f'Q{q}_scene{scene:04d}.json'
                if not case_file.exists():write_new(case_file,meta)
                else:assert read(case_file)['hashes']==meta['hashes']
                row=dict(scene=scene,seed=BASE_SEED+scene,method=method,Q=q,device='GPU' if method in GPU_METHODS else 'CPU',I_max=cap(method,model),input_hashes=meta['hashes'])
                begin=time.perf_counter()
                try:
                    with warnings.catch_warnings(record=True) as caught:
                        warnings.simplefilter('always',RuntimeWarning)
                        arrays,record,seconds=execute(model,method,public,raw)
                    if not all(np.isfinite(a).all() for a in arrays.values()):raise FloatingPointError('Nonfinite receiver output')
                    metrics=score_arrays(arrays,truth)
                    if not all(np.isfinite(metrics[k]) for k in ('full_error','signal_energy')):raise FloatingPointError('Nonfinite metrics')
                    path=OUT/'records'/key/f'scene{scene:04d}.json'
                    write_new(path,record)
                    prediction=path.with_suffix('.npz')
                    np.savez_compressed(prediction,estimate=arrays['estimate'],activity_decision=arrays['activity_decision'])
                    with np.load(prediction) as z:assert score_arrays(z,truth)==metrics
                    row.update(status='COMPLETE',seconds=seconds,iterations=record['iterations'],stopping_reason=record['stopping_reason'],
                        hit_cap=(record['iterations']>=row['I_max']) if row['I_max'] else None,metrics=metrics,
                        phase_seconds=record.get('timed_phase_frontend_seconds'),mp_seconds=record.get('timed_mp_seconds'),
                        warnings=[str(w.message) for w in caught],record_sha256=sha256(path),prediction_sha256=sha256(prediction))
                except (FloatingPointError,np.linalg.LinAlgError) as error:
                    row.update(status='FAILED',seconds=time.perf_counter()-begin,error=repr(error),traceback=traceback.format_exc())
                append(log,row)
                print(key,scene,row['status'],round(row['seconds'],3),row.get('iterations'),flush=True)
            del model
        if not args.only:
            after=snapshot();assert after==read(before),'Protected assets changed'
            write_new(OUT/'ASSETS_AFTER.json',after)
            print('ALL_TASKS_COMPLETE',flush=True)

if __name__=='__main__':main()
