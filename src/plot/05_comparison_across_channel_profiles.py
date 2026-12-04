"""VI-F. Comparison across NTN-TDL channel profiles (Fig. 10)."""

import matplotlib.pyplot as plt

from plot.paper import LEGEND, add_curves, axis_style, saved_nmse


def draw(_name, raw, cfg):
    if cfg.get('renderer') == 'saved_nmse':
        return saved_nmse(raw, cfg)
    fig, axes = plt.subplots(1, 4, figsize=(7, 2.6))
    fig.subplots_adjust(left=0.075, right=0.985, bottom=0.64 / 2.6, top=1 - 0.31 / 2.6, wspace=0.34)
    curves = []
    for i, (ax, channel) in enumerate(zip(axes, cfg['panel_order'])):
        curves += add_curves(ax, raw, cfg, channel)
        axis_style(ax, 'SNR (dB)', [-4, -2, 0, 2, 4, 6])
        ax.set_title('NTN-TDL-' + channel, pad=5)
        ax.set_ylim(-20, 0)
        ax.set_yticks([-20, -15, -10, -5, 0])
        if i:
            ax.set_ylabel('')
    fig.legend(
        *axes[0].get_legend_handles_labels(),
        loc='lower center',
        bbox_to_anchor=(0.52, 0.025),
        ncol=6,
        **LEGEND,
    )
    return fig, curves
