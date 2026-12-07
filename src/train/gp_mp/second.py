"""Preflight and train the matched second-score network; no other stage runs here."""

import argparse
import json
import math
import os
import signal
import time
import traceback

import numpy as np
import torch
from threadpoolctl import threadpool_limits

from fileio import sha256
from receiver.gp_mp.model import load_checkpoint
from train.gp_mp.activity import conditional_mean
from train.scores.cuda_graph_auxiliary import AuxiliaryGraph, query_parts
from train.scores.objectives import direct_second_loss
from train.stmp.auxiliary import Trainer, atomic_json
from workspace import ROOT, repository_path


def trainer(device="cuda"):
    cfg = json.loads((ROOT / "src/configs/training/gp_mp_second.json").read_text())
    prior = json.loads(repository_path(cfg["prior_definition"]).read_text())
    first_record = json.loads(repository_path(cfg["first_training_record"]).read_text())
    assert first_record["status"] == "COMPLETED" and first_record["epochs"] == 200
    assert (
        first_record["weight_sha256"]
        == cfg["first_checkpoint_sha256"]
        == sha256(repository_path(cfg["first_checkpoint"]))
    )
    assert sha256(repository_path(cfg["prior_definition"])) == cfg["prior_definition_sha256"]
    torch.set_num_threads(2)
    torch.set_num_interop_threads(1)
    torch.backends.cuda.matmul.allow_tf32 = False
    torch.backends.cudnn.allow_tf32 = False
    torch.backends.cudnn.benchmark = False
    torch.manual_seed(cfg["second"]["seed"])
    return Trainer(cfg, prior, "second", device=device)


def preflight(t):
    settings = t.settings
    rng = np.random.default_rng(settings["seed"])
    model = t.model()
    graph = AuxiliaryGraph(model, t.first, "second", settings["batch_size"])
    parts = query_parts(
        t.data["train"], np.arange(settings["batch_size"]), rng, t.prior, settings, "second"
    )
    r, v, h = [torch.as_tensor(a, device="cuda") for a in parts[0]]
    with torch.no_grad():
        mean = t.first.mean(r, v)
        s1 = t.first(r, v)
        variance = (v / 2)[:, None, None, None, None]
        score = model(r, v)
        a = direct_second_loss(score, s1, r, h, v[:, None, None, None])
        b = (
            (variance * score - (mean - h).square() / variance + 1)
            .flatten(1)
            .mean(1)
            .square()
            .mean()
        )
        target_error = float(abs(a - b).cpu()) / max(1.0, float(abs(b).cpu()))
        recovered = r.double() + variance.double() * s1.double()
        score_mean_relative = float(
            torch.linalg.vector_norm(recovered - mean.double()).cpu()
        ) / float(torch.linalg.vector_norm(mean.double()).cpu())
    direct, _ = load_checkpoint(t.first_path, "cuda")
    direct.requires_grad_(False)
    with torch.no_grad():
        original = conditional_mean(direct, r, v)
    mean_error = float(torch.max(abs(original - mean)).cpu())
    del direct
    assert mean_error == 0 and score_mean_relative < 2e-5 and target_error < 2e-6
    model.zero_grad(set_to_none=True)
    eager = graph.backward(parts, use_graph=False)
    gradients = [p.grad.detach().clone() for p in model.parameters()]
    model.zero_grad(set_to_none=True)
    captured = graph.backward(parts)
    numerator = sum(
        float((p.grad - g).double().square().sum().cpu())
        for p, g in zip(model.parameters(), gradients)
    )
    denominator = sum(float(g.double().square().sum().cpu()) for g in gradients)
    difference = math.sqrt(numerator / max(denominator, 1e-30))
    loss_error = max(abs(a[0] - b[0]) for a, b in zip(eager, captured))
    assert difference < 1e-4 and loss_error < 1e-5 * max(1.0, max(a[0] for a in eager))
    assert not any(p.grad is not None for p in t.first.parameters())
    optimizer = torch.optim.Adam(model.parameters(), lr=settings["learning_rate"])
    torch.nn.utils.clip_grad_norm_(
        model.parameters(), settings["gradient_clip"], error_if_nonfinite=True
    )
    optimizer.step()
    optimizer.zero_grad(set_to_none=True)
    after = graph.backward(parts)
    assert all(math.isfinite(a[0]) for a in after)
    assert sha256(t.first_path) == t.first_hash
    record = dict(
        status="PASS",
        specification_sha256=t.specification_hash,
        entry_sha256=sha256(__file__),
        mean_max_absolute_error=mean_error,
        score_mean_relative_error=score_mean_relative,
        loss_target_relative_error=target_error,
        graph_gradient_relative_difference=difference,
        graph_loss_absolute_difference=loss_error,
        trainable_parameters=sum(p.numel() for p in model.parameters()),
        first_frozen=True,
        saved_optimizer_steps=0,
        max_gpu_allocated_bytes=torch.cuda.max_memory_allocated(),
        precision="FP32; TF32 disabled; original complex128 inference retained",
        note="Disposable optimizer step; formal training reloads initializer and RNG",
    )
    atomic_json(ROOT / "results/gp_mp/second/TRAINING_PREFLIGHT.json", record)
    print(json.dumps(record), flush=True)


def main(argv=None):
    parser = argparse.ArgumentParser(__doc__)
    parser.add_argument("command", choices=["inspect", "preflight", "train"])
    args = parser.parse_args(argv)
    with threadpool_limits(limits=2):
        if args.command == "inspect":
            from train.gp_mp.matched_second import load_auxiliary_checkpoint
            from train.stmp.common import load_data, load_prior, load_recipe

            config = load_recipe(ROOT / "src/configs/training/gp_mp_second.json")
            prior = load_prior(config)
            data = load_data(config, prior)
            teacher = repository_path(config["first_checkpoint"])
            if sha256(teacher) != config["first_checkpoint_sha256"]:
                raise ValueError("GP-MP first checkpoint changed")
            model, _ = load_auxiliary_checkpoint(teacher, "cpu")
            if not getattr(model, "matched_conditional_mean", False):
                raise ValueError("Expected a GP-MP conditional mean teacher")
            for stage in ("first", "second", "activity"):
                recipe = config[stage]
                if (
                    sha256(repository_path(recipe["initial_checkpoint"]))
                    != recipe["initial_checkpoint_sha256"]
                ):
                    raise ValueError("Initialization changed: " + stage)
            print(json.dumps(dict(status="VERIFIED", samples={s: len(a) for s, a in data.items()})))
            return
        t = trainer()
        if args.command == "preflight":
            preflight(t)
            return
        check = json.loads((ROOT / "results/gp_mp/second/TRAINING_PREFLIGHT.json").read_text())
        assert check["status"] == "PASS" and check["specification_sha256"] == t.specification_hash
        assert check["entry_sha256"] == sha256(__file__)
        signal.signal(signal.SIGINT, lambda *_: t.request_stop())
        signal.signal(signal.SIGTERM, lambda *_: t.request_stop())
        try:
            t.train()
        except Exception:
            atomic_json(
                t.output / "FAILURE.json",
                dict(
                    status="FAILED",
                    pid=os.getpid(),
                    updated_unix=time.time(),
                    traceback=traceback.format_exc(),
                    automatic_retry=False,
                ),
            )
            raise


if __name__ == "__main__":
    main()
