"""Matched second-order variance; arithmetic preserved from the paired ablation."""
import numpy as np
import torch
from fileio import sha256
from receiver.common.records import MatrixMomentEstimate
from receiver.gp_mp.moments import Moments
from receiver.gp_mp.covariance import Covariance
from receiver.gp_mp.operators import Spectral
from networks.score import load_direct_checkpoint


class MatchedSecondMoments(Moments):
    def __init__(self, checkpoint, second, **kwargs):
        super().__init__(checkpoint, **kwargs)
        self.second, blob = load_direct_checkpoint(second, self.device)
        if (blob['order'] != 2 or blob['global_complex_rms'] != self.scale
                or blob['metadata']['first_sha256'] != sha256(checkpoint)
                or blob['metadata']['objective'] != 'direct_cai_global_trace'):
            raise ValueError('Second score is not bound to this GP-MP mean')
        self.second.requires_grad_(False)
        self.first_network_samples = self.second_network_samples = 0

    @torch.inference_mode()
    def infer(self, observation, variance):
        r, v = np.asarray(observation, complex), np.asarray(variance, float)
        if (r.shape[1:] != (16,16,16) or v.shape != (len(r),)
                or not np.isfinite(r).all() or not np.isfinite(v).all()
                or np.any(v < self.noise_support[0]) or np.any(v > self.noise_support[1])):
            raise ValueError('Finite supported complete query required')
        means, variances = [], []
        for start in range(0, len(r), self.batch_size):
            stop = min(start+self.batch_size, len(r))
            x = torch.as_tensor(np.stack((r[start:stop].real, r[start:stop].imag),1),
                                dtype=torch.float32, device=self.device)
            power = torch.as_tensor(v[start:stop], dtype=x.dtype, device=self.device)
            identity = torch.eye(16, dtype=torch.complex64, device=self.device).expand(stop-start,-1,-1)
            cov = Covariance(power, identity, identity)
            spectral = Spectral(identity, identity, (power[:,None,None]/2).expand(-1,16,16))
            mean = self.network(x, cov, spectral).cpu().numpy().astype(float)
            second = self.second(x, power).cpu().numpy().astype(float)
            means.append(mean[:,0]+1j*mean[:,1])
            variances.append(v[start:stop]*(1+.5*v[start:stop]*second.mean(axis=(1,2,3,4))))
            self.first_calls += 1
            self.second_calls += 1
            self.network_samples += (stop-start)*2
            self.first_network_samples += stop-start
            self.second_network_samples += stop-start
        self.samples += len(r)
        result = MatrixMomentEstimate(np.concatenate(means), np.concatenate(variances))
        self.last = dict(raw_variance=result.variance.tolist(), covariance='vI')
        return result
