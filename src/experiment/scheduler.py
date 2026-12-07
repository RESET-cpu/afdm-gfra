"""Schedule the requested CPU and CUDA experiments and render complete panels."""

import datetime
import os
import subprocess
import sys
import time

from experiment import config
from experiment.models import stmp_config
from experiment.records import freeze, write_record
from workspace import ROOT

LOG = config.OUTPUT / "logs"
LANES = {
    "den_gpu": ["denoise cuda pretrained_white_first pretrained_first"],
    "den_cpu": ["denoise cpu elementwise_mmse noisy genie_bound somp offgrid_sbl"],
    "pilot_cpu": ["pilot cpu gnn offgrid_fixed offgrid_sbl"],
    "pilot_dense": ["pilot cpu offgrid13 offgrid25"],
    "ablation_cpu": ["conv cpu D", "scan cpu D"],
    "ablation_gpu": ["conv cuda A B C", "scan cuda A B C"],
    "pilot_gpu": ["pilot cuda GP_MP GP_MP_PE"],
    "stmp": ["pilot cuda STMP"],
}


def counts():
    return {
        panel: {
            method: sum(1 for _ in (config.OUTPUT / "data" / panel / method).glob("*/*.json"))
            for method in methods
        }
        for panel, methods in config.METHODS.items()
    }


def free():
    return int(
        subprocess.check_output(
            ["nvidia-smi", "--query-gpu=memory.free", "--format=csv,noheader,nounits"], text=True
        ).splitlines()[0]
    )


def launch(tag, args):
    with (LOG / (tag + ".log")).open("a", encoding="utf8") as log:
        print(time.ctime(), args, file=log, flush=True)
        return subprocess.Popen(
            [sys.executable, "-B", "-u", "-X", "utf8", str(ROOT / "run_experiments.py"), *args],
            cwd=ROOT,
            stdout=log,
            stderr=subprocess.STDOUT,
            env=dict(
                os.environ,
                OMP_NUM_THREADS="2",
                MKL_NUM_THREADS="2",
                OPENBLAS_NUM_THREADS="2",
                PYTHONUTF8="1",
            ),
        )


def resume():
    LOG.mkdir(parents=True, exist_ok=True)
    lock = (config.OUTPUT / "queue.lock").open("a+")
    if os.name == "nt":
        import msvcrt

        msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
    else:
        import fcntl

        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    stmp_config(True)
    spec_hash = freeze()
    active = {}
    failed = {}
    done = []
    reports = {}
    waiting = {}
    while True:
        for tag, (proc, cmd) in list(active.items()):
            if proc.poll() is None:
                continue
            del active[tag]
            if proc.returncode:
                failed[tag] = dict(command=cmd, exit=proc.returncode)
            elif tag.startswith("report_"):
                reports[tag] = "COMPLETE"
            else:
                done.append(cmd)
        waiting = {}
        for tag, commands in LANES.items():
            if tag in active or tag in failed:
                continue
            cmd = next((c for c in commands if c not in done), None)
            if not cmd:
                continue
            if tag == "pilot_gpu" and LANES["den_gpu"][0] not in done and "den_gpu" not in failed:
                waiting[tag] = "after short denoising GPU lane"
                continue
            if " cuda " in cmd and free() < 2500:
                waiting[tag] = "GPU free < 2500 MiB"
                continue
            active[tag] = (launch(tag, ["run", *cmd.split()]), cmd)
        stats = counts()
        for kind, target in config.RECORD_COUNTS.items():
            tag = "report_" + kind
            if tag in active or tag in failed or tag in reports:
                continue
            if all(n == target for n in stats[kind].values()):
                active[tag] = (launch(tag, ["report", kind]), kind)
        state = (
            "RUNNING"
            if active or waiting
            else (
                "COMPLETE" if not failed and len(reports) == len(config.METHODS) else "INCOMPLETE"
            )
        )
        write_record(
            config.OUTPUT / "STATUS.json",
            dict(
                state=state,
                pid=os.getpid(),
                updated=datetime.datetime.now().astimezone().isoformat(timespec="seconds"),
                protocol_sha256=spec_hash,
                counts=stats,
                active={k: [p.pid, c] for k, (p, c) in active.items()},
                waiting=waiting,
                done=done,
                errors=failed,
                reports=reports,
            ),
        )
        if state != "RUNNING":
            return int(state != "COMPLETE")
        time.sleep(15)
