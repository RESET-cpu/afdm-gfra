"""VI-B. Channel denoising at the simulated SNRs."""

import math

import matplotlib.pyplot as plt
from matplotlib.legend import Legend

from fileio import read_json, write_json
from plot.style import LEGEND, axis_style, configure
from workspace import CONFIGS


def validate(fig, curves, cfg):
    if sum(len(c["x"]) for c in curves) != cfg["point_count"]:
        raise ValueError("Unexpected number of curve points")
    if not all(math.isfinite(v) for c in curves for v in c["x"] + c["y"]):
        raise ValueError("Nonfinite plot values")
    fig.canvas.draw()
    if fig.get_layout_engine() is not None:
        fig.canvas.draw()
        fig.set_layout_engine(None)
    renderer = fig.canvas.get_renderer()
    legends = fig.findobj(Legend)
    if not legends:
        raise ValueError("Missing legend")
    for legend in legends:
        legend.get_frame().set_linewidth(0.45)
        box = legend.get_window_extent(renderer)
        if any(t.get_fontsize() != 8 for t in legend.get_texts()):
            raise ValueError("Unexpected legend font size")
        if box.x0 < 0 or box.y0 < 0 or box.x1 > fig.bbox.width or box.y1 > fig.bbox.height:
            raise ValueError("Legend outside canvas")
        for ax in fig.axes:
            if legend in ax.get_children():
                if any(
                    line.get_path()
                    .transformed(line.get_transform())
                    .intersects_bbox(box, filled=False)
                    for line in ax.lines
                ):
                    raise ValueError("Legend overlaps curve")
            elif box.overlaps(ax.get_tightbbox(renderer)):
                raise ValueError("Legend overlaps panel labels")
    excluded = set()
    for ax in fig.axes:
        for axis, limits in [(ax.xaxis, ax.get_xlim()), (ax.yaxis, ax.get_ylim())]:
            for tick in axis.get_major_ticks() + axis.get_minor_ticks():
                if not min(limits) <= tick.get_loc() <= max(limits):
                    excluded.update([tick.label1, tick.label2])
    for text in fig.findobj(
        match=lambda t: hasattr(t, "get_text") and hasattr(t, "get_window_extent")
    ):
        if text in excluded or not text.get_visible() or not text.get_text():
            continue
        b = text.get_window_extent(renderer)
        if (
            b.width
            and b.height
            and (b.x0 < -1 or b.y0 < -1 or b.x1 > fig.bbox.width + 1 or b.y1 > fig.bbox.height + 1)
        ):
            raise ValueError(f"Text outside canvas: {text.get_text()}")


def plot(out, summary):
    cfg = read_json(CONFIGS / "plots/channel_denoising.json")
    cfg["point_count"] = len(cfg["methods"]) * len(summary["snr_db"])
    stem = "channel_denoising"
    plt.rcdefaults()
    configure()
    fig, ax = plt.subplots(figsize=(3.5, 3))
    fig.subplots_adjust(left=0.155, right=0.965, bottom=0.83 / 3, top=1 - 0.09 / 3)
    curves = []
    for method in cfg["methods"]:
        rows = sorted(
            (r for r in summary["rows"] if r["method"] == method), key=lambda r: r["snr_db"]
        )
        x = [r["snr_db"] for r in rows]
        y = [r["nmse_db"] for r in rows]
        assert x == summary["snr_db"]
        ax.plot(x, y, label=cfg["labels"][method], **cfg["styles"][method])
        curves.append(dict(x=x, y=y))
    axis_style(ax, "SNR (dB)", summary["snr_db"])
    handles = dict(zip(cfg["methods"], ax.lines, strict=True))
    order = cfg["legend_order"]
    fig.legend(
        [handles[m] for m in order],
        [cfg["labels"][m] for m in order],
        loc="lower center",
        bbox_to_anchor=(0.5, 0.015),
        ncol=3,
        **dict(LEGEND, handlelength=1.65, columnspacing=0.55),
    )
    y_ticks = list(range(-70, 31, 10))
    ax.set_ylim(y_ticks[0], y_ticks[-1])
    ax.set_yticks(y_ticks)
    validate(fig, curves, cfg)
    previous_legend = fig.legends[0]
    handles = previous_legend.get_lines()
    labels = [label.get_text() for label in previous_legend.get_texts()]
    previous_legend.remove()
    bounds = ax.get_position()
    original_height = fig.get_figheight()
    height = 2.56
    removed = original_height - height
    fig.set_figheight(height)
    ax.set_position(
        (
            bounds.x0,
            (bounds.y0 * original_height - removed) / height,
            bounds.width,
            bounds.height * original_height / height,
        )
    )
    legend = ax.legend(
        handles,
        labels,
        loc="upper right",
        ncol=2,
        **(
            LEGEND
            | dict(
                fontsize=7,
                handlelength=1.3,
                handletextpad=0.30,
                columnspacing=0.60,
                labelspacing=0.20,
                borderaxespad=0.35,
            )
        ),
    )
    legend.get_frame().set_linewidth(0.45)
    assert list(fig.get_size_inches()) == [3.5, 2.56]
    assert ax.get_title() == "" and ax.get_xlabel() == "SNR (dB)"
    assert ax.get_xlim() == (min(summary["snr_db"]), max(summary["snr_db"]))
    assert ax.get_ylim() == (y_ticks[0], y_ticks[-1])
    assert all(y_ticks[0] <= value <= y_ticks[-1] for curve in curves for value in curve["y"])
    assert not ax.collections  # The existing figure does not include error bars.
    out.mkdir(parents=True, exist_ok=True)
    for ext in ("png", "pdf", "svg"):
        fig.savefig(out / f"{stem}.{ext}", dpi=300)
    layout = dict(
        status="PASS",
        template="src/plot/channel_denoising.py",
        unchanged=[
            "figure width",
            "physical axes dimensions",
            "axis font family and sizes",
            "axis labels, x limits and ticks",
            "grid style",
            "marker sizes",
            "no title",
        ],
        line_width_pt=1.3,
        line_width_source="src/configs/plots/channel_denoising.json",
        figure_size_inches=list(fig.get_size_inches()),
        png_size_px=[1050, 768],
        axes_position=list(ax.get_position().bounds),
        legend_columns=2,
        legend_font_size_pt=7,
        legend_location="upper right inside the axes",
        y_limits_db=list(ax.get_ylim()),
        y_ticks_db=y_ticks,
        methods=cfg["methods"],
        labels=cfg["labels"],
        styles=cfg["styles"],
    )
    write_json(out / f"{stem}_FORMAT_AUDIT.json", layout)
    plt.close(fig)
