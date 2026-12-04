"""Typography, axes, legends and panel layout."""

import math
from pathlib import Path

import matplotlib
import numpy as np

matplotlib.use('Agg')

import matplotlib.pyplot as plt
from matplotlib import font_manager
from matplotlib.legend import Legend
from matplotlib.ticker import LogFormatterMathtext, LogLocator, MaxNLocator, NullFormatter

from plot.data import historical_style, value


LABELS = {
    'STMP': 'STMP',
    'C_STMP': 'C-STMP',
    'offgrid_sbl': 'Off-grid SBL',
    'gnn': 'GNN-ASPL',
    'gamp': 'GAMP-SBL',
    'somp': 'SOMP',
    'STMP_gaussian': 'STMP (Gaussian evidence)',
    'noisy': 'Noisy query',
    'gaussian': 'Gaussian mean',
    'genie_bound': 'Genie (truth used)',
    'pretrained_first': 'Pretrained first score',
    'pretrained_colored_first': 'Colored-trained first score',
}
# Colors and baseline styles: historical baseline_comparison_600_20261017/report.py.
# User change: STMP is red, dashed, and uses hollow circles.
STYLES = {
    'STMP': dict(color='#b83253', marker='o', linestyle='--', linewidth=1.4),
    'C_STMP': dict(color='#2878b5', marker='s', linestyle='-', linewidth=1.7),
    'offgrid_sbl': dict(color='#20847c', marker='s', linestyle='--', linewidth=1.0),
    'gnn': dict(color='#745c9f', marker='^', linestyle='-.', linewidth=1.0),
    'gamp': dict(color='#b7802a', marker='D', linestyle=':', linewidth=1.0),
    'somp': dict(color='#6d7b8e', marker='x', linestyle='--', linewidth=1.0),
    'STMP_gaussian': dict(color='#20847c', marker='s', linestyle='--', linewidth=1.0),
    'noisy': dict(color='#6d7b8e', marker='x', linestyle='--', linewidth=1.0),
    'gaussian': dict(color='#20847c', marker='s', linestyle='--', linewidth=1.0),
    'genie_bound': dict(color='#b7802a', marker='D', linestyle=':', linewidth=1.0),
    'pretrained_first': dict(color='#b83253', marker='o', linestyle='--', linewidth=1.4),
    'pretrained_colored_first': dict(color='#2878b5', marker='^', linestyle='-', linewidth=1.4),
}


def configure():
    path = Path('C:/Windows/Fonts/times.ttf')
    if path.exists():
        font_manager.fontManager.addfont(str(path))
    font_manager.findfont('Times New Roman', fallback_to_default=False)
    plt.rcParams.update(
        {
            'font.family': 'Times New Roman',
            'mathtext.fontset': 'stix',
            'font.size': 10,
            'axes.labelsize': 11,
            'axes.titlesize': 11,
            'xtick.labelsize': 10,
            'ytick.labelsize': 10,
            'legend.fontsize': 9,
            'axes.linewidth': 0.6,
            'axes.spines.top': True,
            'axes.spines.right': True,
            'figure.facecolor': 'white',
            'axes.facecolor': 'white',
            'savefig.facecolor': 'white',
            'pdf.fonttype': 42,
            'ps.fonttype': 42,
            'svg.fonttype': 'path',
            'axes.unicode_minus': False,
        }
    )


def style(method):
    if method not in STYLES:
        raise ValueError(f'Add an explicit, stable plotting style for method {method}.')
    return dict(STYLES[method], markersize=6, markeredgewidth=1.1, markerfacecolor='white')


