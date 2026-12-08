"""Rebuild the selected manuscript figures from saved results and check their appearance."""
import argparse
import sys
from importlib import import_module
from pathlib import Path
import shutil
from tempfile import TemporaryDirectory

import matplotlib
import pymupdf

from check import verify

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "src"))
PAPER = ROOT / "paper"
BUILD = PAPER / "build/figures_04_07"
FIGURES = {
    "4": ("fig04_denoising", "channel_denoising"),
    "5": ("fig05_pilot", "pilot_frames"),
    "6": ("fig06_convergence", "convergence_ma3"),
    "7": ("fig07_activity", "activity_estimates"),
}


def rebuild(number):
    module, stem = FIGURES[number]
    adopted = PAPER / "figures" / f"{stem}.pdf"
    with TemporaryDirectory() as tmp, matplotlib.rc_context():
        pdf = import_module(module).render(Path(tmp))
        with pymupdf.open(pdf) as a, pymupdf.open(adopted) as b:
            if (len(a) != 1 or len(b) != 1 or a[0].rect != b[0].rect or
                    a[0].get_pixmap(dpi=300).samples != b[0].get_pixmap(dpi=300).samples):
                raise ValueError(f"Figure {number} differs from {adopted}")
        BUILD.mkdir(parents=True, exist_ok=True)
        for ext in (".pdf", ".png", ".svg"):
            shutil.copyfile(pdf.with_suffix(ext), BUILD / (stem + ext))
    print(f"Figure {number}: {stem} matches at 300 dpi")


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("Run without -O to retain checks")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("numbers", nargs="*", metavar="FIG", help="4, 5, 6 or 7 (default: all)")
    args = parser.parse_args()
    if set(args.numbers) - FIGURES.keys():
        parser.error("Choose from 4, 5, 6 and 7")
    verify()
    for number in args.numbers or FIGURES:
        rebuild(number)
