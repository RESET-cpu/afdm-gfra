"""Aggregate all paired scenarios without silently dropping failures."""
from pathlib import Path
import json, math, hashlib
import numpy as np

OUT = Path(__file__).resolve().parent
ARMS = [(16,'GP_full'),(16,'GP_var_second'),(16,'GP_gaussian'),(8,'GP_full'),(8,'GP_no_kappa')]
LABELS = dict(GP_full='GP-MP', GP_var_second='2nd-order', GP_gaussian='Gaussian', GP_no_kappa='κ off')
def read(p): return json.loads(p.read_text(encoding='utf-8-sig'))
def sha(p): return hashlib.sha256(p.read_bytes()).hexdigest()
def write(p,d): p.write_text(json.dumps(d,ensure_ascii=False,indent=2,allow_nan=False),encoding='utf-8')

def aggregate(rows,label):
    assert len({r['scene'] for r in rows}) == len(rows)
    assert all(0 <= r['scene'] < 100 for r in rows)
    energy = math.fsum(r['signal_energy'] for r in rows)
    nmse,aer,misses,false_alarms,counts,sums = [],[],[],[],[],[]
    for i in range(150):
        available = [r for r in rows if r['full_error_by_iteration'][i] is not None]
        error = math.fsum(r['full_error_by_iteration'][i] for r in available)
        miss = sum(r['misses_by_iteration'][i] for r in available)
        false = sum(r['false_alarms_by_iteration'][i] for r in available)
        full = len(available) == 100
        counts.append(len(available)); sums.append(error)
        nmse.append(10*math.log10(error/energy) if full else None)
        aer.append(100*(miss+false)/4000 if full else None)
        misses.append(miss if full else None); false_alarms.append(false if full else None)
    failures = [dict(scene=r['scene'],first_failure_iteration=r['failure_iteration'],error=r['error'])
                for r in rows if r['status']=='FAILED']
    return dict(label=label,attempted=len(rows),successful=sum(r['status']=='COMPLETE' for r in rows),
        failed=len(failures),failure_records=failures,failure_rate_pct=100*len(failures)/len(rows) if rows else None,
        x=list(range(1,151)),nmse_db=nmse,aer_pct=aer,nmse_150_db=nmse[-1],aer_150_pct=aer[-1],
        misses_by_iteration=misses,false_alarms_by_iteration=false_alarms,finite_scene_counts=counts,
        available_error_sums=sums,total_truth_energy=energy,per_scene=rows)

def paired_interval(full,other):
    if full['successful'] != 100 or other['successful'] != 100: return dict(status='UNDEFINED_DUE_TO_FAILURE_OR_MISSING_SCENE')
    a,b = full['per_scene'],other['per_scene']
    assert [r['scene'] for r in a] == [r['scene'] for r in b] == list(range(100))
    idx = np.random.default_rng(20261204).integers(0,100,size=(10000,100))
    ae,be = [np.asarray([r['full_error_by_iteration'][-1] for r in rows]) for rows in [a,b]]
    ac,bc = [np.asarray([r['misses_by_iteration'][-1]+r['false_alarms_by_iteration'][-1] for r in rows]) for rows in [a,b]]
    db = 10*np.log10(be[idx].sum(axis=1)/ae[idx].sum(axis=1))
    pp = 100*(bc-ac)[idx].sum(axis=1)/4000
    return dict(status='COMPLETE',resamples=10000,seed=20261204,resampling_unit='paired whole scenario',
        interval='95% percentile bootstrap; conditional on this scenario population',
        nmse_gain_db=other['nmse_150_db']-full['nmse_150_db'],nmse_gain_ci95_db=np.percentile(db,[2.5,97.5]).tolist(),
        aer_reduction_pp=other['aer_150_pct']-full['aer_150_pct'],aer_reduction_ci95_pp=np.percentile(pp,[2.5,97.5]).tolist())

