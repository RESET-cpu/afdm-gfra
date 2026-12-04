"""Paired cases, numerical backend and checkpoints for the paper experiments."""
from pathlib import Path
import json
import platform
import subprocess
import time
import numpy as np
import torch
from workspace import ROOT, CONFIGS
from fileio import read_json, write_json, sha256
from scenario.catalog import BASE_SEED
from scenario.generate import generate_case
from scenario.unknown_phase import generate_case as generate_unknown
from channel.observation import ReceiverInput, array_sha256
from channel.unknown_phase import UnknownPhaseInput


def configurations():
    return read_json(CONFIGS/'gp_mp.json'), read_json(CONFIGS/'stmp.json')


def case(scene, frames=16):
    gp, _ = configurations()
    kwargs = dict(frames=frames, users=40, activity_probability=.1)
    known, truth, metadata = generate_case(BASE_SEED+scene, 0., gp['scale'], **kwargs)
    unknown, _, _ = generate_unknown(BASE_SEED+scene, 0., gp['scale'], **kwargs)
    public = ReceiverInput(known['observation'], known['operator'], 1., known['activity_prior'])
    raw = UnknownPhaseInput(unknown['observation'], unknown['pilot'], 1., unknown['activity_prior'])
    hashes = {k:array_sha256(v) for k,v in dict(observation=public.observation,
        operator=public.operator, pilot=raw.pilot, channel=truth['channel'], activity=truth['activity']).items()}
    return public, raw, truth, hashes


def backend(device):
    torch.set_num_threads(2)
    torch.set_num_interop_threads(1)
    torch.backends.cuda.matmul.allow_tf32 = False
    torch.backends.cudnn.allow_tf32 = False
    torch.backends.cudnn.benchmark = False
    cpu = platform.processor()
    if platform.system() == 'Windows':
        cpu = subprocess.check_output(['powershell', '-NoProfile', '-Command',
            '(Get-CimInstance Win32_Processor).Name'], text=True).strip()
    return dict(torch=torch.__version__, python=platform.python_version(),
                cpu=cpu, gpu=torch.cuda.get_device_name(0) if device=='cuda' else None,
                device=device, threads=2, amp=False, tf32=False,
                precision='float32 networks; complex128/float64 NumPy linear algebra', inference='eager')


def sync(device):
    if device == 'cuda':torch.cuda.synchronize()


def timed(model, inputs, device):
    sync(device); start=time.perf_counter()
    arrays, record=model.infer(inputs)
    sync(device)
    return arrays, record, time.perf_counter()-start


def rows(path):
    return [json.loads(s) for s in path.read_text(encoding='utf-8').splitlines()] if path.exists() else []


def append(path, row):
    with path.open('a',encoding='utf-8') as stream:
        stream.write(json.dumps(row,ensure_ascii=False,allow_nan=False)+'\n')
        stream.flush()


def prepare(output, settings):
    output=Path(output).resolve()
    output.mkdir(parents=True,exist_ok=True)
    sources=[p for name in ('receiver','networks','scenario','waveform','channel','experiment')
             for p in (ROOT/'src'/name).rglob('*.py')]
    sources += [ROOT/'src/fileio.py', ROOT/'src/workspace.py']
    settings=dict(settings, models=read_json(ROOT/'models/MANIFEST.json'),
                  sources={p.relative_to(ROOT).as_posix():sha256(p) for p in sorted(sources)},
                  configurations={p.relative_to(ROOT).as_posix():sha256(p) for p in sorted(CONFIGS.rglob('*.json'))})
    settings.setdefault('base_seed', BASE_SEED)
    path=output/'PROTOCOL.json'
    if path.exists():
        if read_json(path)!=settings:raise ValueError('Use a new output directory for changed settings or code')
    elif any(output.iterdir()):raise FileExistsError('Output directory contains unrelated files')
    else:write_json(path,settings)
    return output


def aggregate(records):
    complete=[r for r in records if r['status']=='COMPLETE']
    failures=[{'scene':r['scene'],'error':r['error']} for r in records if r['status']!='COMPLETE']
    result=dict(attempted=len(records),successful=len(complete),failures=failures,
                failure_pct=100*len(failures)/len(records) if records else None,
                metric_scope='successful returns; failures reported separately')
    if complete:
        error=sum(r['metrics']['full_error'] for r in complete)
        energy=sum(r['metrics']['signal_energy'] for r in complete)
        misses=sum(r['metrics']['misses'] for r in complete)
        false=sum(r['metrics']['false_alarms'] for r in complete)
        elapsed=np.array([r['seconds']*1000 for r in complete])
        users=sum(r['metrics']['active']+r['metrics']['inactive'] for r in complete)
        result.update(nmse_db=float(10*np.log10(error/energy)),aer_pct=100*(misses+false)/users,
                      misses=misses,false_alarms=false,mean_iterations=float(np.mean([r['iterations'] for r in complete])),
                      mean_ms=float(elapsed.mean()),std_ms=float(elapsed.std(ddof=1)) if len(elapsed)>1 else 0.,
                      median_ms=float(np.median(elapsed)))
    return result
