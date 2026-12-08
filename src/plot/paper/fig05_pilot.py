"""Use the approved pilot renderer with the original Q=12 selection and style."""
from hashlib import sha256
import json
from pathlib import Path
import shutil
from unittest.mock import patch

import render_pilot

DATA = Path(__file__).resolve().parents[3] / "results/paper"


def render(out):
    folder = out / "final/pilot"
    folder.mkdir(parents=True)
    shutil.copyfile(DATA / "pilot.json", folder / "SUMMARY.json")
    manifest = json.loads((DATA / "manifest.json").read_bytes())
    completion = dict(summary_sha256=manifest["sha256"]["pilot.json"],
                      figure_hashes={f"pilot_frames.{ext}": None for ext in ("pdf", "png", "svg")})
    (folder / "COMPLETE.json").write_text(json.dumps(completion), encoding="utf8")
    with patch.object(render_pilot, "RUN", out):
        render_pilot.main()
    if sha256((folder / "pilot_frames.png").read_bytes()).hexdigest() != manifest["pilot_png_sha256"]:
        raise ValueError("Pilot PNG differs from the approved rendering")
    return folder / "pilot_frames.pdf"
