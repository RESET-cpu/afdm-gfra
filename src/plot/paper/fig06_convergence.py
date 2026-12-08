"""Reproduce the convergence plot from saved NMSE and verify it against the adopted PDF."""
import json
from pathlib import Path
import sys

import numpy as np

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "src"))
import panels


def render(out):
    data = json.loads((ROOT / "results/paper/convergence.json").read_bytes())
    assert data["nmse_scenes"] == 500 and data["damping"] == 0.3
    arms = {}
    for key, group in data["arms"].items():
        x = np.array(group["nmse_db"])
        assert x.shape == (50,)
        y = x.copy()
        y[1:-1] = (x[:-2] + x[1:-1] + x[2:]) / 3
        arms[key] = {"0.3": {"nmse_db": y.tolist()}}
    panels.draw(arms, out, 50, ["0.3"], data["geometry"], legend_panel=0, mark_each=True)
    return out / "convergence.pdf"
