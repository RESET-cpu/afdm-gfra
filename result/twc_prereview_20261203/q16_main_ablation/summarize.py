"""Full-batch Q16 curves and independent Q8 kappa evidence, from saved rows."""
from pathlib import Path
import json, math, hashlib

OUT = Path(__file__).resolve().parent
Q8 = OUT.parent / 'q8_three_factor_ablation'
METHODS = ['GP_full', 'GP_var_second', 'GP_gaussian']
LABELS = dict(GP_full='GP-MP（完整）', GP_var_second='GP-MP 方差方案：一阶＋二阶网络',
              GP_gaussian='GP-MP（高斯活动证据）', GP_no_kappa='GP-MP（关闭 κ）')
def read(p): return json.loads(p.read_text(encoding='utf-8-sig'))
def sha(p): return hashlib.sha256(p.read_bytes()).hexdigest()


def aggregate(rows, label):
    assert len({r['scene'] for r in rows}) == len(rows)
    assert all(0 <= r['scene'] < 30 for r in rows)
    energy = sum(r['signal_energy'] for r in rows)
    nmse, aer, misses, false_alarms, counts, sums = [], [], [], [], [], []
    for i in range(150):
        available = [r for r in rows if r['full_error_by_iteration'][i] is not None]
        error = sum(r['full_error_by_iteration'][i] for r in available)
        miss = sum(r['misses_by_iteration'][i] for r in available)
        false = sum(r['false_alarms_by_iteration'][i] for r in available)
        full = len(available) == 30
        counts.append(len(available)); sums.append(error)
        nmse.append(10*math.log10(error/energy) if full else None)
        aer.append(100*(miss+false)/(30*40) if full else None)
        misses.append(miss if full else None); false_alarms.append(false if full else None)
    failures = [dict(scene=r['scene'], first_failure_iteration=r['failure_iteration'], error=r['error'])
                for r in rows if r['status'] == 'FAILED']
    return dict(label=label, attempted=len(rows), successful=sum(r['status']=='COMPLETE' for r in rows),
                failed=len(failures), failure_records=failures,
                failure_rate_pct=100*len(failures)/len(rows) if rows else None,
                x=list(range(1,151)), nmse_db=nmse, aer_pct=aer,
                nmse_150_db=nmse[-1], aer_150_pct=aer[-1],
                misses_by_iteration=misses, false_alarms_by_iteration=false_alarms,
                finite_scene_counts=counts, available_error_sums=sums, total_truth_energy=energy, per_scene=rows)


def table(curves):
    fmt = lambda x: '未定义' if x is None else f'{x:.3f}'
    lines = ['| 配置 | 阻尼 | κ | 第150步 NMSE (dB) | AER (%) | 漏检 | 虚警 | 完成/尝试 | 异常 |',
             '| --- | ---: | --- | ---: | ---: | ---: | ---: | --- | ---: |']
    for c in curves.values():
        s = c['effective_settings']
        miss, false = c['misses_by_iteration'][-1], c['false_alarms_by_iteration'][-1]
        lines.append(f"| {c['label']} | {s['damping']} | {'开启' if s['adapt'] else '关闭'} | {fmt(c['nmse_150_db'])} | {fmt(c['aer_150_pct'])} | {miss if miss is not None else '—'} | {false if false is not None else '—'} | {c['successful']}/{c['attempted']} | {c['failed']} |")
    return lines


