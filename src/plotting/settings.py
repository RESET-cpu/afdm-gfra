"""Plot configuration defaults and checks at the JSON/data boundary."""

from copy import deepcopy
from pathlib import Path
import math

from plotting.data import read
from plotting.plot_selection import COORDINATES

DEFAULT = {
    "version": 1,
    "experiment": None,
    "input": None,
    "output": None,
    "selection": {"methods": None, "conditions": {}, "scenes": {}, "per_scene": None},
    "labels": {},
    "styles": {},
    "plot": {
        "x": None,
        "metrics": None,
        "facet": None,
        "facet_order": None,
        "panels": ["combined"],
        "title": "",
        "show_panel_titles": False,
        "annotate": None,
        "facet_columns": 2,
    },
    "axes": {
        "x": {"labelpad": 0, "tickpad": 4},
        "nmse_db": {"labelpad": 0, "tickpad": 4},
        "aer": {"scale": "log", "zeros": "separate", "labelpad": 0, "tickpad": 4},
    },
    "legend": {
        "show": True,
        "loc": "auto",
        "ncol": 1,
        "fontsize": 6,
        "groups": [],
        "combined_metrics": None,
        "frameon": True,
        "framealpha": 1,
        "fancybox": False,
        "handlelength": 2.6,
        "handletextpad": 0.4,
        "borderpad": 0.3,
        "labelspacing": 0.1,
    },
    "figure": {
        "panel_size": [1.75, 2.2],
        "separate_panel_size": [3.5, 2.2],
        "font_family": "Times New Roman",
        "font_size": 8.5,
        "layout": {"w_pad": 0.01, "h_pad": 0.02, "wspace": 0, "hspace": 0},
        "grid": True,
        "minor_grid": True,
        "major_grid_color": "#909090",
        "major_grid_alpha": 0.8,
        "major_grid_linewidth": 0.65,
    },
    "export": {"formats": ["pdf", "svg", "png"], "dpi": 600, "preview_dpi": 180},
}
AXIS_KEYS = {
    "label",
    "scale",
    "limits",
    "ticks",
    "ticklabels",
    "zeros",
    "tight",
    "labelpad",
    "tickpad",
}
STYLE_KEYS = {
    "color",
    "marker",
    "linestyle",
    "linewidth",
    "markersize",
    "markerfacecolor",
    "markeredgecolor",
    "markeredgewidth",
    "markevery",
    "alpha",
    "zorder",
    "clip_on",
}
LEGEND_KEYS = set(DEFAULT["legend"]) | {
    "bbox_to_anchor",
    "frameon",
    "framealpha",
    "fancybox",
    "title",
    "handlelength",
    "labelspacing",
    "handletextpad",
    "borderpad",
}


def merge(base, override):
    result = deepcopy(base)
    for k, v in override.items():
        result[k] = (
            merge(base[k], v) if isinstance(v, dict) and isinstance(base.get(k), dict) else v
        )
    return result


def reject_keys(value, allowed, name):
    if not isinstance(value, dict) or set(value) - set(allowed):
        raise ValueError(f"Unknown keys or non-object in {name}: {value}")


