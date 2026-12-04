"""Energy-pooled 500-scene curves and paired whole-scene uncertainty."""
from pathlib import Path
import json, math, hashlib
import numpy as np
OUT=Path(__file__).resolve().parent
N=500
ARMS=[(16,'GP_full'),(16,'GP_var_second'),(16,'GP_gaussian'),(8,'GP_full'),(8,'GP_no_kappa')]
LABELS=dict(GP_full='GP-MP',GP_var_second='2nd-order',GP_gaussian='Gaussian',GP_no_kappa='κ off')
def read(p):return json.loads(p.read_text(encoding='utf-8-sig'))
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def write(p,d):p.write_text(json.dumps(d,ensure_ascii=False,indent=2,allow_nan=False),encoding='utf-8')

def aggregate(rows,label):
    assert len({r['scene'] for r in rows})==len(rows)
    assert all(0<=r['scene']<N for r in rows)
    energy=math.fsum(r['signal_energy'] for r in rows)
    nmse,aer,misses,false_alarms,counts,sums=[],[],[],[],[],[]
    for i in range(150):
        available=[r for r in rows if r['full_error_by_iteration'][i] is not None]
        error=math.fsum(r['full_error_by_iteration'][i] for r in available)
        miss=sum(r['misses_by_iteration'][i] for r in available)
        false=sum(r['false_alarms_by_iteration'][i] for r in available)
        full=len(available)==N
        counts.append(len(available));sums.append(error)
        nmse.append(10*math.log10(error/energy) if full else None)
        aer.append(100*(miss+false)/(N*40) if full else None)
        misses.append(miss if full else None);false_alarms.append(false if full else None)
    failures=[dict(scene=r['scene'],first_failure_iteration=r['failure_iteration'],error=r['error'])
              for r in rows if r['status']=='FAILED']
    return dict(label=label,attempted=len(rows),successful=sum(r['status']=='COMPLETE' for r in rows),
        failed=len(failures),failure_records=failures,failure_rate_pct=100*len(failures)/len(rows) if rows else None,
        x=list(range(1,151)),nmse_db=nmse,aer_pct=aer,nmse_150_db=nmse[-1],aer_150_pct=aer[-1],
        misses_by_iteration=misses,false_alarms_by_iteration=false_alarms,finite_scene_counts=counts,
        available_error_sums=sums,total_truth_energy=energy)

def paired_interval(a,b,full,other):
    if full['successful']!=N or other['successful']!=N:return dict(status='UNDEFINED_DUE_TO_FAILURE_OR_MISSING_SCENE')
    assert [r['scene'] for r in a]==[r['scene'] for r in b]==list(range(N))
    idx=np.random.default_rng(20261204).integers(0,N,size=(10000,N))
    ae,be=[np.asarray([r['full_error_by_iteration'][-1] for r in values]) for values in [a,b]]
    ac,bc=[np.asarray([r['misses_by_iteration'][-1]+r['false_alarms_by_iteration'][-1] for r in values]) for values in [a,b]]
    db=10*np.log10(be[idx].sum(axis=1)/ae[idx].sum(axis=1))
    pp=100*(bc-ac)[idx].sum(axis=1)/(N*40)
    return dict(status='COMPLETE',resamples=10000,seed=20261204,resampling_unit='paired whole scenario',
        interval='95% percentile bootstrap; conditional on this scenario population',
        nmse_gain_db=other['nmse_150_db']-full['nmse_150_db'],nmse_gain_ci95_db=np.percentile(db,[2.5,97.5]).tolist(),
        aer_reduction_pp=other['aer_150_pct']-full['aer_150_pct'],aer_reduction_ci95_pp=np.percentile(pp,[2.5,97.5]).tolist())

