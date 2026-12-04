"""VI-B. Channel denoising performance (Fig. 4)."""

import matplotlib.pyplot as plt

from plot.paper import LEGEND, add_curves, axis_style


def draw(_name, raw, cfg):
    fig, ax = plt.subplots(figsize=(3.5, 3))
    fig.subplots_adjust(left=0.155, right=0.965, bottom=0.83 / 3, top=1 - 0.09 / 3)
    curves = add_curves(ax, raw, cfg)
    axis_style(ax, 'SNR (dB)', [-20, -10, 0, 10, 20, 30])
    ax.set_ylim(-65, 25)
    ax.set_yticks(list(range(-60, 21, 10)))
    handles = dict(zip(cfg['methods'], ax.lines))
    order = cfg['legend_order']
    fig.legend(
        [handles[m] for m in order],
        [cfg['labels'][m] for m in order],
        loc='lower center',
        bbox_to_anchor=(0.5, 0.015),
        ncol=3,
        **dict(LEGEND, handlelength=1.65, columnspacing=0.55),
    )
    return fig, curves
