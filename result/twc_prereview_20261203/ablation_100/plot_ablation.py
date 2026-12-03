"""Combined NMSE/AER figure at the exact Fig.6 dimensions and panel bounds."""
import sys
sys.dont_write_bytecode = True
from pathlib import Path
import json, hashlib, subprocess
from decimal import Decimal, ROUND_HALF_UP
OUT = Path(__file__).resolve().parent
ROOT = next(p for p in OUT.parents if (p/'FINAL.json').exists())
sys.path.insert(0, str(ROOT/'src'))
import numpy as np
from plotting.manuscript.experiments import configure, axis_style, LEGEND, validate
import matplotlib.pyplot as plt
from matplotlib.lines import Line2D
from matplotlib.ticker import MaxNLocator
from matplotlib.patches import Rectangle, ConnectionPatch
import fitz

RED = '#ff0000'
ORANGE = '#ef9700'
STYLES = [
    ('q16', 'GP_full', 'GP-MP', RED, '-', 1.15, '', None),
    ('q16', 'GP_var_second', '2nd-order', RED, '--', 1., '///', None),
    ('q16', 'GP_gaussian', 'Gaussian', RED, ':', 1., '...', None),
    ('q8', 'GP_full', 'GP-MP', ORANGE, '-', 1.15, '', None),
    ('q8', 'GP_no_kappa', r'$\kappa$ off', ORANGE, '-.', 1., '///', None),
]


