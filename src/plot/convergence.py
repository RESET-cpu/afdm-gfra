"""Convergence curves and insets for the four GP-MP variants."""

import math

import matplotlib.pyplot as plt
import numpy as np

from experiment.config import VARIANTS
from fileio import read_json, sha256, write_json
from plot.style import LEGEND, axis_style, configure
from workspace import CONFIGS

STYLE = CONFIGS / "plots/pilot_frames.json"
PRIOR = {"A": "generative", "B": "generative", "C": "gaussian", "D": "gaussian"}
ACTIVITY = {"A": "classifier", "B": "gaussian", "C": "classifier", "D": "gaussian"}


def styles():
    pilot = read_json(STYLE)["styles"]
    # Original PDF: axis width 186.98 pt, stroke 0.690 pt. Ours is 204.12 pt.
    palette = {"generative": ("#0a4094", "#4d9ee3"), "gaussian": ("#ba400d", "#f29638")}
    result = {}
    for a in VARIANTS:
        neural = ACTIVITY[a] == "classifier"
        generative = PRIOR[a] == "generative"
        color = palette[PRIOR[a]][0 if neural else 1]
        result[a] = dict(
            color=color,
            linewidth=0.76,
            linestyle="-" if neural else tuple(pilot["GP_MP_PE"]["linestyle"]),
            marker="o" if generative else "s",
            markersize=2.38 if generative else 1.98,
            markerfacecolor="white" if neural else color,
            markeredgewidth=0.69,
        )
    return result


NAMES = {
    "A": "Gen. + classifier",
    "B": "Gen. + Gaussian",
    "C": "Gaussian + classifier",
    "D": "Gaussian + Gaussian",
}
PANELS = [("nmse_db", "NMSE (dB)", "nmse"), ("aer_pct", "AER (%)", "aer")]


def panel(fig, report, item, index, count, zoom=False):
    key, ylabel, stem = item
    ax = fig.add_axes(((index + 0.155) / count, 0.39 / 2.56, 0.81 / count, 2.08 / 2.56))
    style = styles()
    xs = report["iterations"]
    assert xs == list(range(1, len(xs) + 1))
    handles = []
    for a in VARIANTS:
        cfg = style[a]
        y = report["arms"][a][key]
        assert len(y) == len(xs) and np.isfinite(y).all()
        (h,) = ax.plot(xs, y, label=NAMES[a], markevery=1, zorder=3 if a in "AC" else 2, **cfg)
        assert h.get_markevery() == 1 and h.get_marker() == cfg["marker"]
        assert h.get_color() == cfg["color"] and h.is_dashed() == (ACTIVITY[a] == "gaussian")
        np.testing.assert_array_equal(h.get_ydata(), y)
        handles.append(h)
    axis_style(ax, "Iteration number", [1, *range(5, len(xs) + 1, 5)])
    ax.grid(True, color="#b9b9b9", alpha=0.57, linewidth=0.35)
    for spine in ax.spines.values():
        spine.set_linewidth(0.44)
        spine.set_color("#262626")
    ax.tick_params(width=0.42, length=2.5, direction="out", pad=2.5, colors="#262626")
    ax.set_xlim(0.5, len(xs) + 0.5)
    ax.set_ylabel(ylabel, labelpad=1)
    if key == "nmse_db":
        data = np.array([h.get_ydata() for h in handles])
        bottom = min(-20, 5 * math.floor((data.min() - 1) / 5))
        top = max(10, 5 * math.ceil((data.max() + 0.22 * (data.max() - bottom) + 1) / 5))
        ax.set_ylim(bottom, top)
        ax.set_yticks(range(bottom, top + 1, 5 if top - bottom <= 40 else 10))
    else:
        ax.set_ylim(-3, 116)
        ax.set_yticks(range(0, 101, 20))
    # Put the central marker on a dash so neither adjacent gap disappears.
    legend_length = 2.15
    leg = ax.legend(
        handles=handles,
        loc="upper right",
        ncol=2,
        **(
            LEGEND
            | dict(
                fontsize=7,
                handlelength=legend_length,
                handletextpad=0.30,
                columnspacing=0.70,
                labelspacing=0.20,
                borderaxespad=0.43,
            )
        )
    )
    for a, sample in zip(VARIANTS, leg.get_lines(), strict=True):
        if ACTIVITY[a] == "gaussian":
            _, pattern = style[a]["linestyle"]
            phase = (pattern[0] / 2 - 7 * legend_length / (2 * sample.get_linewidth())) % sum(
                pattern
            )
            sample.set_linestyle((phase, pattern))
    leg.get_frame().set_linewidth(0.45)
    fig.canvas.draw()
    # Reserve space inside the axes so the legend does not hide high AER or NMSE.
    for _ in range(8):
        box = leg.get_window_extent()
        max_y = max(max(h.get_ydata()) for h in handles)
        if ax.transData.transform((1, max_y))[1] + 3 * fig.dpi / 72 < box.y0:
            break
        ax.set_ylim(top=ax.get_ylim()[1] + 5)
        fig.canvas.draw()
    assert ax.get_window_extent().contains(*leg.get_window_extent().get_points()[0])
    assert ax.transData.transform((1, max_y))[1] + 3 * fig.dpi / 72 < leg.get_window_extent().y0
    bounds = ax.get_window_extent().transformed(fig.dpi_scale_trans.inverted()).bounds
    np.testing.assert_allclose(bounds, [index * 3.5 + 0.5425, 0.39, 2.835, 2.08], atol=1e-10)
    info = dict(
        panel=stem,
        bounds_inches=list(bounds),
        ylim=list(ax.get_ylim()),
        markers_per_curve=len(xs),
        marker_count=len(xs) * len(VARIANTS),
        legend="upper right, 2 columns",
        legend_clears_data=True,
    )
    if zoom and len(xs) >= 17:
        info["inset"] = add_detail(ax, report, key)
    return info


