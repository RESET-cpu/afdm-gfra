"""Opt-in CUDA graph replay of the frozen GP-MP mean and trace estimator.

Weights, batch boundaries, probe seeds and tensor operation order are unchanged.
The original Moments implementation remains the default and the reference.
CUDA graph lifetime/stream rules: https://docs.pytorch.org/docs/stable/notes/cuda.html#cuda-graphs
"""
import time
import numpy as np
import torch

from receiver.gp_mp.moments import Moments, trace_variance
from receiver.gp_mp.covariance import Covariance
from receiver.gp_mp.operators import Spectral
from receiver.common.records import MatrixMomentEstimate


class GraphedMoments(Moments):
    def __init__(self, original):
        if not str(original.device).startswith('cuda'):
            raise ValueError('CUDA graph moments require a CUDA receiver')
        self.__dict__.update(original.__dict__)
        self.graphs = {}
        self.graph_replays = 0
        self.graph_setup_seconds = 0.

    def _batch(self, x, power, probes):
        identity = torch.eye(16, dtype=torch.complex64, device=self.device).expand(len(x), -1, -1)
        covariance = Covariance(power, identity, identity)
        spectral = Spectral(identity, identity, (power[:, None, None]/2).expand(-1, 16, 16))
        mean_function = lambda q: self.network(q, covariance, spectral)
        mean = mean_function(x)
        tau = trace_variance(mean_function, x,
            lambda z: spectral.apply(z, spectral.variance_eigenvalues.sqrt()), probes, self.epsilon)
        return mean, tau

    def _capture(self, x, power, probes):
        began = time.perf_counter()
        inputs = (x.clone(), power.clone(), probes.clone())
        current = torch.cuda.current_stream(self.device)
        stream = torch.cuda.Stream(device=self.device)
        stream.wait_stream(current)
        with torch.cuda.stream(stream):
            for _ in range(3):
                outputs = self._batch(*inputs)
        current.wait_stream(stream)
        graph = torch.cuda.CUDAGraph()
        with torch.cuda.graph(graph, stream=stream):
            outputs = self._batch(*inputs)
        torch.cuda.synchronize(self.device)
        self.graph_setup_seconds += time.perf_counter()-began
        return graph, inputs, outputs

    @torch.inference_mode()
    def infer(self, observation, variance):
        r, v = np.asarray(observation, complex), np.asarray(variance, float)
        if (r.ndim != 4 or r.shape[1:] != (16,16,16) or v.shape != (len(r),)
                or not np.isfinite(r).all() or not np.isfinite(v).all()
                or np.any(v < self.noise_support[0]) or np.any(v > self.noise_support[1])):
            raise ValueError('Finite supported complete channel query required')
        shape = (self.probes,len(r),2,16,16,16)
        if self.probe_tensor is None or tuple(self.probe_tensor.shape) != shape:
            rng = np.random.default_rng(self.seed)
            self.probe_tensor = torch.as_tensor(2*rng.integers(0,2,shape,dtype=np.int8)-1,
                                               dtype=torch.float32,device=self.device)
        means, variances = [], []
        for start in range(0,len(r),self.batch_size):
            stop = min(start+self.batch_size,len(r)); n = stop-start
            x = torch.as_tensor(np.stack((r[start:stop].real,r[start:stop].imag),1),
                                dtype=torch.float32,device=self.device)
            power = torch.as_tensor(v[start:stop],dtype=x.dtype,device=self.device)
            probes = self.probe_tensor[:,start:stop]
            if n not in self.graphs:
                self.graphs[n] = self._capture(x, power, probes)
            graph, inputs, outputs = self.graphs[n]
            for target, source in zip(inputs, (x, power, probes)):
                target.copy_(source)
            graph.replay()
            mean, tau = outputs
            # Materialize before reusing the graph's output storage for another batch.
            packed = mean.cpu().numpy().astype(float)
            means.append(packed[:,0]+1j*packed[:,1]); variances.append(tau.cpu().numpy())
            self.first_calls += 1+2*self.probes
            self.network_samples += n*(1+2*self.probes)
            self.graph_replays += 1
        self.samples += len(r)
        result = MatrixMomentEstimate(np.concatenate(means),np.concatenate(variances))
        self.last = dict(raw_variance=result.variance.tolist(),covariance='vI')
        return result
