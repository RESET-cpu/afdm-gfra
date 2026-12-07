"""Pilot-length and SNR sweeps."""

import matplotlib.pyplot as plt
import numpy as np

from experiment import config
from fileio import read_json
from plot import convergence
from plot.style import LEGEND, axis_style, configure
from workspace import CONFIGS


def plot(kind, out, report):
    configure()
    pilot = kind == "pilot"
    style = read_json(CONFIGS / "plots/pilot_frames.json")
    panels = (
        [("nmse_db", "NMSE (dB)")] if pilot else [("nmse_db", "NMSE (dB)"), ("aer_pct", "AER (%)")]
    )
    n = len(panels)
    fig = plt.figure(figsize=(3.5 * n, 2.56))
    for i, (metric, label) in enumerate(panels):
        ax = fig.add_axes(((i + 0.155) / n, 0.39 / 2.56, 0.81 / n, 2.08 / 2.56))
        x = "frames" if pilot else "snr_db"
        xs = sorted(config.FRAMES if pilot else config.SNR_DB)
        for m in style["methods"] if pilot else config.VARIANTS:
            cfg = (style["styles"][m] if pilot else convergence.styles()[m]).copy()
            if isinstance(cfg["linestyle"], list):
                cfg["linestyle"] = tuple(cfg["linestyle"])
            line = sorted([r for r in report["rows"] if r["method"] == m], key=lambda r: r[x])
            assert [r[x] for r in line] == xs
            ys = [r[metric] for r in line]
            (h,) = ax.plot(
                xs, ys, **cfg, label=style["labels"][m] if pilot else convergence.NAMES[m]
            )
            np.testing.assert_array_equal(h.get_ydata(), ys)
        axis_style(ax, "Number of pilot frames" if pilot else "SNR (dB)", xs)
        ax.set_ylabel(label, labelpad=1)
        ax.set_xlim((min(xs), max(xs)) if pilot else (min(xs) - 0.3, max(xs) + 0.3))
        if metric == "aer_pct":
            ax.set_ylim(-3, 116)
        leg = ax.legend(
            loc="upper right",
            ncol=2,
            **(
                LEGEND
                | dict(
                    fontsize=7,
                    handlelength=1.55 if pilot else 2.15,
                    handletextpad=0.3,
                    columnspacing=0.70,
                    labelspacing=0.20,
                    borderaxespad=0.35,
                )
            )
        )
        leg.get_frame().set_linewidth(0.45)
        for _ in range(15):
            fig.canvas.draw()
            box = leg.get_window_extent()
            low, high = ax.get_ylim()
            if all(
                ax.transData.transform((u, v))[1] + 4 * fig.dpi / 72 < box.y0
                or ax.transData.transform((u, v))[0] < box.x0 - 4 * fig.dpi / 72
                for l in ax.lines
                for u, v in zip(l.get_xdata(), l.get_ydata())
            ):
                break
            ax.set_ylim(low, high + 0.08 * (high - low))
        assert all(
            ax.get_ylim()[0] <= v <= ax.get_ylim()[1] for l in ax.lines for v in l.get_ydata()
        )
    stem = "pilot_frames" if pilot else "four_way_snr"
    for ext in ("pdf", "svg", "png"):
        fig.savefig(out / (stem + "." + ext), dpi=300)
    plt.close(fig)