def main():
    protocol = read(OUT/'PROTOCOL.json')
    groups = {16:{},8:{}}
    reused = new = 0
    for q,method in ARMS:
        key = f'Q{q}_{method}'; p = OUT/(key+'.jsonl')
        rows = sorted([json.loads(s) for s in p.read_text(encoding='utf-8').splitlines()],key=lambda r:r['scene']) if p.exists() else []
        c = aggregate(rows,LABELS[method]); cfg = protocol['arms'][key]['configuration']
        c['effective_settings'] = dict(damping=cfg['ep']['damping'],adapt=protocol['arms'][key]['adapt'],
            first_checkpoint_sha256=cfg['first_checkpoint_sha256'],
            classifier_checkpoint_sha256=None if method=='GP_gaussian' else cfg['evidence_checkpoint_sha256'],
            second_checkpoint_sha256=cfg.get('second_checkpoint_sha256'))
        c['jsonl_sha256'] = sha(p) if p.exists() else None
        groups[q][method] = c
        reused += sum('reused_from' in r for r in rows); new += sum('reused_from' not in r for r in rows)
    all_curves = [c for group in groups.values() for c in group.values()]
    complete = all(c['attempted']==100 for c in all_curves)
    intervals = {name:paired_interval(groups[q]['GP_full'],groups[q][m]) for name,q,m in
                 [('variance_implementation_Q16',16,'GP_var_second'),('classifier_Q16',16,'GP_gaussian'),('kappa_Q8',8,'GP_no_kappa')]}
    validation = read(OUT/'VALIDATION.json') if (OUT/'VALIDATION.json').exists() else None
    data = dict(status='COMPLETE' if complete else 'IN_PROGRESS',planned=500,attempted=reused+new,
        successful=sum(c['successful'] for c in all_curves),failed=sum(c['failed'] for c in all_curves),
        reused_cases=reused,new_cases=new,protocol=protocol,curves=groups[16],q8_kappa=dict(Q=8,damping=.3,curves=groups[8]),
        reuse_validation=read(OUT/'REUSE_VALIDATION.json'),validation=validation,paired_bootstrap=intervals,
        metric_definition=dict(nmse='10 log10(sum full-channel error energy / sum truth energy)',aer_pct='100 * (sum misses + sum false alarms) / (100 * 40)'),
        failure_policy='Full 100-scene metric null at any iteration with a missing sample; failures retained, no survivor-only curve.')
    write(OUT/'SUMMARY_ABLATION_100.json',data)
    fmt = lambda v: '未定义' if v is None else f'{v:.3f}'
    lines = ['# 100 场景消融：Q=16 主配置与 Q=8 κ 验证','',
        f"状态：{data['status']}；成功/尝试 {data['successful']}/{data['attempted']}，异常 {data['failed']}。共500个预定组合，复用{reused}个，新增推理{new}个。原30场景目录及图表保持原样。",'',
        'NTN-TDL-D，SNR=0 dB，K=40，p=0.1，配对场景ID 0..99，base_seed=202610219100001；沿用原生成器、已知相位算子与 estimate_spatial_noise。固定150次迭代、关闭提前停止；没有训练或耗时测试。','',
        '| Q | 配置 | 阻尼 | κ | 第150步 NMSE (dB) | AER (%) | 漏检 | 虚警 | 成功/尝试 | 异常 |',
        '| ---: | --- | ---: | --- | ---: | ---: | ---: | ---: | --- | ---: |']
    for q,m in ARMS:
        c=groups[q][m]; s=c['effective_settings']
        lines.append(f"| {q} | {c['label']} | {s['damping']} | {'开启' if s['adapt'] else '关闭'} | {fmt(c['nmse_150_db'])} | {fmt(c['aer_150_pct'])} | {c['misses_by_iteration'][-1]} | {c['false_alarms_by_iteration'][-1]} | {c['successful']}/{c['attempted']} | {c['failed']} |")
    lines += ['', '## 协议和比较含义','',
        'Q=16 的 GP-MP 与 Gaussian 使用同一 FINAL.json 均值权重、散度方差（L_z=1、δ_FD=0.01、seed=2026102407）、阻尼0.4和κ开启；Gaussian只用高斯活动证据替换匹配分类器，分类器不加载或调用。',
        '2nd-order沿用已确认的一阶＋二阶分数网络及匹配分类器（STMP.json绑定），阻尼0.2、κ关闭。它是既有方差估计实现的对照，同时涉及均值/分类器权重和稳定配置差异，不能把全部性能差值归因于方差公式。',
        'Q=8 两组同为 GP-MP，阻尼0.3、冻结权重和其他设置完全相同，仅κ开启/关闭不同。比较在各Q内部配对进行，跨Q的曲线不构成只改变Q的受控试验。',
        'NMSE先合计误差与真值能量再转dB；每组AER分母为100×40=4000，漏检和虚警分列。零AER仅表示样本内零错误。固定150步不等于所有场景已收敛。','',
        '## 复用、环境与验证','',
        '前30个场景的150个组合直接保留原始逐步统计；另复用归档中Q=16 GP-MP与2nd-order场景30..49共40份300步轨迹的真实前150步。所有额外轨迹逐一核对文件哈希、主SNR输入、权重、噪声估计和推理设置。没有补齐已提前停止的轨迹、插值或挑选有利场景。',
        '历史Q=16轨迹使用1个CPU/BLAS线程；新推理使用2线程。除原场景0重放验证外，本轮两种接收机均额外重放场景30的完整150步，并核对逐步NMSE与漏检/虚警。重放不替换原始轨迹，具体误差见 REUSE_VALIDATION.json。',
        f"环境：{protocol['environment']['gpu']} / {protocol['environment']['cpu']}，PyTorch {protocol['environment']['torch']}；float32/complex64网络、float64/complex128 NumPy运算，原eager后端，AMP/TF32关闭，PyTorch和BLAS各2线程。",
        f"验证：{validation['status'] if validation else '待完成'}。保留全部逐步数组、输入哈希、失败记录及JSONL断点；原30场景结果、冻结资产和 paper/figures/convergence.pdf 不修改。",'',
        '## 配对不确定性','',
        '以下为第150步差值，以整个配对场景为重采样单位、10000次重采样、固定seed=20261204的95%百分位bootstrap区间；正值表示完整GP-MP更好。场景内40个用户不当作独立重采样样本。区间用于本场景分布下的描述，不代表所有SNR、负载或信道。','',
        '| 对照 | NMSE改善 (dB) | 95%区间 (dB) | AER下降 (百分点) | 95%区间 (百分点) |',
        '| --- | ---: | --- | ---: | --- |']
    for name,c in intervals.items():
        if c['status']=='COMPLETE':
            ci=lambda a:f'[{a[0]:.3f}, {a[1]:.3f}]'
            lines.append(f"| {name} | {c['nmse_gain_db']:.3f} | {ci(c['nmse_gain_ci95_db'])} | {c['aer_reduction_pp']:.3f} | {ci(c['aer_reduction_ci95_pp'])} |")
        else: lines.append(f'| {name} | 未定义 | 存在失败或缺失场景 | 未定义 | 未定义 |')
    lines += ['', '## 异常记录','']
    failures=[dict(Q=q,method=m,**f) for q,m in ARMS for f in groups[q][m]['failure_records']]
    lines += [json.dumps(f,ensure_ascii=False) for f in failures] if failures else ['没有数值异常；全部500个组合均完成150步。' if complete else '采集中；当前没有已记录数值异常。']
    lines += ['', '任何异常保留首次失败步及有限前缀，从该步起该组的完整100场景指标为null，绝不以成功子集替代。','',
        '## 图','',
        'ablation_combined.pdf 为3.50×2.42 in双面板矢量图，左NMSE、右第150步AER。沿用已确认的红色Q=16、橙黄色Q=8、两排图例、柱顶短标签和前两柱放大图及引线；左轴稀疏刻度保留。放大图纵轴按本批实际数值覆盖全部柱顶。提供600 dpi预览，图形验证见PLOT_VALIDATION.json。','']
    (OUT/'REPORT_ABLATION_100.md').write_text('\n'.join(lines),encoding='utf-8')
    print(json.dumps(dict(status=data['status'],attempted=data['attempted'],successful=data['successful'],failed=data['failed'])))

if __name__ == '__main__': main()
