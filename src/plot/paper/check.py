"""Verify the four plotting inputs and recompute Table IV without model weights."""
from decimal import Decimal, ROUND_HALF_UP
from hashlib import sha256
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
DATA = ROOT / "results/paper"


def verify():
    manifest = json.loads((DATA / "manifest.json").read_bytes())
    for file, digest in manifest["sha256"].items():
        if sha256((DATA / file).read_bytes()).hexdigest() != digest:
            raise ValueError(f"Hash mismatch: {file}")
    renderer = Path(__file__).with_name("render_pilot.py")
    if sha256(renderer.read_bytes()).hexdigest() != manifest["pilot_renderer_sha256"]:
        raise ValueError("Pilot renderer differs from the approved version")
    data = json.loads((DATA / "convergence.json").read_bytes())
    table = (ROOT / "paper/tables/aer.tex").read_text(encoding="utf8")
    n = data["aer_scenes"] * data["parameters"]["users"]
    if n != 20000 or data["aer_iterations"] != [50]:
        raise ValueError("Unexpected Table IV sample size or iteration")
    for arm, prior, rule in (("A", "Generative", "Classifier"), ("B", "Generative", "Gaussian"),
                             ("C", "Gaussian", "Classifier"), ("D", "Gaussian", "Gaussian")):
        row = data["arms"][arm]
        errors = row["misses_50"] + row["false_alarms_50"]
        rate = (Decimal(errors * 100) / n).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
        if f"{prior} & {rule} & {rate} " not in table:
            raise ValueError(f"Incorrect Table IV rate for {arm}")
        print(arm, f"{errors}/{n}", f"{rate}%")


if __name__ == "__main__":
    verify()
    print("Figure inputs and Table IV verified.")
