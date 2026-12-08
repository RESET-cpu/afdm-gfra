"""Render the activity probability plot at reduced height from the verified endpoint arrays."""
from pathlib import Path

import matplotlib as mpl
mpl.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.ticker import FormatStrFormatter
import numpy as np

ROOT = Path(__file__).resolve().parents[3]
SOURCE = ROOT / "results/paper"
STEM = "activity_probability_q12_i100"


def draw(arrays, folder):
    active = arrays["truth"]
    mpl.rcParams.update({"font.family":"Times New Roman", "font.size":8.5,
        "axes.linewidth":.6, "pdf.fonttype":42, "ps.fonttype":42, "mathtext.fontset":"stix",
        "svg.fonttype":"none", "svg.hashsalt":"luo-activity-q12-i100"})
    fig = plt.figure(figsize=(3.5,1.96),dpi=300)
    rng = np.random.default_rng(20261208)
    for x,mask,caption in [(.5425,~active,"(a) Inactive users"),(2.19,active,"(b) Active users")]:
        ax = fig.add_axes((x/3.5,.39/1.96,1.1875/3.5,1.48/1.96))
        ax.set(xlim=(-.54,1.54),ylim=(0,1),yticks=np.arange(0,1.01,.2))
        ax.yaxis.set_major_formatter(FormatStrFormatter("%.1f"))
        ax.grid(axis="y",color="#b9b9b9",alpha=.65,linewidth=.45)
        ax.set_axisbelow(True)
        ax.tick_params(direction="in",top=True,right=True,pad=3,length=3,width=.55)
        ax.set_xticks([0,1],["Classifier","Gaussian"],fontsize=8)
        ax.set_xlabel(caption,labelpad=1.6)
        ax.axhline(.5,color="#404040",ls=(0,(4,2.5)),lw=.7,zorder=1.8)
        offsets = rng.uniform(-.32,.32,mask.sum())
        for j,(name,color,marker) in enumerate([("classifier","#0072bd","o"),("gaussian","#d95319","s")]):
            z = arrays[name][mask]
            points = ax.scatter(j+offsets,z,s=2.35,c=color,marker=marker,linewidths=0,
                                alpha=.42,zorder=3,clip_on=False)
            np.testing.assert_array_equal(points.get_offsets()[:,1],z)
        if x < 1:
            ax.set_ylabel("Estimated activity probability",labelpad=3)
    fig.canvas.draw()
    renderer = fig.canvas.get_renderer()
    for ax in fig.axes:
        bounds = ax.get_tightbbox(renderer)
        assert fig.bbox.contains(*bounds.min) and fig.bbox.contains(*bounds.max)
        left,right = [t.get_window_extent(renderer) for t in ax.get_xticklabels()]
        assert right.x0 > left.x1
    for ext in ("png","pdf","svg"):
        fig.savefig(folder/f"{STEM}.{ext}",dpi=300,facecolor="white")
    plt.close(fig)


def render(out):
    path = SOURCE / "activity.npz"
    with np.load(path) as arrays:
        assert arrays["truth"].shape == (500, 40)
        for name in ("classifier", "gaussian"):
            p = arrays[name]
            assert p.shape == arrays["truth"].shape and np.all((0 <= p) & (p <= 1))
        draw(arrays, out)
    return out / f"{STEM}.pdf"
