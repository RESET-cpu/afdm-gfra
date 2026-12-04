"""Draw one metric panel, including zero-error strips and curve legends."""

import math
import numpy as np
from matplotlib.ticker import LogLocator, NullFormatter

import plotting.style as style
from plotting.settings import value


def method_style(method, index, data, cfg):
    if data.metadata.get("historical_protocol"):
        from plotting.historical_data import historical_style

        options = historical_style(method)
    elif method in style.STYLES:
        options = style.style(method)
    else:
        options = dict(
            color=style.plt.get_cmap("tab10")(index % 10),
            marker=["o", "s", "^", "D", "v"][index % 5],
            linewidth=1.2,
        )
    colored_denoiser = (
        data.experiment == "channel_denoising" and method == "pretrained_colored_first"
    )
    awgn_denoiser = data.experiment == "channel_denoising" and (
        method == "pretrained_first"
        or (method == "proposed" and data.metadata.get("historical_protocol"))
    )
    if method == "C_STMP" or colored_denoiser:
        options.update(color="#b83253", marker="o", linestyle="-", linewidth=1.7)
    elif method == "STMP" or awgn_denoiser:
        options.update(color="#2878b5", marker="s", linestyle="-", linewidth=1.4)
    options.update(
        markersize=3.5,
        markeredgewidth=0.7,
        linewidth=0.9 if options.get("linestyle", "-") == "-" else 0.65,
        clip_on=False,
    )
    return options | cfg["styles"].get(method, {})


def apply_axis(ax, axis, opts):
    if "labelpad" in opts:
        getattr(ax, axis + "axis").labelpad = opts["labelpad"]
    if "tickpad" in opts:
        ax.tick_params(axis=axis, pad=opts["tickpad"])
    if "label" in opts:
        getattr(ax, "set_" + axis + "label")(opts["label"])
    if "ticks" in opts:
        getattr(ax, "set_" + axis + "ticks")(
            opts["ticks"], **({"labels": opts["ticklabels"]} if "ticklabels" in opts else {})
        )
    if "limits" in opts:
        getattr(ax, "set_" + axis + "lim")(opts["limits"])


