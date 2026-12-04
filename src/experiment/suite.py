"""Command-line entry for planning, inspecting, running and summarizing experiments.

Implementation lives in planning, cases, evaluation and execution. The imported
names keep existing experiment scripts usable while exposing their new owners.
"""

from pathlib import Path
import argparse
import json

from experiment.planning import (
    DEFAULT_OUTPUT,
    NAMES,
    PANEL_HASH,
    SMOKE_SEED,
    assets,
    experiment_config,
    make_plan,
    selections,
    verify,
)
from experiment.cases import prepared_case, method_case
from experiment.storage import checked_result
from experiment.evaluation import receiver_result
from experiment.execution import lock, run
from experiment.reporting import finish as summarize
from fileio import read_json, sha256


def main(name=None, argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=["plan", "run", "summarize", "inspect"])
    if name is None:
        parser.add_argument("--experiment", choices=NAMES, required=True)
    parser.add_argument("--output", type=Path)
    parser.add_argument("--config", type=Path, help="Experiment JSON; applies when creating a plan")
    parser.add_argument(
        "--catalog", type=Path, help="Algorithm catalog JSON; applies when creating a plan"
    )
    parser.add_argument("--cache", type=Path)
    parser.add_argument("--device", choices=["cuda", "cpu", "auto"], default="cuda")
    parser.add_argument(
        "--smoke", action="store_true", help="Use separate diagnostic seeds, never the formal panel"
    )
    parser.add_argument(
        "--scenes",
        type=int,
        help="Use the first N paired registry scenes (diagnostic seeds with --smoke)",
    )
    parser.add_argument(
        "--phase-mode",
        choices=["known", "estimated"],
        help="Use true phase or estimate phase; default: estimated",
    )
    parser.add_argument(
        "--noise-mode",
        choices=["known", "estimated"],
        help="Supply true noise variance or estimate it; default: estimated",
    )
    parser.add_argument("--values", type=float, nargs="+")
    parser.add_argument("--snr", type=float, nargs="+")
    parser.add_argument("--profiles", choices=["A", "B", "C", "D"], nargs="+")
    parser.add_argument(
        "--include-stmp", action="store_true", help="Opt in to the currently deferred STMP receiver"
    )
    parser.add_argument(
        "--methods", nargs="+", help="Override the configured method IDs when creating a plan"
    )
    args = parser.parse_args(argv)
    name = name or args.experiment
    if args.command == "plan":
        if args.device == "auto":
            import torch

            args.device = "cuda" if torch.cuda.is_available() else "cpu"
        make_plan(name, args)
        return 0
    if (
        any(
            value is not None
            for value in (
                args.config,
                args.catalog,
                args.methods,
                args.values,
                args.snr,
                args.profiles,
                args.scenes,
                args.phase_mode,
                args.noise_mode,
            )
        )
        or args.include_stmp
        or args.smoke
        or args.cache
    ):
        parser.error(
            "Selection options apply to plan only; create a plan in a new output directory, then run it"
        )
    out = (args.output or DEFAULT_OUTPUT / name).resolve()
    if read_json(out / "PLAN_HASH.json")["sha256"] != sha256(out / "PLAN.json"):
        raise ValueError("Saved plan changed")
    plan = read_json(out / "PLAN.json")
    if plan["experiment"] != name:
        raise ValueError("Wrong entrypoint for saved plan")
    if args.command == "inspect":
        verify(plan)
        print(
            json.dumps(
                dict(
                    status=plan["execution_status"],
                    mode=plan["mode"],
                    scenes=plan["scene_count"],
                    methods=plan["methods"],
                    phase_mode=plan["phase_mode"],
                    noise_mode=plan["noise_mode"],
                )
            )
        )
        return 0
    return run(out, plan) if args.command == "run" else summarize(out, plan)


if __name__ == "__main__":
    raise SystemExit(main())
