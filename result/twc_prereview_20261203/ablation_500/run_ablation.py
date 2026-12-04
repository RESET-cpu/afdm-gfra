"""Extend the completed 100-scene experiment to 500 paired scenarios.

Only the sample count changes. All frozen kernels, weights, controls, observation
generation and the per-iteration observer are reused verbatim from ablation_100.
"""
import sys
sys.dont_write_bytecode=True
from pathlib import Path
from copy import deepcopy
import importlib.util, json

OUT=Path(__file__).resolve().parent
BASE=OUT.parent
SOURCE=BASE/'ablation_100'
spec=importlib.util.spec_from_file_location('approved_100_runner',SOURCE/'run_ablation.py')
approved=importlib.util.module_from_spec(spec);spec.loader.exec_module(approved)
ROOT=approved.ROOT
native,np,torch=approved.native,approved.np,approved.torch
ARMS=approved.ARMS
arm_id,rows_at=approved.arm_id,approved.rows_at
configuration,adaptive=approved.configuration,approved.adaptive
receiver,collect=approved.receiver,approved.collect

def protected():
    result=approved.protected()
    for p in SOURCE.rglob('*'):
        if p.is_file() and '__pycache__' not in p.parts:
            result[p.relative_to(ROOT).as_posix()]=native.sha256(p)
    return result

def prepare_reuse():
    if (OUT/'REUSE_VALIDATION.json').exists():return
    summary=native.read(SOURCE/'SUMMARY_ABLATION_100.json')
    validation=native.read(SOURCE/'VALIDATION.json')
    assert summary['status']=='COMPLETE' and summary['attempted']==500
    assert validation['status']=='PASSED' and summary['validation']['status']=='PASSED'
    assert native.read(SOURCE/'PLOT_VALIDATION.json')[0]['status']=='PASSED'
    records=[]
    for q,method in ARMS:
        key=arm_id(q,method);src=SOURCE/(key+'.jsonl');src_rows=rows_at(src)
        assert sorted(r['scene'] for r in src_rows)==list(range(100))
        dest=OUT/(key+'.jsonl');previous={r['scene']:r for r in rows_at(dest)}
        source_hash=native.sha256(src)
        for original in src_rows:
            row=deepcopy(original)
            # Keep the full previous provenance, including any preserved failures.
            row['reused_from_100']=dict(jsonl=src.relative_to(ROOT).as_posix(),jsonl_sha256=source_hash,scene=row['scene'])
            if row['scene'] in previous:assert previous[row['scene']]==row
            else:native.append(dest,row)
        records.append(dict(arm=key,cases=100,source=src.relative_to(ROOT).as_posix(),sha256=source_hash))
    native.write_new(OUT/'REUSE_VALIDATION.json',dict(status='PASSED',reused_cases=500,new_inference_required=2000,
        sources=records,source_summary_sha256=native.sha256(SOURCE/'SUMMARY_ABLATION_100.json'),
        source_validation_sha256=native.sha256(SOURCE/'VALIDATION.json'),
        note='All cases 0..99 retained exactly, including any failures. No recomputation or selection by outcome.'))
    print('REUSED_500_CASES; NEW_INFERENCE_REQUIRED_2000',flush=True)

def save_case(q,scene,meta):
    p=OUT/'cases'/f'Q{q}'/f'scene{scene:04d}.json'
    if p.exists():assert native.read(p)==meta
    else:native.write_new(p,meta)

def main():
    torch.set_num_threads(2);torch.set_num_interop_threads(1)
    torch.backends.cuda.matmul.allow_tf32=False;torch.backends.cudnn.allow_tf32=False
    torch.backends.cudnn.benchmark=False
    with native.threadpool_limits(limits=2):
        # Starting this phase requires a completed, validated 100-scene version.
        validation=native.read(SOURCE/'VALIDATION.json')
        assert validation['status']=='PASSED' and validation['attempted']==500
        before=OUT/'ASSETS_BEFORE.json'
        if not before.exists():native.write_new(before,protected())
        else:assert native.read(before)==protected()
        protocol=OUT/'PROTOCOL.json'
        if not protocol.exists():
            source=native.read(SOURCE/'PROTOCOL.json')
            native.write_new(protocol,dict(environment=native.environment(),scene_ids=list(range(500)),
                parameters=source['parameters'],base_seed=source['base_seed'],iterations=150,early_stopping=False,
                planned=2500,arms=source['arms'],source_protocol_sha256=native.sha256(SOURCE/'PROTOCOL.json'),
                source_observer_script_sha256=native.sha256(SOURCE/'run_ablation.py'),script_sha256=native.sha256(__file__),
                failure_policy='Retain finite prefixes and first exception; full 500-scene metrics null after any missing sample.',
                scope='Author requested expansion after completing 100 scenes. Only sample count changes; no timing, training, or retuning.'))
        assert native.read(protocol)['script_sha256']==native.sha256(__file__)
        assert native.read(protocol)['source_observer_script_sha256']==native.sha256(SOURCE/'run_ablation.py')
        prepare_reuse()
        for q,method in ARMS:
            key=arm_id(q,method);log=OUT/(key+'.jsonl');existing=rows_at(log)
            done={r['scene'] for r in existing}
            assert done<=set(range(500)) and len(done)==len(existing)
            if len(done)==500:continue
            print('BUILD',key,'remaining',500-len(done),flush=True)
            model=receiver(q,method)
            for scene in range(100,500):
                if scene in done:continue
                row,record,arrays,meta=collect(model,scene,q)
                save_case(q,scene,meta)
                assert record['adapt']==adaptive(q,method) and record['configuration']==configuration(q,method)
                if method=='GP_gaussian':assert record.get('classifier_calls',0)==0
                rp=OUT/'records'/key/f'scene{scene:04d}.json'
                if rp.exists():assert native.read(rp)==record
                else:native.write_new(rp,record)
                row['record_sha256']=native.sha256(rp)
                if row['status']=='COMPLETE':
                    if not rp.with_suffix('.npz').exists():np.savez_compressed(rp.with_suffix('.npz'),**arrays)
                    row['prediction_sha256']=native.sha256(rp.with_suffix('.npz'))
                native.append(log,row)
                print(key,scene,row['status'],row['completed_iterations'],flush=True)
            del model
        assert protected()==native.read(before)
        if not (OUT/'ASSETS_AFTER.json').exists():native.write_new(OUT/'ASSETS_AFTER.json',protected())
        print('ALL_2500_ATTEMPTED; 500_REUSED_2000_NEW',flush=True)

if __name__=='__main__':main()