def axes_style(ax, xlabel, ylabel, xvalues, xscale='linear', yscale='linear'):
    ax.set_xlabel(xlabel, labelpad=3)
    ax.set_ylabel(ylabel, labelpad=4)
    ax.set_xscale(xscale)
    ax.set_yscale(yscale)
    ax.tick_params(which='both', direction='in', top=True, right=True, length=3, width=0.55, pad=3)
    ax.tick_params(which='minor', length=1.7, width=0.4)
    ax.grid(True, which='major', color='#b9b9b9', linewidth=0.45, alpha=0.8)
    if xscale == 'linear':
        ax.set_xticks(sorted(set(xvalues)))
    # Put the first and last measured coordinates on the frame, as in the reference.
    ax.margins(x=0, y=0.04)
    if yscale == 'log':
        ax.yaxis.set_major_locator(LogLocator(base=10))
        ax.yaxis.set_major_formatter(LogFormatterMathtext(base=10))
        ax.yaxis.set_minor_locator(LogLocator(base=10, subs=np.arange(2, 10)))
        ax.yaxis.set_minor_formatter(NullFormatter())
        ax.grid(True, which='minor', axis='y', color='#d4d4d4', linestyle=':', linewidth=0.4)
    else:
        ax.yaxis.set_major_locator(MaxNLocator(nbins=5))
    legend = ax.legend(
        loc='best',
        frameon=True,
        fancybox=False,
        framealpha=1,
        facecolor='white',
        edgecolor='#777777',
        handlelength=2.4,
        borderpad=0.35,
        labelspacing=0.25,
        handletextpad=0.55,
        borderaxespad=0.45,
    )
    legend.get_frame().set_linewidth(0.45)


def nmse_axis(ax, values):
    lower = 5 * math.floor(min(values) / 5)
    # Current receiver curves end at 0 dB; retain positive results in other experiments.
    upper = max(0, 5 * math.ceil(max(values) / 5))
    if lower == upper:
        lower -= 5
    ax.set_ylim(lower, upper)
    ax.set_yticks(np.arange(lower, upper + 1, 5))


def compact_layout(fig):
    # Keep physical publication dimensions, while fitting labels close to page edges.
    fig.tight_layout(pad=0.25, w_pad=0.7, h_pad=1.0)


def aer_scale(values, requested='auto'):
    if any(v < 0 or v > 1 or not math.isfinite(v) for v in values):
        raise ValueError('AER must be a probability in [0,1].')
    if requested == 'log' and any(v == 0 for v in values):
        raise ValueError(
            'Observed zero AER cannot be plotted on a log axis. Use --aer-scale auto or linear; zeros are never replaced.'
        )
    return (
        ('linear' if any(v == 0 for v in values) else 'log') if requested == 'auto' else requested
    )


def panel(ax, data, parameter, xlabel, metric, *, xscale='linear', requested_aer_scale='auto'):
    xvalues = []
    yvalues = []
    for method in data.methods:
        group = sorted(
            (r for r in data.rows if r['method'] == method),
            key=lambda r: r['parameters'][parameter],
        )
        x = [r['parameters'][parameter] for r in group]
        y = [r[metric] for r in group]
        if len(x) != len(set(x)):
            raise ValueError(
                'Repeated x values: split channel profiles or other conditions before plotting.'
            )
        ax.plot(x, y, label=LABELS.get(method, method), clip_on=False, **style(method))
        xvalues.extend(x)
        yvalues.extend(y)
    if xscale == 'log' and any(x <= 0 for x in xvalues):
        raise ValueError('Log x coordinates must be positive.')
    scale = aer_scale(yvalues, requested_aer_scale) if metric == 'aer' else 'linear'
    axes_style(ax, xlabel, 'AER' if metric == 'aer' else 'NMSE (dB)', xvalues, xscale, scale)
    if metric == 'aer':
        if scale == 'linear':
            ax.set_ylim(bottom=0)
        else:
            lower = 10 ** math.floor(math.log10(min(yvalues)))
            upper = max(yvalues) * 1.08
            ax.set_ylim(lower, upper)
    else:
        nmse_axis(ax, yvalues)
    return scale


def save(fig, out, name):
    compact_layout(fig)
    for suffix in ('pdf', 'svg', 'png'):
        fig.savefig(out / f'{name}.{suffix}', dpi=600)
    fig.savefig(out / f'{name}_preview.png', dpi=180)
    plt.close(fig)


def receiver_sweep(data, out, name, parameter, xlabel, requested_aer_scale='auto'):
    fig, axes = plt.subplots(1, 2, figsize=(7.16, 2.90))
    scale = None
    for ax, metric, title in zip(
        axes, ('nmse_db', 'aer'), ('(a) Channel estimation', '(b) Activity detection')
    ):
        s = panel(ax, data, parameter, xlabel, metric, requested_aer_scale=requested_aer_scale)
        if metric == 'aer':
            scale = s
        ax.set_title(title, pad=4)
    save(fig, out, name)
    outputs = [(name, True)]
    for metric, suffix in (('nmse_db', 'nmse'), ('aer', 'aer')):
        fig, ax = plt.subplots(figsize=(3.5, 2.65))
        panel(ax, data, parameter, xlabel, metric, requested_aer_scale=requested_aer_scale)
        save(fig, out, name + '_' + suffix)
        outputs.append((name + '_' + suffix, False))
    return outputs, [
        f'AER is plotted as a probability on a {scale} axis; observed zeros are never replaced.'
    ]


