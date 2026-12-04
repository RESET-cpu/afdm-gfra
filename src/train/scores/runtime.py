"""Batch execution, random streams and checkpoint I/O for score training."""

from dataclasses import asdict
from pathlib import Path

import numpy as np
import torch

from train.scores.objectives import direct_first_loss


def capture_device_rng(device):
    kind = torch.device(device).type
    return dict(
        mps_rng=torch.mps.get_rng_state().cpu() if kind == 'mps' else None,
        cuda_rng=torch.cuda.get_rng_state_all() if kind == 'cuda' else None,
    )


def restore_device_rng(device, state):
    kind = torch.device(device).type
    for name in ('mps', 'cuda'):
        saved = state.get(name + '_rng')
        if (saved is not None) != (kind == name):
            raise ValueError('Resume on the original device to preserve the random stream')
        if saved is not None:
            if name == 'mps':
                torch.mps.set_rng_state(saved)
            else:
                if len(saved) != torch.cuda.device_count():
                    raise ValueError('CUDA device count changed since checkpoint')
                torch.cuda.set_rng_state_all(saved)


def save_direct_checkpoint(path, model, *, scale, metadata, normalization='population_rms'):
    if normalization not in ('population_rms', 'per_sample_power'):
        raise ValueError('unknown score normalization')
    unit_schemas = ('afdm-channel-unit-power-score-v1',)
    if normalization == 'per_sample_power' and getattr(model, 'checkpoint_schema', '') not in unit_schemas:
        raise ValueError('unit-power scores require their explicit checkpoint schema')
    if getattr(model, 'checkpoint_schema', '') in unit_schemas and normalization != 'per_sample_power':
        raise ValueError('unit-power score schema requires per-sample normalization')
    path = Path(path)
    temporary = path.with_suffix('.tmp')
    torch.save(
        dict(
            schema=getattr(model, 'checkpoint_schema', 'afdm-cai-direct-score-v1'),
            order=model.order,
            config=asdict(model.config),
            global_complex_rms=float(scale),
            metadata=metadata,
            normalization=normalization,
            state_dict={key: value.detach().cpu() for key, value in model.state_dict().items()},
        ),
        temporary,
    )
    temporary.replace(path)


def execution_batches(data, chosen, rng, recipe, make_batch, *, draw_size, execution_size):
    if execution_size < draw_size or execution_size % draw_size:
        raise ValueError('Execution batch must be a positive multiple of the original draw batch')
    for offset in range(0, len(chosen), execution_size):
        selected = chosen[offset:offset + execution_size]
        parts = [
            make_batch(np.asarray(data[selected[i:i + draw_size]]), rng, recipe)
            for i in range(0, len(selected), draw_size)
        ]
        yield tuple(np.concatenate([part[j] for part in parts]) for j in range(4))


def first_backward(
    model, data, chosen, rng, recipe, make_batch, *, device, draw_size, execution_size,
):
    """The optimizer still takes one update over exactly the original chosen rows."""
    value_sum = 0.0
    for arrays in execution_batches(
        data, chosen, rng, recipe, make_batch, draw_size=draw_size, execution_size=execution_size,
    ):
        h, r, v, labels = [torch.as_tensor(x, device=device) for x in arrays]
        loss = direct_first_loss(model(r, labels), r, h, v)
        value = float(loss.detach().cpu())
        if not np.isfinite(value):
            raise FloatingPointError('Nonfinite DSM loss; saved checkpoint preserved')
        (loss * len(h) / len(chosen)).backward()
        value_sum += value * len(h)
    return value_sum
