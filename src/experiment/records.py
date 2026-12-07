"""Bind each result to the local source, settings and model selection."""

import time

from experiment import config
from experiment.models import stmp_config, verify_models
from fileio import read_json, sha256, write_json
from workspace import CONFIGS, ROOT, SOURCE


def write_record(path, row):
    # Windows readers may briefly hold the destination during an atomic rename.
    for attempt in range(20):
        try:
            write_json(path, row)
            return
        except PermissionError:
            if attempt == 19:
                raise
            time.sleep(0.1)


def freeze():
    path = config.OUTPUT / "PROTOCOL.json"
    inputs = [*sorted(SOURCE.rglob("*.py")), *sorted(CONFIGS.rglob("*.json")), ROOT / "FINAL.json"]
    settings = dict(
        gp_binding=verify_models(),
        stmp_first=stmp_config(False)["first_checkpoint_sha256"],
        pilot=config.PILOT,
        ablation=config.ABLATION,
        denoising=config.DENOISING,
        reference="Noise variance uses the clean received power of the actual pilot frames in each scene.",
        inputs={p.relative_to(ROOT).as_posix(): sha256(p) for p in inputs},
    )
    if path.exists():
        if read_json(path) != settings:
            raise ValueError("Implementation, experiment settings or checkpoints changed")
    else:
        write_record(path, settings)
    return sha256(path)


class Results:
    def __init__(self):
        self.digest = freeze()

    def pending(self, path):
        if not path.exists():
            return True
        row = read_json(path)
        if row["status"] != "COMPLETE" or row["protocol_sha256"] != self.digest:
            raise ValueError(f"Invalid or mismatched result: {path}")
        if row.get("method") == "STMP" and row["stmp_sha256"] != sha256(
            config.OUTPUT / "STMP.json"
        ):
            raise ValueError(f"Different STMP binding: {path}")
        return False

    def save(self, path, row):
        row.update(protocol_sha256=self.digest, status="COMPLETE")
        if row.get("method") == "STMP":
            row["stmp_sha256"] = sha256(config.OUTPUT / "STMP.json")
        write_record(path, row)
        print(path.relative_to(config.OUTPUT), row.get("iterations", ""), flush=True)