def main():
    protocol=read(OUT/'PROTOCOL.json');groups={16:{},8:{}};raw={};reused=new=0
    for q,method in ARMS:
        key=f'Q{q}_{method}';p=OUT/(key+'.jsonl')
        rows=sorted([json.loads(s) for s in p.read_text(encoding='utf-8').splitlines()],key=lambda r:r['scene']) if p.exists() else []
        raw[key]=rows;c=aggregate(rows,LABELS[method]);cfg=protocol['arms'][key]['configuration']
        c['effective_settings']=dict(damping=cfg['ep']['damping'],adapt=protocol['arms'][key]['adapt'],
            first_checkpoint_sha256=cfg['first_checkpoint_sha256'],
            classifier_checkpoint_sha256=None if method=='GP_gaussian' else cfg['evidence_checkpoint_sha256'],
            second_checkpoint_sha256=cfg.get('second_checkpoint_sha256'))
        c['per_scene_jsonl']=p.name;c['jsonl_sha256']=sha(p) if p.exists() else None
        groups[q][method]=c
        reused+=sum('reused_from_100' in r for r in rows);new+=sum('reused_from_100' not in r for r in rows)
    all_curves=[c for g in groups.values() for c in g.values()]
    complete=all(c['attempted']==N for c in all_curves)
    intervals={name:paired_interval(raw[f'Q{q}_GP_full'],raw[f'Q{q}_{m}'],groups[q]['GP_full'],groups[q][m])
               for name,q,m in [('variance_implementation_Q16',16,'GP_var_second'),('classifier_Q16',16,'GP_gaussian'),('kappa_Q8',8,'GP_no_kappa')]}
    validation=read(OUT/'VALIDATION.json') if (OUT/'VALIDATION.json').exists() else None
    source_100=read(OUT.parent/'ablation_100/SUMMARY_ABLATION_100.json')
    comparison=[]
    for q,m in ARMS:
        old=(source_100['curves'] if q==16 else source_100['q8_kappa']['curves'])[m]
        current=groups[q][m]
        comparison.append(dict(Q=q,method=m,nmse_100_db=old['nmse_150_db'],nmse_500_db=current['nmse_150_db'],
            aer_100_pct=old['aer_150_pct'],aer_500_pct=current['aer_150_pct']))
    data=dict(status='COMPLETE' if complete else 'IN_PROGRESS',planned=5*N,attempted=reused+new,
        successful=sum(c['successful'] for c in all_curves),failed=sum(c['failed'] for c in all_curves),
        reused_cases=reused,new_cases=new,protocol=protocol,curves=groups[16],q8_kappa=dict(Q=8,damping=.3,curves=groups[8]),
        reuse_validation=read(OUT/'REUSE_VALIDATION.json'),validation=validation,paired_bootstrap=intervals,
        comparison_to_100=comparison,
        metric_definition=dict(nmse='10 log10(sum full-channel error energy / sum truth energy)',aer_pct=f'100 * (sum misses + sum false alarms) / ({N} * 40)'),
        per_scene_storage='All 150-step per-scenario arrays are in the five published JSONL files, identified by name and SHA-256 in each curve.',
        failure_policy='Full 500-scene metric null at any iteration with a missing sample; failures retained, no survivor-only curve.')
    write(OUT/'SUMMARY_ABLATION_500.json',data)
    fmt=lambda v:'未定义' if v is None else f'{v:.3f}'
    lines=['# 500 场景消融：Q=16 主配置与 Q=8 κ 验证','',
        f"状态：{data['status']}；成功/尝试 {data['successful']}/{data['attempted']}，异常 {data['failed']}。共2500个预定组合，复用100场景版本的{reused}个，新增推理{new}个。100场景和30场景版本均保留原样。",'',
        'NTN-TDL-D，SNR=0 dB，K=40，p=0.1，配对场景ID 0..499，base_seed=202610219100001；沿用原生成器、已知相位算子和 estimate_spatial_noise。固定150步、关闭提前停止；仅扩大样本数，没有训练、重新调参或耗时测试。','',
        '| Q | 配置 | 阻尼 | κ | 第150步 NMSE (dB) | AER (%) | 漏检 | 虚警 | 成功/尝试 | 异常 |',
        '| ---: | --- | ---: | --- | ---: | ---: | ---: | ---: | --- | ---: |']
    for q,m in ARMS:
        c=groups[q][m];s=c['effective_settings']
        lines.append(f"| {q} | {c['label']} | {s['damping']} | {'开启' if s['adapt'] else '关闭'} | {fmt(c['nmse_150_db'])} | {fmt(c['aer_150_pct'])} | {c['misses_by_iteration'][-1]} | {c['false_alarms_by_iteration'][-1]} | {c['successful']}/{c['attempted']} | {c['failed']} |")
    lines+=['','## 协议和比较含义','',
        'Q=16 GP-MP 与 Gaussian 共用 FINAL.json 的均值权重、散度方差（L_z=1、δ_FD=0.01、seed=2026102407）、阻尼0.4与κ开启；Gaussian仅将匹配分类器替换为高斯活动证据，分类器不加载、不调用。',
        '2nd-order按作者确认沿用STMP.json绑定的一阶＋二阶分数网络及匹配分类器、阻尼0.2和κ关闭。该组比较既有方差估计实现，同时包含冻结均值/分类器权重及稳定设置差异，不能把全部差值归因于方差公式。',
        'Q=8两组共用GP-MP冻结权重和分类器、阻尼0.3及其他设置，仅κ开启/关闭不同。各Q内部作配对比较；跨Q并非仅改变Q的受控试验。',
        'NMSE按总误差能量/总真值能量汇总后转dB；AER分母为500×40=20000。零AER仅表示样本内零错误。固定150步不等于每个场景均已收敛。','',
        '## 复用、环境与验证','',
        '先完成并验证100场景版本，再将五组的场景0..99全部原样复用；仅新跑100..499。继承的历史Q=16轨迹此前均完成输入、权重、噪声和逐步重放核验；其1线程与当前2线程的区别和数值核验结果保存在100场景版本。任何旧失败记录也原样保留。',
        f"当前环境：{protocol['environment']['gpu']} / {protocol['environment']['cpu']}，PyTorch {protocol['environment']['torch']}；float32/complex64网络、float64/complex128 NumPy运算，原eager后端，AMP/TF32关闭，PyTorch与BLAS各2线程。",
        f"验证状态：{validation['status'] if validation else '待完成'}。五个JSONL逐场景保存完整150步误差能量、漏检、虚警、输入哈希和异常信息；SUMMARY包含全500场景的完整曲线及JSONL哈希。最终预测和诊断记录保留本地。",'',
        '## 配对不确定性','',
        '第150步差值使用整个配对场景为重采样单位，10000次、seed=20261204，报告95%百分位bootstrap区间。正值表示完整GP-MP更好；场景内40个用户不作为独立重采样样本。区间仅描述本场景分布，不代表所有SNR、负载或信道。','',
        '| 对照 | NMSE改善 (dB) | 95%区间 (dB) | AER下降 (百分点) | 95%区间 (百分点) |',
        '| --- | ---: | --- | ---: | --- |']
    for name,c in intervals.items():
        if c['status']=='COMPLETE':
            ci=lambda a:f'[{a[0]:.3f}, {a[1]:.3f}]'
            lines.append(f"| {name} | {c['nmse_gain_db']:.3f} | {ci(c['nmse_gain_ci95_db'])} | {c['aer_reduction_pp']:.3f} | {ci(c['aer_reduction_ci95_pp'])} |")
        else:lines.append(f'| {name} | 未定义 | 存在失败或缺失场景 | 未定义 | 未定义 |')
    lines+=['','## 扩样前后','',
        '500场景版本包含原100场景，以下仅描述扩大样本后的估计变化，不把两个版本当作独立重复试验。','',
        '| Q | 配置 | 100场景 NMSE (dB) | 500场景 NMSE (dB) | 100场景 AER (%) | 500场景 AER (%) |',
        '| ---: | --- | ---: | ---: | ---: | ---: |']
    for c in comparison:
        lines.append(f"| {c['Q']} | {LABELS[c['method']]} | {fmt(c['nmse_100_db'])} | {fmt(c['nmse_500_db'])} | {fmt(c['aer_100_pct'])} | {fmt(c['aer_500_pct'])} |")
    lines+=['','## 异常记录','']
    failures=[dict(Q=q,method=m,**f) for q,m in ARMS for f in groups[q][m]['failure_records']]
    lines+=[json.dumps(f,ensure_ascii=False) for f in failures] if failures else ['没有数值异常；全部2500个组合完成150步。' if complete else '采集中，当前没有已记录数值异常。']
    lines+=['','发生异常时保留首次失败步和有限前缀；该步起该组完整500场景指标为null，绝不以成功子集替代。','',
        '## 图','',
        'ablation_combined.pdf 为3.50×2.42 in双面板矢量图：左NMSE、右第150步AER。沿用红色Q=16、橙黄色Q=8、两排图例、前两柱放大图及引线、稀疏NMSE刻度。按作者最新要求，主图五个柱均不标数值，仅在放大图内保留前两柱的精确数值；放大图范围覆盖实际数值。600 dpi预览与图形检查一并保存。原论文图及两个先前样本规模的结果均未覆盖。','']
    (OUT/'REPORT_ABLATION_500.md').write_text('\n'.join(lines),encoding='utf-8')
    print(json.dumps(dict(status=data['status'],attempted=data['attempted'],successful=data['successful'],failed=data['failed'])))

if __name__=='__main__':main()
