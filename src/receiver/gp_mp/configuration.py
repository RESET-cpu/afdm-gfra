"""Load GP-MP assets and controls needed for inference."""

from copy import deepcopy
from pathlib import Path

from workspace import ROOT
from fileio import read_json, sha256
from receiver.common.records import SpatialConfig


def verify(configuration):
    """Check model identity, normalization and stopping controls at loading."""
    config = (
        read_json(configuration)
        if isinstance(configuration, (str, Path))
        else deepcopy(configuration)
    )
    if config["schema"] != "white-matched-receiver-binding-v1" or config["method"] != "GP-MP":
        raise ValueError("Wrong binding")

    hashes = {}
    if config["variance_estimator"] != {"kind": "matched_second_order"}:
        raise ValueError("This runtime uses the matched second-order network")
    for key in ("first_checkpoint", "second_checkpoint", "evidence_checkpoint", "prior_definition"):
        hashes[key] = sha256(ROOT / config[key])
        if hashes[key] != config[key + "_sha256"]:
            raise ValueError("Changed binding asset: " + key)

    prior = read_json(ROOT / config["prior_definition"])
    if config["scale"] != prior["global_complex_rms"]:
        raise ValueError("Receiver normalization differs from the training prior")
    SpatialConfig(**config["ep"]).validate_stopping()
    return config, hashes
