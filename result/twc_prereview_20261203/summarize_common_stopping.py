"""Aggregate only this directory's complete JSONL records; never read old scores."""
import sys
sys.dont_write_bytecode=True
from pathlib import Path
import json, math, statistics, collections, hashlib
OUT=Path(__file__).resolve().parent
A=['GP_MP','GP_MP_PE','STMP','gnn','offgrid7','offgrid13','offgrid25','gamp','somp']
B=['GP_MP','GP_noadapt','ST_div_adapt','ST_div_noadapt','STMP']
LABELS=dict(GP_MP='GP-MP',GP_MP_PE='GP-MP-PE',STMP='Adapted STMP',gnn='GNN-ASPL',
 offgrid7='Off-grid SBL (7)',offgrid13='Off-grid SBL (13)',offgrid25='Off-grid SBL (25)',gamp='GAMP-SBL',somp='SOMP',
 GP_noadapt='B. GP-MP w/o κ',ST_div_adapt='C. STMP + Div. var. + κ',ST_div_noadapt='D. STMP + Div. var. (w/o κ)')
TASKS=[(m,16) for m in A]+[(m,16) for m in B if m not in A]+[('GP_L2',16),('GP_L4',16)]
def read(p):return json.loads(p.read_text(encoding='utf-8'))
def stats(values):
 return dict(mean=statistics.mean(values),std=statistics.stdev(values) if len(values)>1 else 0.,median=statistics.median(values)) if values else None
def aggregate(m,q):
 p=(OUT/'normal_stopping' if m in ('GP_MP','GP_MP_PE','STMP','GP_noadapt','ST_div_adapt','ST_div_noadapt','GP_L2','GP_L4') else OUT)/f'{m}_Q{q}.jsonl'
 rows=[json.loads(line) for line in p.read_text(encoding='utf-8').splitlines()] if p.exists() else []
 ids=[r['scene'] for r in rows];assert len(ids)==len(set(ids)) and all(i in range(100) for i in ids)
 success=[r for r in rows if r['status']=='COMPLETE'];failed=[r for r in rows if r['status']!='COMPLETE']
 n=len(success)
 total=lambda k:sum(r['metrics'][k] for r in success)
 return dict(method=m,Q=q,attempted=len(rows),successful=n,failed=len(failed),complete=sorted(ids)==list(range(100)),
   missing_scenes=sorted(set(range(100))-set(ids)),failure_scenes=[r['scene'] for r in failed],
   failure_reasons=dict(collections.Counter(r['error'] for r in failed)),
   time_ms=stats([r['seconds']*1000 for r in success]),
   phase_time_ms=stats([r['phase_seconds']*1000 for r in success if r.get('phase_seconds') is not None]),
   mp_time_ms=stats([r['mp_seconds']*1000 for r in success if r.get('mp_seconds') is not None]),
   mean_iterations=statistics.mean(r['iterations'] for r in success) if n else None,
   converged_only_mean_iterations=statistics.mean([r['iterations'] for r in success if r['stopping_reason'] not in ('MAX_ITERATIONS','fixed_unfolding_depth')]) if any(r['stopping_reason'] not in ('MAX_ITERATIONS','fixed_unfolding_depth') for r in success) else None,
   I_max=success[0]['I_max'] if n else None,
   hit_cap_count=sum(r['hit_cap'] is True for r in success),
   hit_cap_pct=100*sum(r['hit_cap'] is True for r in success)/n if n and m!='gnn' else None,
   stopping_reasons=dict(collections.Counter(r['stopping_reason'] for r in success)),
   nmse_db=10*math.log10(total('full_error')/total('signal_energy')) if n else None,
   aer_pct=100*(total('misses')+total('false_alarms'))/(40*n) if n else None,
   sums={k:total(k) for k in ('full_error','signal_energy','misses','false_alarms','active','inactive')},
   device=success[0]['device'] if n else None,
   jsonl_sha256=hashlib.sha256(p.read_bytes()).hexdigest() if p.exists() else None)
