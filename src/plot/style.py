"""Typography and axes shared by the experiment figures."""

from pathlib import Path

import matplotlib.pyplot as plt
from matplotlib import font_manager

LEGEND = dict(
    fontsize=8,
    handlelength=2,
    handletextpad=0.4,
    columnspacing=0.85,
    borderpad=0.3,
    labelspacing=0.25,
    frameon=True,
    fancybox=False,
    framealpha=1,
    edgecolor="#777777",
)


def configure():
    path = Path("C:/Windows/Fonts/times.ttf")
    if path.exists():
        font_manager.fontManager.addfont(str(path))
    font_manager.findfont("Times New Roman", fallback_to_default=False)
    plt.rcParams.update(
        {
            "font.family": "Times New Roman",
            "mathtext.fontset": "stix",
            "font.size": 8.5,
            "axes.labelsize": 8.5,
            "axes.titlesize": 8.5,
            "xtick.labelsize": 8.5,
            "ytick.labelsize": 8.5,
            "legend.fontsize": 9,
            "axes.linewidth": 0.6,
            "axes.spines.top": True,
            "axes.spines.right": True,
            "figure.facecolor": "white",
            "axes.facecolor": "white",
            "savefig.facecolor": "white",
            "pdf.fonttype": 42,
            "ps.fonttype": 42,
            "svg.fonttype": "path",
            "axes.unicode_minus": False,
        }
    )


def axis_style(ax, xlabel, xs):
    ax.set_xlabel(xlabel, labelpad=1)
    ax.set_ylabel("NMSE (dB)", labelpad=1)
    ax.set_xlim(min(xs), max(xs))
    ax.set_xticks(sorted(set(xs)))
    ax.tick_params(which="both", direction="in", top=True, right=True, pad=3, length=3, width=0.55)
    ax.grid(True, which="major", color="#b9b9b9", alpha=0.65, linewidth=0.45)