POSITIONS = [
    'upper right',
    'lower left',
    'upper left',
    'lower right',
    'center right',
    'center left',
    'upper center',
    'lower center',
]


def automatic_legend(ax, methods, options):
    """Try a whole legend, then two groups, then an outside legend.

    Called after the figure's initial layout, so collisions are checked in
    display coordinates, including marker clearance, rather than data units.
    No axis limit or tick is modified to make room for a legend.
    """
    renderer = ax.figure.canvas.get_renderer()
    handles = dict(zip(methods, ax.lines))
    base = {
        k: v
        for k, v in options.items()
        if k not in ('show', 'groups', 'loc', 'bbox_to_anchor', 'combined_metrics')
    }
    columns = list(dict.fromkeys([base.pop('ncol', 1), 1, 2]))
    paths = [
        (
            line.get_path().transformed(line.get_transform()),
            max(line.get_markersize() / 2, line.get_linewidth()) * ax.figure.dpi / 72 + 1,
        )
        for line in ax.lines
    ]

    def make(group, loc, ncol, anchor=None):
        kw = dict(base, loc=loc, ncol=ncol)
        if anchor is not None:
            kw['bbox_to_anchor'] = anchor
        legend = Legend(
            ax, [handles[m] for m in group], [handles[m].get_label() for m in group], **kw
        )
        legend.set_in_layout(False)
        return legend

    def candidates(group):
        for ncol in columns:
            if ncol > len(group):
                continue
            for loc in POSITIONS:
                legend = make(group, loc, ncol)
                box = legend.get_window_extent(renderer)
                if not (ax.bbox.contains(box.x0, box.y0) and ax.bbox.contains(box.x1, box.y1)):
                    continue
                if any(path.intersects_bbox(box.padded(pad), filled=False) for path, pad in paths):
                    continue
                if any(
                    text.get_visible() and text.get_window_extent(renderer).overlaps(box)
                    for text in ax.texts
                ):
                    continue
                yield legend, box, dict(methods=group, loc=loc, ncol=ncol)

    selected = None
    for legend, box, record in candidates(methods):
        selected = [(legend, record)]
        break
    if selected is None and len(methods) > 1:
        primary = [m for m in methods if m in ('GP_MP', 'GP_MP_EP', 'C_STMP', 'STMP')]
        other = [m for m in methods if m not in primary]
        splits = []
        if len(primary) >= 2 and len(other) >= 2:
            splits.append((primary, other))
        midpoint = (len(methods) + 1) // 2
        splits.append((methods[:midpoint], methods[midpoint:]))
        for left, right in splits:
            a, b = list(candidates(left)), list(candidates(right))
            for la, ba, ra in a:
                for lb, bb, rb in b:
                    if not ba.padded(2).overlaps(bb):
                        selected = [(la, ra), (lb, rb)]
                        break
                if selected:
                    break
            if selected:
                break
    if selected is None:
        # Constrained layout reserves space outside the axes, not extra data range.
        columns = min(2, len(methods))
        legend = make(methods, 'upper center', columns, (0.5, -0.20))
        if legend.get_window_extent(renderer).width > ax.figure.bbox.width - 8:
            columns = 1
            legend = make(methods, 'upper center', columns, (0.5, -0.20))
        legend.set_in_layout(True)
        selected = [(legend, dict(methods=methods, loc='outside below', ncol=columns))]
    for legend, _ in selected[:-1]:
        ax.add_artist(legend)
    ax.legend_ = selected[-1][0]
    return [record for _, record in selected]


def method_style(method, index, data, cfg):
    if data.metadata.get("historical_protocol"):
        options = historical_style(method)
    elif method in STYLES:
        options = style(method)
    else:
        options = dict(
            color=plt.get_cmap("tab10")(index % 10),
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


def draw_panel(fig, slot, rows, data, cfg, metric, title):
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
            cfg["labels"].get(m, data.metadata.get("labels", {}).get(m, LABELS.get(m, m)))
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
            method, data.metadata.get("labels", {}).get(method, LABELS.get(method, method))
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
        nmse_axis(ax, ys)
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