def main():
    protocol = read(OUT / 'PROTOCOL.json')
    curves = {}
    for method in METHODS:
        p = OUT / (method+'.jsonl')
        rows = [json.loads(s) for s in p.read_text(encoding='utf-8').splitlines()] if p.exists() else []
        c = aggregate(rows, LABELS[method])
        cfg = protocol['second_score_configuration'] if method == 'GP_var_second' else protocol['GP_configuration']
        c['effective_settings'] = dict(damping=cfg['ep']['damping'], adapt=protocol['adapt'][method],
            first_checkpoint_sha256=cfg['first_checkpoint_sha256'],
            classifier_checkpoint_sha256=None if method=='GP_gaussian' else cfg['evidence_checkpoint_sha256'],
            second_checkpoint_sha256=cfg.get('second_checkpoint_sha256'))
        c['jsonl_sha256'] = sha(p) if p.exists() else None
        curves[method] = c
    q8 = read(Q8 / 'SUMMARY_CONVERGENCE_Q8.json')
    kappa = {m: q8['curves'][m] for m in ['GP_full', 'GP_no_kappa']}
    for m, c in kappa.items():
        check = aggregate(c['per_scene'], LABELS[m])
        for key in ['nmse_db', 'aer_pct', 'misses_by_iteration', 'false_alarms_by_iteration']:
            assert check[key] == c[key]
        assert c['effective_settings']['damping'] == .3 and c['failed'] == 0
    complete = all(c['attempted'] == 30 for c in curves.values())
    validation = read(OUT / 'VALIDATION.json') if (OUT / 'VALIDATION.json').exists() else None
    data = dict(status='COMPLETE' if complete else 'IN_PROGRESS', protocol=protocol,
        planned=90, attempted=sum(c['attempted'] for c in curves.values()), curves=curves,
        reused_q16_cases=60, new_q16_cases=curves['GP_gaussian']['attempted'],
        q8_kappa=dict(source='../q8_three_factor_ablation/SUMMARY_CONVERGENCE_Q8.json',
            source_sha256=sha(Q8/'SUMMARY_CONVERGENCE_Q8.json'), Q=8, damping=.3, curves=kappa),
        reuse_validation=read(OUT/'REUSE_VALIDATION.json'), validation=validation,
        metric_definition=dict(nmse='10 log10(sum full-channel error energy / sum truth energy)',
            aer_pct='100 * (sum misses + sum false alarms) / (30 * 40)'),
        failure_policy='Full 30-scene metric is null at any step with a missing sample. No survivor-only aggregate.')
    (OUT/'SUMMARY_Q16_MAIN.json').write_text(json.dumps(data, ensure_ascii=False, indent=2, allow_nan=False), encoding='utf-8')
    lines = ['# Q=16 主消融与 Q=8 κ 验证', '',
        f"状态：{data['status']}；Q=16 已完成采集 {data['attempted']}/90，复用60份旧逐步轨迹，补采高斯活动证据30份；Q=8复用60份已完成轨迹。", '',
        '场景：NTN-TDL-D，SNR=0 dB，K=40，p=0.1，场景ID 0..29，base_seed=202610219100001。已知相位，统一 estimate_spatial_noise。固定150步、关闭提前停止；每步统计全30场景完整信道误差能量、漏检和虚警。真值仅供外部评分。', '',
        '## Q=16：主配置下的方差方案与分类器对照', '', *table(curves), '',
        '完整GP-MP及高斯活动证据组绑定FINAL.json的均值权重，散度估计L_z=1、δ_FD=0.01、seed=2026102407，阻尼0.4且κ开启。高斯组只替换活动证据计算，均值/方差模块保持相同，分类器不加载、不调用。',
        '一阶＋二阶方差方案按作者确认直接复用STMP.json的两个分数网络及其匹配分类器，阻尼0.2、κ关闭。图中作为GP-MP方差方案对照展示；该比较同时包含冻结均值/分类器权重及各自稳定阻尼/κ设置的差异，因此反映完整实现方案的差异，不将差值全部归因于方差公式。', '',
        '## Q=8：低导频条件下单独验证 κ', '', *table(kappa), '',
        '两组均为同一完整GP-MP、相同冻结权重和分类器、散度估计、阻尼0.3及150步预算，仅adapt=True/False不同。数据原样复用q8_three_factor_ablation中的GP_full与GP_no_kappa，不补测耗时。Q16与Q8使用不同阻尼，分别在各Q内部作配对比较，不把两组数据解释为只改变Q的受控试验。', '',
        '## 数据复用及验证', '',
        '旧Fig.5的GP-MP与一阶＋二阶网络各30个场景原本均固定运行300步，本次严格截取实际记录的前150步。逐一验证60份结果/轨迹哈希、输入与主SNR场景一致、权重绑定、已知相位、噪声估计、阻尼和κ设置；没有插值、补齐或按结果挑选场景。',
        '旧轨迹使用1个CPU/BLAS线程；新采集使用2线程。两种复用接收机各用当前环境完整重放场景0的150步，最大逐步NMSE差异分别为'+
            f"{data['reuse_validation']['replay']['GP_full']['max_abs_nmse_difference_db']:.8f} dB和{data['reuse_validation']['replay']['GP_var_second']['max_abs_nmse_difference_db']:.8f} dB，逐步漏检/虚警数完全一致。重放仅用于数值核验，不替换旧结果。", 
        f"当前环境：{protocol['environment']['gpu']} / {protocol['environment']['cpu']}，PyTorch {protocol['environment']['torch']}；float32/complex64网络、float64/complex128 NumPy线性代数，eager，AMP/TF32关闭，PyTorch与BLAS各2线程。没有耗时结论。", '',
        'NMSE按总误差能量/总真值能量汇总后转dB；AER分母为30×40=1200。零AER表示这1200个判决中观测到零错误，不表示真实错误率为零。完成150步不等同于已经收敛。出现数值异常时保留首次失败步、场景ID和有限前缀，该步起完整30场景指标为null。',
        f"验证状态：{validation['status'] if validation else '待完成'}。原Q16 REPORT.md/SUMMARY.json、冻结资产、旧Q8新批次结果及paper/figures/convergence.pdf保持原样。", '',
        '## 图与稿件使用范围', '',
        '`ablation_combined.pdf`：3.50×2.42 in双面板矢量图，整体尺寸与两个主坐标框宽高/位置对齐现有Fig.6。左侧同时显示Q16三条和Q8两条NMSE曲线，右侧按Q分组显示五个第150步AER柱。按作者后续要求，Q16统一为红色、Q8统一为橙黄色，同Q内用线型/柱纹区分方案。底部图例第一排为Q16（GP-MP、2nd-order、Gaussian），第二排为Q8（GP-MP、κ off），完整GP-MP上下对齐。2nd-order表示现有一阶＋二阶网络方差方案，Gaussian表示高斯活动证据，κ off表示关闭κ校准。柱顶数字横排，使用6.5 pt短标签；前两个Q16柱在局部放大图中单独显示，纵轴为AER百分数[0,0.12]，用虚线选框和两条引线对应主图前两个柱。右图只保留Q分组文字，主图与子窗的横轴刻度线均隐藏，子窗不再显示1、2索引。显示标签四舍五入，JSON与汇总表保留原始统计。Times New Roman/STIX及正文统一轴字号、边框、网格；提供600 dpi预览。旧7英寸两图仅留作本地排版草稿，不作为此次上传结果。',
        '这些图可供作者选择替换正文收敛图和分类器消融展示，但本批次未修改论文。新Q16图是单SNR、30场景的组件对照，不覆盖旧活动证据表的6个SNR与两类接收机，也不覆盖旧Fig.5与Off-grid SBL的收敛比较；采用新图时应相应调整正文论断，并保留旧表作为补充证据。', '',
        '清理状态沿用上一批记录：两个更早的Q8目录删除命令曾被自动审批拦截（blocked by policy），仍保留在本地。本批次不读取它们；复用的是已完成并上传的q8_three_factor_ablation。', '']
    (OUT/'REPORT_Q16_MAIN.md').write_text('\n'.join(lines), encoding='utf-8')
    print(json.dumps(dict(status=data['status'], attempted=data['attempted'], final={m:[c['nmse_150_db'],c['aer_150_pct']] for m,c in curves.items()})))


if __name__ == '__main__': main()
