"""Run an explicit plan, resume cached work, and record completion or failure."""

from contextlib import contextmanager
from pathlib import Path
import gc
import json
import os
import sys
import time
import traceback

from experiment import cases
from experiment import definitions as experiments
from experiment.planning import verify
from experiment.evaluation import receiver_result
from experiment.runtime import setup, activate
from experiment.reporting import finish
from receiver import registry as algorithms
from fileio import read_json, write_json, sha256


@contextmanager
def lock(cache):
    cache.mkdir(parents=True, exist_ok=True)
    path = cache / "RUNNING.lock"
    with path.open("x", encoding="utf-8") as stream:
        json.dump(dict(pid=os.getpid(), created_unix=time.time(), command=sys.argv), stream)
    try:
        yield
    finally:
        path.unlink()


def run(out, plan):
    import torch
    from threadpoolctl import threadpool_limits

    verify(plan)
    if any(s["factory"].startswith("algorithm.") for s in plan["algorithm_specs"].values()):
        raise ValueError(
            "Historical plan requires its frozen implementation; see archive/frozen_reproduction_20261107/README.md. Create a new plan to use current code."
        )
    if plan["execution_status"] == "DEFERRED_BY_USER":
        print(
            json.dumps(
                dict(
                    status="DEFERRED_BY_USER",
                    reason="This experiment is deferred by its configuration.",
                )
            )
        )
        return 0
    if (out / "COMPLETE.json").exists():
        for name, expected in read_json(out / "COMPLETE.json")["files"].items():
            if sha256(out / name) != expected:
                raise ValueError("Completed report changed: " + name)
        print(
            json.dumps(dict(status="ALREADY_COMPLETE", experiment=plan["experiment"])), flush=True
        )
        return 0
    device = setup(plan["device"])
    if device != plan["device"]:
        raise ValueError("Execution device must be resolved when making the plan")
    with lock(Path(plan["cache"])), threadpool_limits(4):
        models, warmed = {}, set()
        try:
            for scene in range(plan["scene_count"]):
                for index, cond in enumerate(plan["conditions"]):
                    folder = out / f"scene{scene:04d}" / f"condition{index:02d}"
                    if plan["experiment_kind"] == "denoiser":
                        results = experiments.get(plan["experiment"]).evaluate_case(
                            plan, models, scene, cond
                        )
                        for row, path in results:
                            write_json(
                                folder / (row["identity"]["method"] + ".json"),
                                dict(result=str(path), sha256=sha256(path)),
                            )
                    else:
                        for method in plan["methods"]:
                            public, truth, case, _ = cases.method_case(plan, scene, cond, method)
                            if method not in models:
                                models[method] = algorithms.build_algorithm(
                                    method,
                                    binding=plan["model_binding"],
                                    device=device,
                                    definitions=plan["algorithm_specs"],
                                )
                            activate(models, method, device)
                            row, path = receiver_result(
                                plan,
                                models[method],
                                method,
                                scene,
                                cond,
                                public,
                                truth,
                                case,
                                warmed,
                            )
                            write_json(
                                folder / (method + ".json"),
                                dict(result=str(path), sha256=sha256(path)),
                            )
                    write_json(
                        out / "STATUS.json",
                        dict(
                            stage="RUNNING",
                            pid=os.getpid(),
                            scene=scene + 1,
                            condition=index + 1,
                            scenes=plan["scene_count"],
                            conditions=len(plan["conditions"]),
                            updated_unix=time.time(),
                        ),
                    )
                    print(
                        json.dumps(
                            dict(
                                experiment=plan["experiment"],
                                scene=scene + 1,
                                condition=index + 1,
                                total_conditions=len(plan["conditions"]),
                            )
                        ),
                        flush=True,
                    )
            del models
            gc.collect()
            if device == "cuda":
                torch.cuda.empty_cache()
            verify(plan)
            return finish(out, plan)
        except BaseException:
            write_json(
                out / "failures" / f"{time.time_ns()}.json",
                dict(status="FAILED", traceback=traceback.format_exc(), pid=os.getpid()),
            )
            write_json(
                out / "STATUS.json", dict(stage="FAILED", pid=os.getpid(), updated_unix=time.time())
            )
            raise