def panel(fig, slot, rows, data, cfg, metric, title):
    xkey = cfg["plot"]["x"]
    yopts = cfg["axes"].get(metric, {})
    ys = [value(r, metric) for r in rows]
    scale = yopts.get("scale", "auto" if metric == "aer" else "linear")
    if metric == "aer" and any(y < 0 or y > 1 for y in ys):
        raise ValueError("AER must be a probability")
    if scale == "auto":
        scale = "log" if metric == "aer" and min(ys) > 0 else "linear"
    has_log_zero = scale == "log" and min(ys) == 0
    zero_policy = yopts.get("zeros", "separate")
    zero_strip = has_log_zero and zero_policy == "separate"
    if scale == "log" and (min(ys) < 0 or (has_log_zero and zero_policy == "error")):
        raise ValueError("Nonpositive log-axis values; use linear scale or zeros=separate/clip")
    if zero_strip:
        inner = slot.subgridspec(
            2, 1, height_ratios=[5, max(1, len(data.methods) * 0.4)], hspace=0.08
        )
        ax = fig.add_subplot(inner[0])
        zero = fig.add_subplot(inner[1], sharex=ax)
        ax.tick_params(labelbottom=False)
        zero_labels = [
            cfg["labels"].get(m, data.metadata.get("labels", {}).get(m, style.LABELS.get(m, m)))
            for m in data.methods
        ]
        zero.set_yticks(range(len(data.methods)), labels=zero_labels, fontsize=7)
        zero.set_ylim(len(data.methods) - 0.5, -0.5)
        zero.set_ylabel("AER = 0" if metric == "aer" else "Observed zero", fontsize=8)
        bottom = zero
    else:
        ax = fig.add_subplot(slot)
        zero = None
        bottom = ax
    for i, method in enumerate(data.methods):
        group = sorted([r for r in rows if r["method"] == method], key=lambda r: value(r, xkey))
        x = np.asarray([value(r, xkey) for r in group])
        y = np.asarray([value(r, metric) for r in group])
        label = cfg["labels"].get(
            method, data.metadata.get("labels", {}).get(method, style.LABELS.get(method, method))
        )
        if data.experiment == "runtime_comparison":
            label += " (" + str(group[0].get("backend", "unspecified")) + ")"
        options = method_style(method, i, data, cfg)
        ax.plot(x, np.where(y == 0, np.nan, y) if zero_strip else y, label=label, **options)
        if zero is not None:
            # Separate method rows prevent coincident zero markers from hiding curves.
            zero.plot(x[y == 0], np.full(sum(y == 0), i), **(options | {"linestyle": "none"}))
        if cfg["plot"]["annotate"]:
            for xx, yy, r in zip(x, y, group):
                target = zero if zero_strip and yy == 0 else ax
                target.annotate(
                    str(value(r, cfg["plot"]["annotate"])),
                    (xx, i if target is zero else yy),
                    xytext=(3, 3),
                    textcoords="offset points",
                    fontsize=8,
                )
    xopts = cfg["axes"]["x"]
    xscale = xopts.get(
        "scale", "log" if xkey in ("variance", "mean_end_to_end_seconds") else "linear"
    )
    if xscale == "auto":
        xscale = "linear"
    xs = [value(r, xkey) for r in rows]
    if xscale == "log" and min(xs) <= 0:
        raise ValueError("Log x coordinates must be positive")
    ax.set_xscale(xscale)
    ax.set_yscale(scale)
    ax.set_ylabel({"nmse_db": "NMSE (dB)", "aer": "AER"}.get(metric, metric))
    xlabel = {
        "snr_db": "SNR (dB)",
        "frames": "Number of pilot frames",
        "users": "Number of users",
        "activity_probability": "Activity probability",
        "variance": "Complex AWGN variance",
        "mean_end_to_end_seconds": "Mean end-to-end time (s)",
    }.get(xkey, xkey)
    bottom.set_xlabel(xopts.get("label", xlabel))
    if xscale == "linear":
        bottom.set_xticks(sorted(set(xs)))
    if metric == "nmse_db" and scale == "linear":
        style.nmse_axis(ax, ys)
    if metric == "aer" and scale == "linear":
        ax.set_ylim(bottom=0)
    if scale == "log":
        positive = [y for y in ys if y > 0]
        if positive:
            lower = math.floor(math.log10(min(positive)))
            upper = math.ceil(math.log10(max(positive)))
            if lower == upper:
                lower -= 1
            ax.set_ylim(10.0**lower, 10.0**upper)
        else:
            ax.set_ylim(1e-5, 1)
    if yopts.get("tight"):
        visible_ys = [y for y in ys if scale != "log" or y > 0]
        if visible_ys and min(visible_ys) < max(visible_ys):
            ax.set_ylim(min(visible_ys), max(visible_ys))
    if scale == "log":
        ax.yaxis.set_minor_locator(LogLocator(base=10, subs=np.arange(2, 10)))
        ax.yaxis.set_minor_formatter(NullFormatter())
    apply_axis(bottom, "x", xopts)
    apply_axis(ax, "y", yopts)
    if has_log_zero and zero_policy == "clip":
        # Display-only placement at the final axis floor. Saved pooled counts,
        # probabilities and PLOT_DATA retain their exact zeros.
        floor = ax.get_ylim()[0]
        for line in ax.lines:
            line_y = np.asarray(line.get_ydata())
            line.set_ydata(np.where(line_y == 0, floor, line_y))
    for target in (ax, zero):
        if target is not None:
            target.grid(False, which="both")
            if cfg["figure"]["grid"]:
                target.grid(
                    True,
                    which="major",
                    color=cfg["figure"].get("major_grid_color", "#909090"),
                    alpha=cfg["figure"].get("major_grid_alpha", 0.8),
                    linewidth=cfg["figure"].get("major_grid_linewidth", 0.65),
                )
                if target is ax and scale == "log" and cfg["figure"].get("minor_grid", True):
                    target.grid(
                        True,
                        which="minor",
                        axis="y",
                        linestyle=":",
                        color=cfg["figure"].get("minor_grid_color", "#d4d4d4"),
                        alpha=cfg["figure"].get("minor_grid_alpha", 1.0),
                        linewidth=cfg["figure"].get("minor_grid_linewidth", 0.4),
                    )
            target.tick_params(direction="in", top=True, right=True)
            target.margins(x=0)
    ax.set_title(title if cfg["plot"]["show_panel_titles"] else "")
    if cfg["legend"]["show"]:
        legend_opts = {
            k: v
            for k, v in cfg["legend"].items()
            if k not in ("show", "groups", "combined_metrics")
        }
        groups = cfg["legend"].get("groups", [])
        if groups:
            if legend_opts["loc"] == "auto":
                legend_opts["loc"] = "best"
            handles = dict(zip(data.methods, ax.lines))
            legends = []
            for group in groups:
                selected = [handles[m] for m in group["methods"] if m in handles]
                if not selected:
                    continue
                opts = legend_opts | {k: v for k, v in group.items() if k != "methods"}
                legends.append(ax.legend(handles=selected, **opts))
            for legend in legends[:-1]:
                ax.add_artist(legend)
        elif cfg["legend"]["loc"] != "auto":
            ax.legend(**legend_opts)
    return ax, zero
