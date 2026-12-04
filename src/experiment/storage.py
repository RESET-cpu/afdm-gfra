"""Save experiment arrays atomically and verify reusable result records."""

import os
import numpy as np
from fileio import read_json, sha256


def save_arrays(path, arrays):
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_name(path.name + f".{os.getpid()}.tmp")
    with temp.open("wb") as f:
        np.savez_compressed(f, **arrays)
    temp.replace(path)


def arrays(path):
    with np.load(path, allow_pickle=False) as values:
        return dict(values)


def checked_result(path, identity):
    if not path.exists():
        return None
    row = read_json(path)
    if (
        row["identity"] != identity
        or row["status"] != "COMPLETE"
        or sha256(path.with_suffix(".npz")) != row["compact_sha256"]
    ):
        raise ValueError("Changed or failed saved result: " + str(path))
    return row
