"""Validate local GP-MP bindings and prepare or import the STMP networks."""

import shutil
from pathlib import Path
from tempfile import TemporaryDirectory

from fileio import read_json, sha256, write_json
from workspace import CONFIGS, ROOT, SOURCE

STMP_DIR = ROOT / "models/luo/stmp"


def verify_models():
    gp = read_json(CONFIGS / "gp_mp.json")
    binding = read_json(ROOT / "models/BINDING.json")
    for filename, key in [
        ("gp_mp.json", "gp_config_sha256"),
        ("gp_mp_phase.json", "phase_config_sha256"),
    ]:
        if sha256(CONFIGS / filename) != binding[key]:
            raise ValueError("Configuration changed: " + filename)
    for key, row in binding["models"].items():
        if sha256(ROOT / gp[key + "_checkpoint"]) != row["sha256"]:
            raise ValueError("GP-MP checkpoint changed: " + key)
    stmp_config(False)
    return binding


def stmp_config(full):
    c = read_json(SOURCE / "configs/stmp.json")
    if full:
        if not (STMP_DIR / "receiver.json").is_file():
            raise FileNotFoundError(
                "STMP second and activity weights pending. Run import-stmp after training."
            )
        c = read_json(STMP_DIR / "receiver.json")
    gp = read_json(SOURCE / "configs/gp_mp.json")
    if (
        c["prior_definition_sha256"] != gp["prior_definition_sha256"]
        or sha256(ROOT / c["prior_definition"]) != gp["prior_definition_sha256"]
    ):
        raise ValueError("STMP and GP-MP must use the same path prior")
    for key in ["first", "second", "evidence"] if full else ["first"]:
        cp = ROOT / c[key + "_checkpoint"]
        if (
            not cp.resolve().is_relative_to(STMP_DIR.resolve())
            or sha256(cp) != c[key + "_checkpoint_sha256"]
        ):
            raise ValueError("Invalid local STMP checkpoint: " + key)
    if (
        c["first_checkpoint_sha256"]
        != read_json(SOURCE / "configs/stmp.json")["first_checkpoint_sha256"]
    ):
        raise ValueError("STMP teacher differs from the Q=12 denoising model")
    return c


def prepare_stmp():
    """Start the local training directory with the verified first stage only."""
    from train.stmp.auxiliary import first_record
    from train.stmp.common import load_data, load_prior, load_recipe, with_output

    config = load_recipe()
    load_data(config, load_prior(config))
    first_record(config)
    stmp_config(False)
    output = ROOT / "results/stmp"
    target = output / "first"
    if not target.exists():
        shutil.copytree(STMP_DIR / "first", target)
    run = with_output(config, output, teachers="run")
    if first_record(run)["weight_sha256"] != stmp_config(False)["first_checkpoint_sha256"]:
        raise ValueError("An incompatible STMP run already exists")
    print("Verified STMP teacher and training data. No training started.", target)


def install_stmp(source):
    """Accept a completed three-stage run, never an in-progress best checkpoint."""
    from receiver.baseline.stmp.configuration import verify

    config = stmp_config(False)
    if (STMP_DIR / "receiver.json").exists():
        raise FileExistsError("This copy already has a bound STMP receiver")
    with TemporaryDirectory(dir=STMP_DIR) as tmp:
        candidate = Path(tmp)
        for stage, key, epochs in [
            ("first", "first", 200),
            ("second", "second", 100),
            ("activity", "evidence", 100),
        ]:
            folder = source / stage
            record = read_json(folder / "complete.json")
            checkpoint = folder / (key + "_best.pt")
            specification = folder / "specification.json"
            digest = sha256(checkpoint)
            if (
                record["status"] != "COMPLETED"
                or record["epochs"] != epochs
                or digest != record["weight_sha256"]
                or sha256(specification) != record["specification_sha256"]
                or read_json(specification)["prior_definition_sha256"]
                != config["prior_definition_sha256"]
            ):
                raise ValueError("Incomplete or mismatched STMP stage: " + stage)
            if stage == "first":
                if digest != config["first_checkpoint_sha256"]:
                    raise ValueError("Different STMP denoising teacher")
                continue
            destination = candidate / stage
            destination.mkdir()
            for item in (checkpoint, specification, folder / "complete.json"):
                shutil.copy2(item, destination / item.name)
            config[key + "_checkpoint"] = (
                (destination / checkpoint.name).relative_to(ROOT).as_posix()
            )
            config[key + "_checkpoint_sha256"] = digest
        if verify(config)["status"] != "PASS":
            raise ValueError("STMP checkpoint validation failed")
        for stage, key in [("second", "second"), ("activity", "evidence")]:
            dest = STMP_DIR / stage
            if dest.exists():
                if any(sha256(dest / f.name) != sha256(f) for f in (candidate / stage).iterdir()):
                    raise FileExistsError(dest)
            else:
                (candidate / stage).rename(dest)
            config[key + "_checkpoint"] = (dest / (key + "_best.pt")).relative_to(ROOT).as_posix()
        write_json(STMP_DIR / "receiver.json", config)


def assets():
    from receiver.baseline.stmp.configuration import verify
    from receiver.gp_mp.configuration import verify as verify_gp

    verify_models()
    verify_gp(SOURCE / "configs/gp_mp.json")
    for row in read_json(ROOT / "models/MANIFEST.json")["files"]:
        path = ROOT / row["path"]
        if not path.is_file() or sha256(path) != row["sha256"]:
            raise ValueError("Missing or changed: " + row["path"])
        print("VERIFIED", row["path"])
    if (STMP_DIR / "receiver.json").is_file():
        print("STMP receiver:", verify(stmp_config(True))["status"])
    else:
        print("STMP denoiser verified. Full STMP receiver pending second and activity weights.")
    return 0
