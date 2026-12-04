"""VI-E. SNR, pilot frames, user count and activity probability (Figs. 6–9)."""

from copy import deepcopy
from types import SimpleNamespace

import matplotlib.pyplot as plt

from plot import style
from plot.data import prepare
from plot.paper import LEGEND, add_curves, axis_style, coordinate, saved_nmse
from plot.style import draw_panel as panel


def draw_dual(name, raw, cfg):
    panel_cfg = deepcopy(cfg['panel_config'])
    data = SimpleNamespace(**raw)
    prepare(data, panel_cfg)
    size = cfg.get('size_inches', (3.5, 2.5))
    legend_fraction = cfg.get('legend_height_inches', 0.31) / size[1]
    fig = plt.figure(figsize=size, layout='constrained')
    fig.get_layout_engine().set(
        **panel_cfg['figure']['layout'], rect=(0, legend_fraction, 1, 1 - legend_fraction)
    )
    grid = fig.add_gridspec(1, 2)
    curves, handles = [], {}
    for j, metric in enumerate(('nmse_db', 'aer')):
        ax, _ = panel(fig, grid[0, j], data.rows, data, panel_cfg, metric, '')
        for method, line in zip(data.methods, ax.lines):
            rows = sorted(
                (r for r in data.rows if r['method'] == method),
                key=lambda r: coordinate(r, cfg['x']),
            )
            x = [coordinate(r, cfg['x']) for r in rows]
            y = [r[metric] for r in rows]
            if name == 'pilot_frames':
                line.set_clip_on(True)
                line.set_clip_path(ax.patch)
            handles[method] = line
            curves.append(dict(method=method, channel=None, metric=metric, x=x, y=y))
    order = cfg['legend_order']
    legend = fig.legend(
        [handles[m] for m in order],
        [handles[m].get_label() for m in order],
        loc='lower center',
        bbox_to_anchor=(0.5, 0.008),
        ncol=3,
        borderaxespad=0,
        **dict(LEGEND, **cfg.get('legend_style', {})),
    )
    legend.get_frame().set_linewidth(0.45)
    return fig, curves


def draw(name, raw, cfg):
    if cfg.get('renderer') == 'saved_nmse':
        return saved_nmse(raw, cfg)
    if name in ('snr_comparison', 'pilot_frames'):
        return draw_dual(name, raw, cfg)
    fig, ax = plt.subplots(figsize=(3.5, 2.65))
    fig.subplots_adjust(left=0.155, right=0.965, bottom=0.46 / 2.65, top=1 - 0.09 / 2.65)
    curves = add_curves(ax, raw, cfg)
    label = {
        'user_count': 'Number of candidate devices',
        'activity_probability': 'Activity probability',
    }[name]
    axis_style(ax, label, [x for curve in curves for x in curve['x']])
    style.nmse_axis(ax, [y for curve in curves for y in curve['y']])
    fig.subplots_adjust(bottom=0.75 / 2.65)
    fig.legend(
        *ax.get_legend_handles_labels(),
        loc='lower center',
        bbox_to_anchor=(0.55, 0.015),
        ncol=3,
        **LEGEND,
    )
    return fig, curves
