"""Geometry and curve styles used for the adopted convergence plot."""
import matplotlib
import numpy as np
import pymupdf

matplotlib.use("Agg")
import matplotlib.pyplot as plt

from plot.convergence import styles
from plot.style import LEGEND, axis_style, configure

LABELS = dict(A=("Generative", "Classifier"), B=("Generative", "Gaussian"),
              C=("Gaussian", "Classifier"), D=("Gaussian", "Gaussian"))

def geometry(filename):
    with pymupdf.open(filename) as pdf:
        page = pdf[0]
        axes = [d["rect"] for d in page.get_drawings() if d["width"]
                and abs(d["width"]-.6)<1e-4 and d["rect"].height>100 and d["rect"].width<.01]
        return [page.rect.width, page.rect.height, min(r.x0 for r in axes),
                max(r.x1 for r in axes), min(r.y0 for r in axes), max(r.y1 for r in axes)]


def draw(data, folder, limit, weights, reference, *, legend_panel=1, mark_each=False):
    configure()
    plt.rcParams.update({"svg.hashsalt": "luo-damping", "path.simplify": False})
    width, height, left, right, top, bottom = np.round(reference, 3)
    count = len(weights)
    assert count in (1, 2) and 0 <= legend_panel < count
    gap = 21.5 if count == 2 else 0
    panel = (right-left-gap)/count
    fig = plt.figure(figsize=(width/72, height/72), dpi=300)
    xs = np.arange(1, limit+1)
    z = np.array([rows[w]["nmse_db"] for w in weights for rows in data.values()])
    assert np.isfinite(z).all() and z.shape == (4*count, limit)
    low = min(-15, 5*np.floor((z.min()-.35)/5))
    legend_peak = z.reshape(count, 4, limit)[legend_panel].max()
    space = .19 if count == 1 else .27
    high = max(15, 5*np.ceil((z.max()+.35)/5),
               5*np.ceil((legend_peak+space*abs(low))/(1-space)/5))
    for j, w in enumerate(weights):
        ax = fig.add_axes(((left+j*(panel+gap))/width, (height-bottom)/height,
                           panel/width, (bottom-top)/height))
        for m, cfg in styles().items():
            prior, rule = LABELS[m]
            label = prior+" + "+("classifier" if rule == "Classifier" else rule)
            y = data[m][w]["nmse_db"]
            marker = dict(markersize=2.1, markeredgewidth=.58) if mark_each else dict(markersize=2.7)
            h, = ax.plot(xs, y, label=label, markevery=1 if mark_each else 3, clip_on=False,
                         zorder=4 if m in "AC" else 3, **(cfg | marker))
            np.testing.assert_array_equal(h.get_ydata(), y)
            np.testing.assert_array_equal(h.get_xdata(), xs)
        axis_style(ax, "Iteration number", range(0,limit+1,5 if count == 1 else 10))
        if j:
            ax.set_ylabel("")
        ax.set_ylim(low, high)
        ax.set_yticks(np.arange(low, high+1, 5))
    ax = fig.axes[legend_panel]
    leg = ax.legend(loc="upper center" if count == 1 else "upper right", ncol=3-count,
                    **dict(LEGEND, fontsize=7.4, handlelength=1.8, handletextpad=.30,
                           labelspacing=.14, borderpad=.26, borderaxespad=.40))
    for m, h in zip(LABELS, leg.get_lines(), strict=True):
        if m in "BD":
            _, pattern = styles()[m]["linestyle"]
            shift = (pattern[0]/2 - 7.4*1.8/(2*h.get_linewidth())) % sum(pattern)
            h.set_linestyle((shift, pattern))
    leg.get_frame().set_linewidth(.45)
    fig.canvas.draw()
    box = leg.get_window_extent()
    assert ax.bbox.contains(*box.min) and ax.bbox.contains(*box.max)
    for h in ax.lines:
        assert not h.get_path().transformed(h.get_transform()).intersects_bbox(
            box.padded(2*fig.dpi/72), filled=False), h.get_label()
    bounds = [ax.get_tightbbox(fig.canvas.get_renderer()) for ax in fig.axes]
    assert count == 1 or bounds[0].x1 < bounds[1].x0
    assert all(b.x0>0 and b.x1<fig.bbox.x1 and b.y0>0 and b.y1<fig.bbox.y1 for b in bounds)
    for ext in ("pdf", "svg", "png"):
        fig.savefig(folder/f"convergence.{ext}", dpi=300)
    plt.close(fig)
    measured = geometry(folder/"convergence.pdf")
    np.testing.assert_allclose(measured,reference,atol=1e-3,rtol=0)
    return dict(denoising=reference, convergence=measured, unit="PDF points",
                order=["width","height","left","right","top","bottom"])
