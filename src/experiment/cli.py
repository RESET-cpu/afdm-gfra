"""Run and inspect the local Luo experiments."""

import argparse
import json
import sys
from pathlib import Path

from experiment import config, models
from fileio import read_json


def main():
    if sys.flags.optimize:
        raise SystemExit("Run without -O to retain experiment checks.")
    if sys.argv[1:2] == ["train"]:
        from train.cli import main as train

        return train(sys.argv[2:])
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    sub = parser.add_subparsers(dest="action")
    sub.add_parser("status", help="Show local results only (default)")
    sub.add_parser("assets", help="Verify inference weights and configuration")
    sub.add_parser("smoke", help="Run both GP-MP receivers for one iteration on CPU")
    sub.add_parser("train", help="Show the training commands with train --help")
    sub.add_parser(
        "prepare-stmp", help="Verify training data and copy the completed first stage locally"
    )
    sub.add_parser("import-stmp", help="Copy a completed STMP run").add_argument(
        "source", type=Path
    )
    sub.add_parser("resume", help="Start or resume all Q=12 panels on CPU and CUDA")
    sub.add_parser("report").add_argument("panel", choices=tuple(config.METHODS))
    run = sub.add_parser("run", help="Run one panel for the selected methods")
    run.add_argument("panel", choices=tuple(config.METHODS))
    run.add_argument("device", choices=["cpu", "cuda"])
    run.add_argument("methods", nargs="+")
    args = parser.parse_args()
    if args.action in (None, "status"):
        path = config.OUTPUT / "STATUS.json"
        status = read_json(path) if path.exists() else {"state": "NO_SUPERVISOR"}
        status["directory"] = str(config.OUTPUT)
        status["stmp_ready"] = (models.STMP_DIR / "receiver.json").is_file()
        print(json.dumps(status, indent=2))
        return 0
    if args.action == "import-stmp":
        models.install_stmp(args.source)
        return models.assets()
    if args.action == "prepare-stmp":
        return models.prepare_stmp()
    if args.action == "assets":
        return models.assets()
    if args.action == "smoke":
        from experiment.smoke import run

        return run()
    if args.action == "report":
        if not (config.OUTPUT / "PROTOCOL.json").exists():
            parser.error("No registered results in this copy")
        from experiment.report import summarize

        return summarize(args.panel)
    elif args.action == "run":
        allowed = config.METHODS[args.panel]
        if not set(args.methods).issubset(allowed):
            parser.error("Available methods: " + ", ".join(allowed))
        if args.panel in ("conv", "scan") and args.device == "cpu" and set(args.methods) != {"D"}:
            parser.error("Arms A, B and C require CUDA")
        if args.panel == "scan" and any(
            not config.record_path("conv", arm, config.REFERENCE_SNR, s).exists()
            for arm in args.methods
            for s in config.NMSE_SCENES
        ):
            parser.error("Run conv first for these arms")
        if "STMP" in args.methods:
            models.stmp_config(True)
        from experiment.run import run as run_panel

        return run_panel(args.panel, args.device, args.methods)
    else:
        if not (models.STMP_DIR / "receiver.json").exists():
            parser.error(
                "Full queue requires the completed STMP bundle. Use run for individual panels."
            )
        from experiment.scheduler import resume

        return resume()
