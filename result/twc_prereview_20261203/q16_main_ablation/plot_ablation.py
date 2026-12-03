"""Combined NMSE/AER figure at the exact Fig.6 dimensions and panel bounds."""
import sys
sys.dont_write_bytecode = True
from pathlib import Path
import json, hashlib, subprocess
OUT = Path(__file__).resolve().parent
ROOT = next(p for p in OUT.parents if (p/'FINAL.json').exists())
sys.path.insert(0, str(ROOT/'src'))
import numpy as np
from plotting.manuscript.experiments import configure, axis_style, LEGEND, validate
import matplotlib.pyplot as plt
import fitz

STYLES = [
    ('q16', 'GP_full', r'GP-MP, $Q=16$', '#ff0000', '-', 1.15, '', None),
    ('q16', 'GP_var_second', r'1st+2nd, $Q=16$', '#ff00ff', '--', 1., '///', None),
    ('q16', 'GP_gaussian', r'Gaussian, $Q=16$', '#0000ff', '-', 1., '...', None),
    ('q8', 'GP_full', r'GP-MP, $Q=8$', '#ff0000', '--', 1.0, 'xx', 'o'),
    ('q8', 'GP_no_kappa', r'GP-MP w/o $\kappa$, $Q=8$', '#e66101', '-.', 1., '///', None),
]


def draw(data, source_sha):
    configure()
    fig = plt.figure(figsize=(3.50, 2.42))
    # Measured PDF axis frames from paper/figures/snr_comparison.pdf (Fig.6).
    width_pt, height_pt = 252., 174.24
    panel_width, panel_bottom, panel_height = 96.4055, 55.1889, 114.3711
    ax, bar_ax = [fig.add_axes([left/width_pt, panel_bottom/height_pt,
                               panel_width/width_pt, panel_height/height_pt])
                  for left in [24.5545, 152.7145]]
    visible = []
    groups = dict(q16=data['curves'], q8=data['q8_kappa']['curves'])
    bar_positions = [0,1,2,3.5,4.5]
    bars = []
    for j, (group, method, label, color, ls, lw, hatch, marker) in enumerate(STYLES):
        c = groups[group][method]
        x = np.arange(1,151)
        y = np.asarray([np.nan if v is None else v for v in c['nmse_db']])
        line, = ax.plot(x, y, label=label, color=color, linestyle=ls, linewidth=lw,
            marker=marker, markersize=2.7, markerfacecolor='white', markeredgewidth=.6,
            markevery=[0,24,49,74,99,124,149], clip_on=True)
        line.set_clip_path(ax.patch)
        keep = np.isfinite(y)
        visible.append(dict(group=group, method=method, x=x[keep].tolist(), y=y[keep].tolist()))
        value = c['aer_150_pct']
        bx = bar_positions[j]
        if value is None:
            bar_ax.text(bx, 2, 'N/A', rotation=90, ha='center', va='bottom', fontsize=8)
            bars.append(dict(group=group, method=method, aer_pct=None, failures=c['failed']))
            continue
        assert 0 <= value <= 50
        bar_ax.bar(bx, value, width=.62, color=plt.matplotlib.colors.to_rgba(color,.15),
                   edgecolor=color, linewidth=.7, hatch=hatch, clip_on=True)
        # Vertical exact labels remain readable on five narrow bars, including observed zeros.
        bar_ax.text(bx, value-1.3 if value>20 else value+1.3, f'{value:.3f}', rotation=90,
                    ha='center', va='top' if value>20 else 'bottom', fontsize=8)
        bars.append(dict(group=group, method=method, aer_pct=value))
    axis_style(ax, '(a) Receiver iteration', [1,25,50,75,100,125,150])
    ax.set_xlim(1,150); ax.set_ylim(-15,30); ax.set_yticks(list(range(-15,31,5)))
    bar_ax.set_ylabel(r'AER at $i=150$ (%)', labelpad=1)
    bar_ax.set_xlabel('(b) Configuration', labelpad=1)
    bar_ax.tick_params(which='both', direction='in', top=True, right=True, pad=3, length=3, width=.55)
    bar_ax.grid(True, axis='y', color='#b9b9b9', linewidth=.45, alpha=.65)
    bar_ax.set_axisbelow(True)
    bar_ax.set_xlim(-.7,5.2)
    bar_ax.set_ylim(0,50); bar_ax.set_yticks(list(range(0,51,10)))
    bar_ax.set_xticks([1,4], [r'$Q=16$',r'$Q=8$'])
    bar_ax.axvline(2.75, color='#b9b9b9', linewidth=.45, linestyle=':', zorder=0)
    legend = fig.legend(*ax.get_legend_handles_labels(), loc='lower center', bbox_to_anchor=(.5,.008),
                        ncol=3, borderaxespad=0, **dict(LEGEND, handlelength=1.65, columnspacing=.55))
    legend.get_frame().set_linewidth(.45)
    validate(fig, visible, dict(point_count=sum(len(c['x']) for c in visible)))
    assert plt.rcParams['pdf.fonttype'] == 42 and all(l.get_clip_on() for l in ax.lines)
    name = 'ablation_combined'
    pdf = OUT/(name+'.pdf')
    fig.savefig(pdf)
    plt.close(fig)
    subprocess.run(['pdftoppm','-singlefile','-r','600','-png',str(pdf),str(OUT/(name+'_preview'))],check=True)
    doc = fitz.open(pdf); page = doc[0]
    assert len(doc) == 1 and not page.get_images()
    assert abs(page.rect.width-252) < .01 and abs(page.rect.height-174.24) < .01
    fonts = page.get_fonts()
    assert fonts and all(f[2] in ('TrueType','Type0') for f in fonts)
    return dict(status='PASSED', file=pdf.name, size_inches=[3.5,2.42],
        panel_bounds_points_from_bottom=[[24.5545,panel_bottom,panel_width,panel_height],
                                        [152.7145,panel_bottom,panel_width,panel_height]],
        layout_reference='paper/figures/snr_comparison.pdf', panels=2, curves=5, bars=bars,
        vector_paths=len(page.get_drawings()), raster_images=0, embedded_fonts=[f[3] for f in fonts],
        axes_fontsize=8.5, legend_fontsize=8, nmse_ylim=[-15,30], aer_ylim=[0,50],
        nmse_points=sum(len(c['x']) for c in visible), labels_and_legend_within_canvas=True,
        pdf_sha256=hashlib.sha256(pdf.read_bytes()).hexdigest(), source_summary_sha256=source_sha)


def main():
    p = OUT/'SUMMARY_Q16_MAIN.json'
    data = json.loads(p.read_text(encoding='utf-8'))
    assert data['status']=='COMPLETE' and data['validation']['status']=='PASSED'
    h = hashlib.sha256(p.read_bytes()).hexdigest()
    checks = [draw(data,h)]
    (OUT/'PLOT_VALIDATION.json').write_text(json.dumps(checks,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps(checks))


if __name__ == '__main__': main()
