"""Aggregate every paired scene; never replace failed trajectories by survivor means."""
from pathlib import Path
import json,math,hashlib
OUT=Path(__file__).resolve().parent
LABELS=dict(GP_full='GP-MP（完整）',GP_no_kappa='GP-MP（关闭 κ）',GP_gaussian='GP-MP（高斯近似活动证据）',
    GP_var_second='GP-MP 方差消融：一阶＋二阶网络')
def read(p):return json.loads(p.read_text(encoding='utf-8-sig'))
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def main():
    if not (OUT/'PROTOCOL_120.json').exists():return
    protocol=read(OUT/'PROTOCOL_120.json')
    curves={}
    for method,label in LABELS.items():
        path=OUT/(method+'.jsonl')
        rows=[json.loads(s) for s in path.read_text(encoding='utf-8').splitlines()] if path.exists() else []
        assert len({r['scene'] for r in rows})==len(rows) and all(0<=r['scene']<30 for r in rows)
        nmse=[];aer=[];counts=[];numerators=[];miss=[];false=[]
        energy=sum(r['signal_energy'] for r in rows)
        for i in range(150):
            available=[r for r in rows if r['full_error_by_iteration'][i] is not None]
            error=sum(r['full_error_by_iteration'][i] for r in available)
            m=sum(r['misses_by_iteration'][i] for r in available);f=sum(r['false_alarms_by_iteration'][i] for r in available)
            counts.append(len(available));numerators.append(error)
            nmse.append(10*math.log10(max(error/energy,1e-300)) if len(available)==30 else None)
            aer.append(100*(m+f)/(40*30) if len(available)==30 else None)
            miss.append(m if len(available)==30 else None);false.append(f if len(available)==30 else None)
        failures=[dict(scene=r['scene'],first_failure_iteration=r['failure_iteration'],error=r['error']) for r in rows if r['status']=='FAILED']
        cfg=protocol['shared_score_configuration'] if method.startswith('GP_var_') else protocol['GP_configuration']
        effective=dict(damping=.3,adapt=method!='GP_no_kappa',
            first_checkpoint_sha256=cfg['first_checkpoint_sha256'],
            classifier_checkpoint_sha256=None if method=='GP_gaussian' else cfg['evidence_checkpoint_sha256'],
            second_checkpoint_sha256=cfg['second_checkpoint_sha256'] if method=='GP_var_second' else None,
            activity_evidence='gaussian_site' if method=='GP_gaussian' else 'learned_density_ratio')
        curves[method]=dict(label=label,effective_settings=effective,attempted=len(rows),successful=sum(r['status']=='COMPLETE' for r in rows),
            failed=len(failures),failure_records=failures,failure_rate_pct=100*len(failures)/len(rows) if rows else None,
            x=list(range(1,151)),nmse_db=nmse,aer_pct=aer,nmse_150_db=nmse[-1],aer_150_pct=aer[-1],
            misses_by_iteration=miss,false_alarms_by_iteration=false,finite_scene_counts=counts,
            available_error_sums=numerators,total_truth_energy=energy,
            above_30_db_iterations=[i+1 for i,x in enumerate(nmse) if x is not None and x>30],
            jsonl_sha256=sha(path) if path.exists() else None,per_scene=rows)
    complete=all(c['attempted']==30 for c in curves.values())
    validation=read(OUT/'VALIDATION.json') if (OUT/'VALIDATION.json').exists() else None
    env=protocol['environment']
    data=dict(status='COMPLETE' if complete else 'IN_PROGRESS',attempted=sum(c['attempted'] for c in curves.values()),
        planned=120,protocol=protocol,curves=curves,validation=validation,
        failure_policy='Full 30-scene aggregate is null at any step missing a scene; all finite prefixes and exception records retained.',
        cleanup=read(OUT/'OLD_Q8_DELETION_STATUS.json'))
    (OUT/'SUMMARY_CONVERGENCE_Q8.json').write_text(json.dumps(data,ensure_ascii=False,indent=2,allow_nan=False),encoding='utf-8')
    fmt=lambda x:'未定义' if x is None else f'{x:.3f}'
    lines=['# Q=8：κ、方差估计方式与分类器消融','',
        f"状态：{data['status']}；已尝试 {data['attempted']}/120；数值异常 {sum(c['failed'] for c in curves.values())}。",'',
        'NTN-TDL-D，SNR=0 dB，K=40，p=0.1，Q=8；配对场景0..29，base_seed=202610219100001。已知相位算子，所有配置使用 estimate_spatial_noise。',
        '所有配置阻尼0.3、固定150步、min_iterations=1、tol=5e-4；convergence_patience=151使提前停止不可能触发。其余停止与稳定性规则沿用公共容差协议，不训练、不修改冻结实现及配置。',
        f"环境：{env['gpu']} / {env['cpu']}，PyTorch {env['torch']}；网络float32/complex64、NumPy线性代数float64/complex128；eager、AMP/TF32关闭、PyTorch与BLAS各2线程。无耗时比较。",'',
        '## 三项对照及解释范围','',
        '| 检验因素 | 对照 | 保持相同 |',
        '| --- | --- | --- |',
        '| κ | 完整 GP-MP / 关闭 κ | FINAL.json均值权重、散度方差、匹配分类器及全部其他设置 |',
        '| 分类器 | 完整 GP-MP / 高斯近似活动证据 | FINAL.json均值权重、散度方差、κ开启及全部其他设置 |',
        '| 方差估计方案 | 完整 GP-MP / 现有一阶＋二阶网络 | 相同场景、噪声估计、κ开启、阻尼0.3及迭代预算 |','',
        '按作者确认，方差消融直接比较完整GP-MP的单均值网络＋散度方差与现有一阶＋二阶网络方差方案，不增加独立散度对照。后者使用STMP.json绑定的一阶、二阶和匹配分类器；前者使用FINAL.json绑定的均值网络和匹配分类器。这是两种现有方差估计实现方案的对照，冻结均值/分类器权重也随方案变化，不能把全部差值严格归因于方差公式本身。两组κ均开启。',
        '散度采用同一 Rademacher 中心差分：L_z=1、δ_FD=0.01、seed=2026102407。高斯活动证据复用 receiver.stmp_ablation.denoiser.Denoiser；不加载或调用活动分类器。',
        'κ开/关固定同一阻尼用于控制变量；本实验不声称关闭κ后已经重新优化了其最佳阻尼。', '',
        '## 第150步汇总','',
        '| 配置 | NMSE (dB) | AER (%) | 漏检 | 虚警 | 完成150步/尝试 | 异常数 | 首次异常场景ID@步数 |',
        '| --- | ---: | ---: | ---: | ---: | --- | ---: | --- |']
    for c in curves.values():
        failures='无' if not c['failure_records'] else '; '.join(f"{r['scene']}@{r['first_failure_iteration']}" for r in c['failure_records'])
        mc='—' if c['misses_by_iteration'][-1] is None else str(c['misses_by_iteration'][-1])
        fc='—' if c['false_alarms_by_iteration'][-1] is None else str(c['false_alarms_by_iteration'][-1])
        lines.append(f"| {c['label']} | {fmt(c['nmse_150_db'])} | {fmt(c['aer_150_pct'])} | {mc} | {fc} | {c['successful']}/{c['attempted']} | {c['failed']} | {failures} |")
    lines += ['',
        'NMSE(i)=10log10(Σ全30场景完整信道误差能量/Σ全30场景真值能量)，不平均dB；AER=(总漏检+总虚警)/(30×40)。真值仅供外部评分。',
        '数值异常保留首次失败步及有限前缀；该步起完整30场景指标为null，不用成功子集代替。达到150步只代表完成固定预算，不意味着已经收敛。',
        'PDF为3.50×2.42 in单面板，纵轴[-15,30] dB；超过上界的曲线仅在显示时裁剪，JSON保留原值。字体、字号、线宽、网格、图例沿用正文绘图风格。',
        f"验证状态：{validation['status'] if validation else '待完成'}。冻结资产、Q16报告/汇总和原paper/figures/convergence.pdf均保留。",'',
        '旧Q8数据清理：用户已授权删除，但递归删除命令被自动审批策略拦截（blocked by policy）；两个旧目录仍在。本实验不读取或复用它们。','']
    (OUT/'REPORT_CONVERGENCE_Q8.md').write_text('\n'.join(lines),encoding='utf-8')
    print(json.dumps(dict(status=data['status'],attempted=data['attempted'],failed=sum(c['failed'] for c in curves.values()))))
if __name__=='__main__':main()