def rounded(value, digits):
    return str(Decimal(str(value)).quantize(Decimal(1).scaleb(-digits), rounding=ROUND_HALF_UP))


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
    bar_artists, value_labels = [], []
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
            bar_ax.text(bx, 2, 'N/A', ha='center', va='bottom', fontsize=6.5)
            bars.append(dict(group=group, method=method, aer_pct=None, failures=c['failed']))
            continue
        assert 0 <= value <= 50
        artist = bar_ax.bar(bx, value, width=.62, color=plt.matplotlib.colors.to_rgba(color,.15),
                   edgecolor=color, linewidth=.7, hatch=hatch, clip_on=True)[0]
        bar_artists.append(artist)
        # Short horizontal values above the actual bar tops, including observed zero.
        label = '0' if value == 0 else (rounded(value,2) if value < 1 else rounded(value,1))
        value_labels.append(bar_ax.annotate(label, (bx, value), xytext=(0,2),
                    textcoords='offset points', ha='center', va='bottom', fontsize=6.5, zorder=8))
        bars.append(dict(group=group, method=method, aer_pct=value))
    axis_style(ax, '(a) Receiver iteration', [1,50,100,150])
    ax.set_xlim(1,150); ax.set_ylim(-15,30); ax.set_yticks([-15,0,15,30])
    bar_ax.set_ylabel(r'AER at $i=150$ (%)', labelpad=1)
    bar_ax.set_xlabel('(b) Configuration', labelpad=1)
    bar_ax.tick_params(which='both', direction='in', top=True, right=True, pad=3, length=3, width=.55)
    bar_ax.grid(True, axis='y', color='#b9b9b9', linewidth=.45, alpha=.65)
    bar_ax.set_axisbelow(True)
    bar_ax.set_xlim(-.7,5.2)
    bar_ax.set_ylim(0,50); bar_ax.set_yticks(list(range(0,51,10)))
    bar_ax.set_xticks([1,4], [r'$Q=16$',r'$Q=8$'])
    bar_ax.tick_params(axis='x', which='both', top=False, bottom=False, labelbottom=True)
    bar_ax.axvline(2.75, color='#b9b9b9', linewidth=.45, linestyle=':', zorder=0)

    # Zoom the first two Q16 bars only, without hiding any main-panel bar.
    inset = bar_ax.inset_axes([.115, .36, .26, .36])
    inset.set_facecolor('white')
    inset_values = [groups['q16'][m]['aer_150_pct'] for m in ['GP_full','GP_var_second']]
    finite_inset = [v for v in inset_values if v is not None]
    inset_max = max(finite_inset, default=0)
    inset_upper = .12 if inset_max <= .085 else float(np.ceil(1.4*inset_max/.05)*.05)
    inset_upper = round(inset_upper,6)
    inset_ticks = [float(v) for v in MaxNLocator(nbins=3,steps=[1,2,5,10]).tick_values(0,inset_upper) if v <= inset_upper+1e-10]
    inset.set_xlim(-.65,1.65); inset.set_ylim(0,inset_upper)
    inset.set_xticks([])
    inset.set_yticks(inset_ticks, [(f'{v:g}'.lstrip('0') if 0<v<1 else f'{v:g}') for v in inset_ticks])
    inset.tick_params(direction='in', length=2, width=.45, pad=1, labelsize=6)
    inset.grid(axis='y', color='#b9b9b9', alpha=.65, linewidth=.35)
    inset.set_axisbelow(True)
    for j, value in enumerate(inset_values):
        if value is None:
            inset.text(j,inset_upper*.1,'N/A',ha='center',fontsize=6)
            continue
        inset.bar(j, value, width=.55, color=plt.matplotlib.colors.to_rgba(RED,.15),
                  edgecolor=RED, linewidth=.6, hatch=STYLES[j][6])
        inset.annotate('0' if value == 0 else rounded(value,3), (j,value), xytext=(0,1.5),
                       textcoords='offset points', ha='center', va='bottom', fontsize=6, zorder=8)
    for spine in inset.spines.values(): spine.set_linewidth(.5)

    # Identify the two bars (including their labels), then connect to the zoom.
    # This is a group highlight; the inset's own y axis specifies its numeric range.
    selection = Rectangle((-.43,0),1.86,5.2,fill=False,edgecolor='#777777',
                          linewidth=.55,linestyle=(0,(2,1.5)),zorder=4)
    bar_ax.add_patch(selection)
    connectors = []
    for source_x, inset_x in [(-.43,0),(1.43,1)]:
        connector = ConnectionPatch(xyA=(source_x,5.2),coordsA=bar_ax.transData,
            xyB=(inset_x,0),coordsB=inset.transAxes,color='#777777',linewidth=.55,
            clip_on=False,zorder=4)
        fig.add_artist(connector)
        connectors.append(connector)

    # Matplotlib fills legend columns first: arrange an explicit 2 x 4 table.
    empty = Line2D([], [], color='none', linestyle='none')
    handles = [empty,empty,ax.lines[0],ax.lines[3],ax.lines[1],ax.lines[4],ax.lines[2],empty]
    labels = [r'$Q=16$',r'$Q=8$','GP-MP','GP-MP','2nd-order',r'$\kappa$ off','Gaussian','']
    legend = fig.legend(handles, labels, loc='lower center', bbox_to_anchor=(.5,.008),
                        ncol=4, borderaxespad=0, **dict(LEGEND, handlelength=1.45, columnspacing=.6))
    legend.get_frame().set_linewidth(.45)
    validate(fig, visible, dict(point_count=sum(len(c['x']) for c in visible)))
    renderer = fig.canvas.get_renderer()
    assert all(t.get_window_extent(renderer).x0 >= bar_ax.get_window_extent(renderer).x0 for t in inset.get_yticklabels()), 'Inset tick label crosses main frame'
    label_boxes = [t.get_window_extent(renderer) for t in value_labels]
    for i, box in enumerate(label_boxes):
        assert not any(box.overlaps(other) for other in label_boxes[i+1:]), 'Overlapping value labels'
        assert not any(box.overlaps(b.get_window_extent(renderer)) for b in bar_artists), 'Value label overlaps bar'
        assert not box.overlaps(inset.get_window_extent(renderer)), 'Value label hidden by inset'
    assert not any(inset.get_window_extent(renderer).overlaps(b.get_window_extent(renderer))
                   for b in bar_artists if b.get_height() > 0), 'Inset hides a main bar'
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
        group_colors=dict(Q16=RED,Q8=ORANGE),
        legend_rows=[['Q=16','GP-MP','2nd-order','Gaussian'],['Q=8','GP-MP','kappa off','']],
        annotation_fontsize=6.5, annotation_rotation=0, main_bar_labels=[t.get_text() for t in value_labels],
        bar_labels_above_tops_and_unobscured=True,
        inset=dict(first_two_q16_bars=True,values_pct=inset_values,ylim_pct=[0,inset_upper],
                   title=None,bar_indices=[1,2],fontsize=6,main_bars_unobscured=True,
                   group_highlight_x=[-.43,1.43],group_highlight_y=[0,5.2],connectors=2,
                   group_highlight_is_bar_identifier_not_numeric_zoom_extent=True),
        categorical_x_tick_marks=False,q_group_labels_retained=True,inset_x_ticks=False,
        nmse_x_ticks=[1,50,100,150],nmse_y_ticks=[-15,0,15,30],
        vector_paths=len(page.get_drawings()), raster_images=0, embedded_fonts=[f[3] for f in fonts],
        axes_fontsize=8.5, legend_fontsize=8, nmse_ylim=[-15,30], aer_ylim=[0,50],
        nmse_points=sum(len(c['x']) for c in visible), labels_and_legend_within_canvas=True,
        pdf_sha256=hashlib.sha256(pdf.read_bytes()).hexdigest(), source_summary_sha256=source_sha)


def main():
    p = OUT/'SUMMARY_ABLATION_100.json'
    data = json.loads(p.read_text(encoding='utf-8'))
    assert data['status']=='COMPLETE' and data['validation']['status']=='PASSED'
    h = hashlib.sha256(p.read_bytes()).hexdigest()
    checks = [draw(data,h)]
    (OUT/'PLOT_VALIDATION.json').write_text(json.dumps(checks,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps(checks))


if __name__ == '__main__': main()
