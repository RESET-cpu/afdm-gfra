"""Second-score teacher adapter for the frozen Luo GP-MP conditional mean.

Cai IV-C (52)-(54), in real coordinates with s=v/2:
    score_1=(F(r,v)-r)/s
    loss=mean_samples(mean_coordinates(s*score_2-(F-h)^2/s+1)^2).
The existing stable score expression preserves the conditional-mean teacher.
This file does not train or change the GP-MP mean or activity classifier.
"""
import numpy as np
import torch
from torch import nn
from receiver.gp_mp.model import load_checkpoint
from receiver.gp_mp.covariance import Covariance
from receiver.gp_mp.operators import Spectral


class FrozenMeanScore(nn.Module):
    matched_conditional_mean = True

    def __init__(self, path, device):
        super().__init__()
        self.mean_model, self.blob = load_checkpoint(path, device)
        self.config = self.mean_model.config
        self.eval().requires_grad_(False)

    def arguments(self, r, v):
        identity = torch.eye(self.config.antennas, dtype=torch.complex64,
                             device=r.device).expand(len(r), -1, -1)
        return (Covariance(v, identity, identity),
                Spectral(identity, identity, (v[:, None, None]/2).expand(
                    -1, self.config.antennas, self.config.side)))

    def mean(self, r, v):
        return self.mean_model(r, *self.arguments(r, v))

    def forward(self, r, v):
        return self.mean_model.score(r, *self.arguments(r, v))


def load_auxiliary_checkpoint(path, device='cpu'):
    from networks.score import load_direct_checkpoint
    # Inspect schema before choosing the architecture; never relabel stored weights.
    blob = torch.load(path, map_location='cpu', weights_only=False)
    if blob.get('schema') == 'colored-preconditioned-first-v1':
        model = FrozenMeanScore(path, device)
        return model, dict(blob, order=1)
    return load_direct_checkpoint(path, device, checkpoint=blob)


def exact_mean_and_score(first, observation, variance, device):
    with torch.inference_mode():
        r = torch.as_tensor(observation, dtype=torch.float32, device=device)
        v = torch.as_tensor(variance, dtype=torch.float32, device=device)
        return first.mean(r, v).cpu().numpy(), first(r, v).cpu().numpy()
