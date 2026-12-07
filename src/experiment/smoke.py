"""One diagnostic scene. No batch records or model updates."""

import json
from dataclasses import replace

import numpy as np
import torch
from threadpoolctl import threadpool_limits

from experiment import config, protocol, receivers
from workspace import ROOT


def run():
    torch.set_num_threads(1)
    parameters = config.parameters()
    with threadpool_limits(limits=1):
        public, raw, truth, hashes = protocol.profile_case(config.FIRST_SCENE, parameters)
        for method in ("GP_MP", "GP_MP_PE"):
            model = receivers.build(method, "cpu")
            model.controls = replace(model.controls, iterations=1, min_iterations=1)
            arrays, record, _ = receivers.execute(model, method, public, raw, "cpu")
            if not all(np.isfinite(a).all() for a in arrays.values()):
                raise FloatingPointError(method)
            scores = protocol.score_arrays(arrays, truth)
            print(
                json.dumps(
                    dict(
                        route="luo",
                        method=method,
                        root=str(ROOT),
                        observation=hashes["observation"],
                        frames=parameters["frames"],
                        iterations=record["iterations"],
                        nmse_db=scores["nmse_db"],
                    ),
                    allow_nan=False,
                ),
                flush=True,
            )
            del model
