"""Compose and export figures from saved experiment results."""

import argparse
from dataclasses import asdict
import json
import math
from pathlib import Path

from workspace import CONFIGS
import plotting.style as style
from plotting.data import digest
from plotting.plot_selection import load_saved, select
from plotting.settings import DEFAULT, merge, resolve_config, prepare, value
from plotting.panels import method_style, apply_axis, panel


def render(data, out, cfg):
    """Validate saved plot data, then render all configured layouts."""
    return _render(data, out, cfg, prepare(data, cfg))


def _render(data, out, cfg, groups):
    metrics = cfg["plot"]["metrics"]
    facet = cfg["plot"]["facet"]
    layouts = []
    if "combined" in cfg["plot"]["panels"]:
        layouts.append((data.experiment, metrics))
    if "separate" in cfg["plot"]["panels"]:
        layouts.extend((data.experiment + "_" + m, [m]) for m in metrics)
    files = []
    legend_layouts = []
    with style.plt.rc_context():
        style.configure()
        style.plt.rcParams.update(
            {
                "font.family": cfg["figure"]["font_family"],
                "font.size": cfg["figure"]["font_size"],
                "axes.labelsize": cfg["figure"]["font_size"],
                "axes.titlesize": cfg["figure"]["font_size"],
                "xtick.labelsize": cfg["figure"]["font_size"],
                "ytick.labelsize": cfg["figure"]["font_size"],
            }
        )
        for name, selected_metrics in layouts:
            specs = [(g, m) for g in groups for m in selected_metrics]
            cols = (
                len(selected_metrics)
                if len(selected_metrics) > 1
                else min(len(groups), cfg["plot"]["facet_columns"])
            )
            nrows = math.ceil(len(specs) / cols)
            width, height = cfg["figure"]["panel_size"]
            if name != data.experiment and cfg["figure"]["separate_panel_size"] is not None:
                width, height = cfg["figure"]["separate_panel_size"]
            fig = style.plt.figure(figsize=(width * cols, height * nrows), layout="constrained")
            if cfg["figure"]["layout"]:
                fig.get_layout_engine().set(**cfg["figure"]["layout"])
            grid = fig.add_gridspec(nrows, cols)
            try:
                figure_cfg = cfg
                if name != data.experiment and cfg["legend"].get("combined_metrics") is not None:
                    # A standalone metric needs its own complete, independently placed legend.
                    figure_cfg = merge(
                        cfg, {"legend": {"combined_metrics": None, "groups": [], "loc": "auto"}}
                    )
                panels = []
                for i, (group, metric) in enumerate(specs):
                    rows = [r for r in data.rows if not facet or value(r, facet) == group]
                    metric_title = {
                        "nmse_db": (
                            "Channel denoising"
                            if data.experiment == "channel_denoising"
                            else "Channel estimation"
                        ),
                        "aer": "Activity detection",
                    }.get(metric, metric)
                    title = (str(group) + " — " if facet else "") + metric_title
                    panel_cfg = figure_cfg
                    legend_metrics = figure_cfg["legend"].get("combined_metrics")
                    show_here = (
                        name != data.experiment
                        or legend_metrics is None
                        or metric in legend_metrics
                    )
                    if not show_here:
                        panel_cfg = merge(figure_cfg, {"legend": {"show": False}})
                    ax, _ = panel(
                        fig, grid[i // cols, i % cols], rows, data, panel_cfg, metric, title
                    )
                    panels.append((ax, group, metric))
                if cfg["plot"]["title"]:
                    fig.suptitle(cfg["plot"]["title"])
                if (
                    figure_cfg["legend"]["show"]
                    and figure_cfg["legend"]["loc"] == "auto"
                    and not figure_cfg["legend"].get("groups")
                ):
                    from plotting.legend_layout import automatic_legend

                    fig.canvas.draw()
                    for ax, group, metric in panels:
                        if (
                            name == data.experiment
                            and cfg["legend"].get("combined_metrics") is not None
                            and metric not in cfg["legend"]["combined_metrics"]
                        ):
                            continue
                        chosen = automatic_legend(ax, data.methods, figure_cfg["legend"])
                        legend_layouts.append(
                            dict(figure=name, facet=group, metric=metric, groups=chosen)
                        )
                    fig.canvas.draw()
                for ext in cfg["export"]["formats"]:
                    p = out / (name + "." + ext)
                    fig.savefig(p, dpi=cfg["export"]["dpi"])
                    files.append(p)
                p = out / (name + "_preview.png")
                fig.savefig(p, dpi=cfg["export"]["preview_dpi"])
                files.append(p)
            finally:
                style.plt.close(fig)
    if legend_layouts:
        (out / "LEGEND_LAYOUT.json").write_text(
            json.dumps(legend_layouts, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )
    return files


def execute_config(experiment, argv):
    parser = argparse.ArgumentParser(
        description="Plot saved results using a JSON configuration; no inference/training"
    )
    parser.add_argument(
        "--config",
        type=Path,
        default=CONFIGS / "plots" / (experiment + ".json"),
        help="Defaults to the matching src/configs/plots/<experiment>.json",
    )
    parser.add_argument("--input", type=Path)
    parser.add_argument("--output", type=Path)
    parser.add_argument("--aer-scale", choices=["auto", "linear", "log"])
    args = parser.parse_args(argv)
    try:
        cfg = resolve_config(args.config, experiment, args.input, args.output)
        if args.aer_scale:
            cfg["axes"]["aer"]["scale"] = args.aer_scale
        out = Path(cfg["output"])
        if out.exists():
            raise ValueError("Output directory already exists; choose a new directory")
        data = select(load_saved(cfg["input"], experiment), cfg["selection"])
        groups = prepare(data, cfg)
        out.mkdir(parents=True)
        files = _render(data, out, cfg, groups)
        from plotting.common import caption

        notes = [
            "Only saved results are plotted; no inference or training.",
            "Scene and condition selection is recorded in CONFIG.json and PLOT_DATA.json.",
        ]
        if any(opts.get("zeros") == "clip" for opts in cfg["axes"].values()):
            notes.append(
                "Observed zeros are drawn at the logarithmic axis lower boundary for display only; saved statistics remain exactly zero."
            )
        else:
            notes.append(
                "On logarithmic axes, observed zeros are shown in a separate strip; they are never replaced by epsilon."
            )
        if data.metadata.get("limitations"):
            notes.append("Source limitations: " + str(data.metadata["limitations"]))
        if data.metadata.get("historical_protocol"):
            notes.append(
                "Historical Proposed curves are first-network denoisers; Genie uses truth."
            )
        description = caption(data, notes)
        for name, obj in [("CONFIG.json", cfg), ("PLOT_DATA.json", asdict(data))]:
            (out / name).write_text(
                json.dumps(obj, ensure_ascii=False, indent=2, allow_nan=False) + "\n",
                encoding="utf-8",
            )
        (out / "caption.txt").write_text(description + "\n", encoding="utf-8")
        if "pdf" in cfg["export"]["formats"]:
            includes = [
                r"\includegraphics[width=\linewidth]{" + p.name + "}"
                for p in files
                if p.suffix == ".pdf"
            ]
            (out / "figure_include.tex").write_text("\n".join(includes) + "\n", encoding="utf-8")
        manifest = dict(
            status="PLOTTED",
            experiment=experiment,
            scenes=data.scenes,
            methods=data.methods,
            config_source=str(args.config.resolve()),
            config_source_sha256=digest(args.config),
            source=data.metadata,
            inference_started=False,
            training_started=False,
            scripts={p.name: digest(p) for p in Path(__file__).parent.glob("*.py")},
            files={p.name: digest(p) for p in out.iterdir() if p.is_file()},
        )
        (out / "FIGURES.json").write_text(
            json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )
        print(
            json.dumps(
                dict(status="PLOTTED", scenes=data.scenes, path=str(out), files=len(files)),
                ensure_ascii=False,
            )
        )
        return 0
    except (ValueError, KeyError, TypeError, FileNotFoundError) as error:
        parser.error(str(error))
