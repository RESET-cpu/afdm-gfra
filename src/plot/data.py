"""Published method names and saved-curve selection."""

import math


METHOD_NAMES = {
    'C_STMP': 'GP_MP',
    'C_STMP_phase_frontend_marginal_20261104': 'GP_MP_PE',
    'GP_MP_EP': 'GP_MP_PE',
    'offgrid_sbl_13': 'offgrid13',
    'offgrid_sbl_25': 'offgrid25',
    'proposed': 'pretrained_first',
}


def canonical(value):
    """Accept the method IDs retained in the original saved figure data."""
    if isinstance(value, dict):
        return {METHOD_NAMES.get(k, k): canonical(v) for k, v in value.items()}
    if isinstance(value, list):
        return [canonical(v) for v in value]
    return METHOD_NAMES.get(value, value) if isinstance(value, str) else value


COORDINATES = dict(
    snr_comparison='snr_db',
    pilot_frames='frames',
    user_count='users',
    activity_probability='activity_probability',
    cross_channel='snr_db',
    channel_denoising='variance',
    runtime_comparison='mean_end_to_end_seconds',
    density_ratio_ablation='snr_db',
)


def historical_style(method):
    from plot import style

    if method in ('proposed', 'proposed_small'):
        selected = style.style('pretrained_first')
        if method == 'proposed_small':
            selected['color'] = '#e86d8a'
        return selected
    selected = style.style(method)
    if method == 'noisy':
        selected.update(marker='+', linestyle=':', color='#8994a3')
    elif method == 'gaussian':
        selected.update(marker='v', linestyle='--', color='#b08d26')
    elif method == 'genie_bound':
        selected.update(marker='x', linestyle='-.', color='#438b67')
    return selected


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