def add_detail(ax, report, key):
    """Use an inset only when there is sufficient clear space between the four traces."""
    from matplotlib.patches import Rectangle

    channel = key == "nmse_db"
    left, right = (1, 4) if channel else (9, 17)
    # These are windows of actual observations. Do not interpolate, offset or smooth points.
    xs = np.arange(left, right + 1)
    series = {a: np.array(v[key])[left - 1 : right] for a, v in report["arms"].items()}
    if channel:
        arms = list(VARIANTS)
        lo = math.floor(min(min(y) for y in series.values()))
        hi = math.ceil(max(max(y) for y in series.values()))
        step = max(1, math.ceil((hi - lo) / 3))
        ticks = np.arange(hi, lo - 1, -step)[::-1]
        pos = [0.54, 0.425, 0.405, 0.19]
    else:
        # Include every curve that enters the magnified y window.
        lo = 0
        hi = max(1.0, float(np.ceil(max(series["A"]))))
        ticks = np.linspace(0, hi, 3)
        arms = [a for a, y in series.items() if min(y) <= hi]
        pos = [0.54, 0.35, 0.405, 0.21]
    pad = 0.12 * (hi - lo)
    if hi <= lo or (not channel and hi > 5):
        return None
    # Never cover a data line, including room for inset tick text.
    for line in ax.lines:
        points = ax.transAxes.inverted().transform(ax.transData.transform(line.get_xydata()))
        for p, q in zip(points, points[1:]):
            if (
                q[0] >= pos[0] - 0.075
                and p[0] <= pos[0] + pos[2] + 0.02
                and max(p[1], q[1]) >= pos[1] - 0.075
                and min(p[1], q[1]) <= pos[1] + pos[3] + 0.035
            ):
                return None
    sub = ax.inset_axes(pos, zorder=6)
    cfgs = styles()
    for a in arms:
        cfg = dict(cfgs[a], linewidth=0.63, markersize=1.95, markeredgewidth=0.53)
        (h,) = sub.plot(xs, series[a], **cfg, markevery=1, zorder=3 if a in "AC" else 2)
        np.testing.assert_array_equal(h.get_ydata(), series[a])
    sub.set_xticks(xs if channel else xs[::2])
    sub.set_yticks(ticks)
    sub.set_xlim(left - 0.2, right + 0.2)
    sub.set_ylim(lo - pad, hi + pad)
    sub.tick_params(
        direction="in", labelsize=6.5, width=0.4, length=1.6, pad=1.5, top=True, right=True
    )
    sub.grid(color="#c9c9c9", linewidth=0.3, alpha=0.7)
    for spine in sub.spines.values():
        spine.set_linewidth(0.42)
    y0, y1 = (lo - pad, hi + pad) if channel else (-1.95, hi + 1.75)
    source = (right + 0.36, y0) if channel else (13.5, y1)
    target = (pos[0] - 0.036, pos[1] + pos[3] * (0.66 if channel else 0.36))
    ax.add_patch(
        Rectangle(
            (left - 0.36, y0),
            right - left + 0.72,
            y1 - y0,
            fill=False,
            edgecolor="#565656",
            linewidth=0.5,
            zorder=4,
        )
    )
    ax.annotate(
        "",
        xy=target,
        xycoords="axes fraction",
        xytext=source,
        textcoords="data",
        arrowprops=dict(
            arrowstyle="->", lw=0.5, color="#606060", mutation_scale=7, shrinkA=1, shrinkB=2
        ),
        zorder=4,
    )
    return dict(iterations=[left, right], arms=arms, ylim=list(sub.get_ylim()))


def plot(out, report):
    configure()
    metadata = dict(
        pilot_style_sha256=sha256(STYLE),
        styles=styles(),
        labels=NAMES,
        color_by_prior=PRIOR,
        linestyle_by_activity=ACTIVITY,
        scene_counts=[report["nmse_scenes"], report["aer_scenes"]],
        status=report["status"],
        plots={},
    )
    for name, items in [
        ("nmse", PANELS[:1]),
        ("aer", PANELS[1:]),
        ("convergence", PANELS),
        ("convergence_zoom", PANELS),
    ]:
        fig = plt.figure(figsize=(3.5 * len(items), 2.56))
        metadata["plots"][name] = [
            panel(fig, report, item, i, len(items), zoom=name == "convergence_zoom")
            for i, item in enumerate(items)
        ]
        for ext in ("png", "pdf", "svg"):
            fig.savefig(out / (name + "." + ext), dpi=300)
        plt.close(fig)
    write_json(out / "FIGURE_CHECK.json", metadata)
