"""Render the paired pilot summary with the original STMP values and axes clipping."""

import sys
from pathlib import Path
from tempfile import TemporaryDirectory

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt

RUN = Path(__file__).resolve().parent
sys.path.insert(0, str(RUN.parents[1] / "src"))

from fileio import read_json, sha256, write_json
from plot.style import LEGEND, axis_style, configure
from workspace import CONFIGS

Y_TICKS = tuple(range(-18, 7, 3))
Y_LIMITS = (Y_TICKS[0], Y_TICKS[-1])


def main():
    output = RUN / "final/pilot"
    summary_path = output / "SUMMARY.json"
    completion_path = output / "COMPLETE.json"
    completion = read_json(completion_path)
    summary = read_json(summary_path)
    assert summary["paired"] and summary["status"] == "COMPLETE"
    assert sha256(summary_path) == completion["summary_sha256"]
    style = read_json(CONFIGS / "plots/pilot_frames.json")
    frames = sorted({row["frames"] for row in summary["rows"]})

    configure()
    fig = plt.figure(figsize=(3.5, 2.56))
    ax = fig.add_axes((0.155, 0.39 / 2.56, 0.81, 2.08 / 2.56))
    for method in style["methods"]:
        rows = sorted((r for r in summary["rows"] if r["method"] == method), key=lambda r: r["frames"])
        assert [row["frames"] for row in rows] == frames
        values = [row["nmse_db"] for row in rows]
        # Let the axes clip the line joining the original samples.
        # A sample above the axes must not move to the frame boundary.
        if method != "STMP":
            assert all(Y_LIMITS[0] <= value <= Y_LIMITS[1] for value in values)
        line_style = style["styles"][method].copy()
        if isinstance(line_style["linestyle"], list):
            line_style["linestyle"] = tuple(line_style["linestyle"])
        ax.plot(frames, values, label=style["labels"][method], **line_style)
    axis_style(ax, "Number of pilot frames", frames)
    ax.set_yticks(Y_TICKS)
    ax.set_ylim(*Y_LIMITS)
    legend_style = LEGEND | dict(fontsize=7, handlelength=1.55, handletextpad=0.3,
                                columnspacing=0.70, labelspacing=0.20, borderaxespad=0.35)
    legend = ax.legend(loc="upper right", ncol=2, **legend_style)
    legend.get_frame().set_linewidth(0.45)

    with TemporaryDirectory(dir=output) as directory:
        staging = Path(directory)
        for name in completion["figure_hashes"]:
            fig.savefig(staging / name, dpi=300)
        for name in completion["figure_hashes"]:
            (staging / name).replace(output / name)
    plt.close(fig)
    completion["figure_hashes"] = {name: sha256(output / name) for name in completion["figure_hashes"]}
    completion["pilot_render"] = dict(
        y_limits_db=list(Y_LIMITS), y_ticks_db=list(Y_TICKS), stmp_clipping="axes_only",
        renderer_sha256=sha256(Path(__file__)),
    )
    write_json(completion_path, completion)


if __name__ == "__main__":
    main()
