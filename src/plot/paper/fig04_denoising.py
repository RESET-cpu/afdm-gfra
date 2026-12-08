"""Render Figure 4 with both learned curves on top of the baselines."""
import json
from pathlib import Path
import sys
from unittest.mock import patch
from tempfile import TemporaryDirectory

import matplotlib
matplotlib.use("Agg")

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "src"))
from plot import channel_denoising as chart

SOURCE = ROOT / "results/paper"


def render(out):
    summary = json.loads((SOURCE / "denoising.json").read_bytes())
    assert summary["paired"] and len(summary["rows"]) == 42
    cfg = json.loads((chart.CONFIGS / "plots/channel_denoising.json").read_bytes())
    styles = cfg["styles"]
    styles["pretrained_white_first"]["zorder"] = 3
    styles["pretrained_first"]["zorder"] = 4
    styles["offgrid_sbl"]["marker"] = "^"
    styles["somp"]["color"] = "#157F78"
    with TemporaryDirectory() as tmp, patch.object(chart, "CONFIGS", Path(tmp)):
        (chart.CONFIGS / "plots").mkdir()
        chart.write_json(chart.CONFIGS / "plots/channel_denoising.json", cfg)
        chart.plot(out, summary)
    return out / "channel_denoising.pdf"