def fmt(x,d=3):return '—' if x is None else f'{x:.{d}f}'
def table(headers,rows):return '\n'.join(['| '+' | '.join(headers)+' |','| '+' | '.join(['---']*len(headers))+' |']+['| '+' | '.join(map(str,r))+' |' for r in rows])
def main():
 data={f'{m}_Q{q}':aggregate(m,q) for m,q in TASKS}
 done=all(r['complete'] for r in data.values())
 summary=dict(status='COMPLETE' if done else 'IN_PROGRESS',planned_unique_cases=1400,attempted=sum(r['attempted'] for r in data.values()),
  scope_revision=read(OUT/'SCOPE_COMMON_STOPPING.json'),protocol=read(OUT/'normal_stopping/PROTOCOL_COMMON_TOLERANCE.json') if (OUT/'normal_stopping/PROTOCOL_COMMON_TOLERANCE.json').exists() else None,
  results=data,asset_integrity_verified=(OUT/'normal_stopping/ASSETS_AFTER.json').exists(),
  reuse=dict(A_GP_MP='GP_MP_Q16',B_Q16_A='GP_MP_Q16',Lz1='GP_MP_Q16',A_STMP='STMP_Q16',B_Q16_E='STMP_Q16'))
 lines=['# TWC prereview experiments — 2026-12-03','',f"状态：{summary['status']}；独立运行完成 {summary['attempted']}/1400 个方法–场景组合。",'']
 if summary['protocol']:
  env=summary['protocol']['environment']
  lines += [f"硬件：{env['gpu']}；{env['cpu']}。PyTorch {env['torch']}，CUDA {env['cuda']}。",
   '神经网络 float32（GP-MP 内部复数算子 complex64）；NumPy/SciPy 线性计算 float64/complex128。关闭 AMP/TF32，PyTorch 与 BLAS 各 2 线程，原 eager 后端。',
   'NTN-TDL-D，SNR=0 dB，K=40，p=0.1；场景 ID 0..99，seed=202610219100001+ID。按原生成器的非空活动条件采样，接收机使用生成器给出的条件边缘活动概率。',
   '所有方法调用 estimate_spatial_noise；GAMP-SBL 与 Off-grid SBL 保留主 SNR 实验的内部 Gamma MAP 噪声更新以及冻结的活动判决规则。除 GP-MP-PE 外均提供已知相位算子。',
   '每个 GPU 方法及 Q 设置正式计时前完成 5 次独立场景 warmup；每次推理前后 CUDA synchronize。单块时间包含噪声估计、接收机初始化、迭代及活动判决，不含模型加载、场景生成、评分和结果存盘。GP-MP-PE 前端时间为总时间减去独立测量的条件 MP 时间，含噪声估计、相位搜索及算子组装。',
   'NMSE = 10 log10(Σ全信道平方误差 / Σ真值信道能量)，AER = 100×(Σ漏检+Σ虚警)/(40×场景数)。时间标准差采用 ddof=1。平均迭代数包含收敛和触顶的成功返回场景，不能解释为全部均已收敛。GNN-ASPL 是固定展开层数，触顶比例不适用。','']
 lines += ['作者后续取消 Q=8，取消神经接收机的最低迭代限制，并统一公共收敛容差为5e-4；本报告使用自然停止的新 GPU 结果及原 CPU 基线。最新范围见 SCOPE_COMMON_STOPPING.json；旧结果完整保留于原目录和 REPORT.minimum_iterations.md。','','## 实验 A：Q=16 实测单块时间','']
 rows=[]
 for m in A:
  r=data[f'{m}_Q16'];t=r['time_ms'] or {};label=LABELS[m]
  rows.append([label,r['device'] or '—',f"{fmt(t.get('mean'))} ± {fmt(t.get('std'))}",fmt(t.get('median')),fmt(r['mean_iterations'],2),fmt(r['hit_cap_pct'],1),fmt(r['nmse_db']),fmt(r['aer_pct']),f"{r['successful']}/{r['attempted']}"])
  if m=='GP_MP_PE':
   for k,title in [('phase_time_ms','↳ 相位前端'),('mp_time_ms','↳ MP 迭代')]:
    t=r[k] or {};rows.append([title,'CPU' if k=='phase_time_ms' else 'GPU + CPU',f"{fmt(t.get('mean'))} ± {fmt(t.get('std'))}",fmt(t.get('median')),'—','—','—','—','—'])
 lines += [table(['方法','设备','单块 mean ± std (ms)','median (ms)','平均迭代数','触顶 (%)','NMSE (dB)','AER (%)','成功/已尝试'],rows),'',
  'GP-MP-PE 主行是总耗时。GPU 接收机的神经网络在 GPU 上执行，原冻结线性模块仍在 CPU；前端相位搜索为 CPU。','']
 for q in (16,):
  lines += [f'## 实验 B：Q={q} 三因素拆解消融','']
  rows=[]
  for m in B:
   r=data[f'{m}_Q{q}'];label='A. Full GP-MP' if m=='GP_MP' else 'E. Adapted STMP（默认双网络 + 分类器）' if m=='STMP' else LABELS[m]
   rows.append([label,fmt(r['nmse_db']),fmt(r['aer_pct']),fmt(r['mean_iterations'],2),fmt(r['hit_cap_pct'],1),r['failed'],f"{r['successful']}/{r['attempted']}"])
  lines += [table(['组别','NMSE (dB)','AER (%)','平均迭代数','触顶 (%)','异常场景数','成功/已尝试'],rows),'']
 lines += ['GP-MP 两组统一 damping=0.4、min_iterations=1、tol=5e-4；STMP 三组统一 damping=0.2、min_iterations=1、tol=5e-4；均 I_max=600。不设额外最低迭代限制（min_iterations=1）；误差与消息更新连续稳定5次、活动判决稳定10次等其余停止条件完整继承冻结配置。',
  'C/D 只加载 STMP 一阶网络及匹配分类器，不加载二阶网络；后验均值采用 r+(v c²/(2c))s₁(cr,c²v)，并直接调用 GP-MP 的 trace_variance，Rademacher L_z=1、δ_FD=0.01、seed=2026102407。E 使用原 STMP 双分数网络及分类器，原迭代不含 κ 更新。',
  '这些比较分别展示移除 κ、替换方差估计，以及在各自稳定阻尼下替换网络的结果；A 与 C 的比较同时包含网络及其配套阻尼差异，不能据此单独归因于 EDM 预条件。','',
  '## L_z 敏感性：Q=16 Full GP-MP','']
 rows=[]
 for l,m in [(1,'GP_MP'),(2,'GP_L2'),(4,'GP_L4')]:
  r=data[f'{m}_Q16'];t=r['time_ms'] or {}
  rows.append([l,fmt(r['nmse_db']),fmt(r['aer_pct']),fmt(r['mean_iterations'],2),fmt(t.get('mean')),r['failed'],f"{r['successful']}/{r['attempted']}"])
 lines += [table(['L_z','NMSE (dB)','AER (%)','平均迭代数','平均单块耗时 (ms)','异常场景数','成功/已尝试'],rows),'',
  'L_z=1 直接复用实验 A/B 的 GP_MP_Q16；Q=16 的 Adapted STMP 同样在 A/B 间复用。没有重训、调阈值、统计 FLOPs 或覆写冻结资产。仅在独立进程内覆盖 min_iterations 和 STMP 公共收敛容差；冻结配置文件未改动。','',
  '## 失败记录与可复现性','']
 failures={k:dict(count=r['failed'],scenes=r['failure_scenes'],reasons=r['failure_reasons']) for k,r in data.items() if r['failed']}
 lines += [json.dumps(failures,ensure_ascii=False,indent=2) if failures else '目前没有记录到数值异常。',
  '若存在失败，上表 NMSE/AER/耗时/迭代数/触顶比例均仅对成功返回场景统计，并明确列出成功数与失败 ID；不为失败场景填入虚构性能。',
  'normal_stopping/ 下保存新版 GPU JSONL、records/ 与 cases/；原目录保存复用的 CPU 结果。逐场景 JSONL 为断点；records/ 保存完整预测与诊断并在写后重新评分；cases/ 记录生成参数、输入哈希及与主 SNR 输入的数值差。对主 SNR 历史输入允许 rtol=1e-13、atol=1e-14 的浮点舍入差，不更改场景。',
  'normal_stopping/PROTOCOL_COMMON_TOLERANCE.json 记录硬件、精度、线程数与配置；normal_stopping/ASSETS_BEFORE.json / normal_stopping/ASSETS_AFTER.json 校验源代码、配置和相关冻结权重。',
  '运行：`.venv/Scripts/python.exe -B result/twc_prereview_20261203/run_common_stopping.py`；汇总：`.venv/Scripts/python.exe -B result/twc_prereview_20261203/summarize_common_stopping.py`。','']
 if (OUT/'FAIRNESS_NOTES.md').exists(): lines += ['',(OUT/'FAIRNESS_NOTES.md').read_text(encoding='utf-8')]
 # These are exclusively newly created outputs in the requested directory.
 (OUT/'SUMMARY.json').write_text(json.dumps(summary,ensure_ascii=False,indent=2,allow_nan=False),encoding='utf-8')
 (OUT/'REPORT.md').write_text('\n'.join(lines),encoding='utf-8')
 print(summary['status'],summary['attempted'], 'failures',sum(r['failed'] for r in data.values()))
if __name__=='__main__':main()