def resolve_config(path, experiment, input_override=None, output_override=None):
    path = Path(path).resolve()
    raw = read(path)
    reject_keys(raw, DEFAULT, "configuration")
    for key in ("selection", "plot", "figure", "export"):
        reject_keys(raw.get(key, {}), DEFAULT[key], key)
    reject_keys(
        raw.get("figure", {}).get("layout", {}),
        {"w_pad", "h_pad", "wspace", "hspace"},
        "figure.layout",
    )
    reject_keys(raw.get("legend", {}), LEGEND_KEYS, "legend")
    groups = raw.get("legend", {}).get("groups", [])
    if not isinstance(groups, list):
        raise ValueError("legend.groups must be a list")
    for group in groups:
        reject_keys(group, (LEGEND_KEYS - {"groups", "show"}) | {"methods"}, "legend.groups")
        if (
            not isinstance(group.get("methods"), list)
            or not group["methods"]
            or any(not isinstance(m, str) for m in group["methods"])
        ):
            raise ValueError("Each legend group needs a nonempty methods list")
    for key, opts in raw.get("axes", {}).items():
        reject_keys(opts, AXIS_KEYS, "axes." + key)
    for key, opts in raw.get("styles", {}).items():
        reject_keys(opts, STYLE_KEYS, "styles." + key)
    cfg = merge(DEFAULT, raw)
    if cfg["version"] != 1 or cfg["experiment"] not in (None, experiment):
        raise ValueError("Configuration version/experiment does not match this entry point")
    cfg["experiment"] = experiment
    for key, override in [("input", input_override), ("output", output_override)]:
        value = override or cfg[key]
        if not value:
            raise ValueError(f"Set {key} in JSON or --{key}")
        p = Path(value)
        cfg[key] = str(p.resolve() if override else (path.parent / p).resolve())
    if cfg["selection"]["per_scene"]:
        cfg["selection"]["per_scene"] = str(
            (path.parent / Path(cfg["selection"]["per_scene"])).resolve()
        )
    if not set(cfg["plot"]["panels"]) <= {"combined", "separate"} or not cfg["plot"]["panels"]:
        raise ValueError("plot.panels must contain combined and/or separate")
    if len(set(cfg["plot"]["panels"])) != len(cfg["plot"]["panels"]):
        raise ValueError("Duplicate panel layout")
    if not cfg["export"]["formats"] or not set(cfg["export"]["formats"]) <= {"pdf", "svg", "png"}:
        raise ValueError("export.formats supports pdf, svg and png")
    if any(
        type(cfg["export"][k]) is not int or cfg["export"][k] <= 0 for k in ("dpi", "preview_dpi")
    ):
        raise ValueError("Export DPI must be positive integers")
    if len(cfg["figure"]["panel_size"]) != 2 or min(cfg["figure"]["panel_size"]) <= 0:
        raise ValueError("figure.panel_size needs positive [width, height] in inches")
    separate_size = cfg["figure"]["separate_panel_size"]
    if separate_size is not None and (len(separate_size) != 2 or min(separate_size) <= 0):
        raise ValueError("figure.separate_panel_size needs positive [width, height] in inches")
    if type(cfg["plot"]["facet_columns"]) is not int or cfg["plot"]["facet_columns"] <= 0:
        raise ValueError("plot.facet_columns must be a positive integer")
    for opts in cfg["axes"].values():
        if opts.get("scale", "linear") not in ("linear", "log", "auto") or opts.get(
            "zeros", "separate"
        ) not in ("separate", "clip", "error"):
            raise ValueError("Invalid axis scale or zeros policy")
        if "limits" in opts and (
            len(opts["limits"]) != 2 or opts["limits"][0] >= opts["limits"][1]
        ):
            raise ValueError("Axis limits must be [lower, upper]")
        if opts.get("scale") == "log" and "limits" in opts and opts["limits"][0] <= 0:
            raise ValueError("Log axis limits must be positive")
        if "ticklabels" in opts and len(opts["ticklabels"]) != len(opts.get("ticks", [])):
            raise ValueError("ticklabels must match explicit ticks")
    return cfg


def value(row, key):
    return row["parameters"][key] if key in row["parameters"] else row[key]


def prepare(data, cfg):
    legend_groups = cfg["legend"].get("groups", [])
    if cfg["legend"]["show"] and legend_groups:
        grouped = [m for group in legend_groups for m in group["methods"]]
        if len(grouped) != len(set(grouped)) or any(grouped.count(m) != 1 for m in data.methods):
            raise ValueError("Legend groups must include each selected method exactly once")
    if data.experiment == "runtime_comparison":
        timing = str(data.metadata.get("timing", "")).lower()
        if (
            data.metadata.get("parallel_execution")
            or "concurrent" in timing
            or "contention" in timing
        ):
            raise ValueError(
                "Runtime comparison requires isolated measurements, not concurrent throughput"
            )
    plot = cfg["plot"]
    plot["x"] = plot["x"] or COORDINATES[data.experiment]
    plot["metrics"] = plot["metrics"] or (
        ["nmse_db"] if data.experiment == "channel_denoising" else ["nmse_db", "aer"]
    )
    if not isinstance(plot["metrics"], list) or len(set(plot["metrics"])) != len(plot["metrics"]):
        raise ValueError("plot.metrics must be a list of distinct saved numeric fields")
    legend_metrics = cfg["legend"].get("combined_metrics")
    if legend_metrics is not None and (
        not isinstance(legend_metrics, list)
        or not legend_metrics
        or not set(legend_metrics) <= set(plot["metrics"])
    ):
        raise ValueError("legend.combined_metrics must name plotted metrics")
    if data.experiment == "cross_channel" and plot["facet"] is None:
        plot["facet"] = "channel_model"
    if data.metadata.get("historical_protocol") and plot["x"] == "variance":
        plot["x"] = "snr_db"
    facet = plot["facet"]
    groups = list(dict.fromkeys(value(r, facet) for r in data.rows)) if facet else [None]
    if plot["facet_order"] is not None:
        if set(plot["facet_order"]) != set(groups) or len(plot["facet_order"]) != len(groups):
            raise ValueError(
                "facet_order must contain each selected facet once; filter using selection.conditions"
            )
        groups = plot["facet_order"]
    for group in groups:
        for method in data.methods:
            rows = [
                r
                for r in data.rows
                if r["method"] == method and (not facet or value(r, facet) == group)
            ]
            if not rows:
                raise ValueError(f"Missing curve: {method}, {group}")
            xs = [value(r, plot["x"]) for r in rows]
            if len(set(xs)) != len(xs):
                raise ValueError(
                    "Repeated x coordinates: select conditions or set plot.facet to separate them"
                )
            for key in [plot["x"]] + plot["metrics"]:
                if any(
                    not isinstance(value(r, key), (int, float)) or not math.isfinite(value(r, key))
                    for r in rows
                ):
                    raise ValueError(f"Not a finite numeric field: {key}")
            if (
                data.experiment == "runtime_comparison"
                and len({r.get("backend") for r in rows}) != 1
            ):
                raise ValueError("A runtime curve cannot mix backends")
    return groups
