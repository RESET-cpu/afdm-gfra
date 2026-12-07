"""Direct AWGN observations passed to the paper's baseline kernels."""
import numpy as np
import torch
from workspace import ROOT,CONFIGS
from fileio import read_json
from channel.dictionary import AFDMGrid
from channel.observation import ReceiverInput
from receiver.baseline.somp import solve_somp
from receiver.baseline.gamp import MMVControls,solve_mmv
from receiver.baseline.gnn import GNNASPLReceiver
from receiver.baseline import offgrid_sbl as sbl

class Denoisers:
    def __init__(self, scale, gamp_max_iterations):
        self.scale = scale
        self.cfg = read_json(CONFIGS/'baselines.json')
        self.off = read_json(CONFIGS/'offgrid_sbl.json')
        self.operator = np.eye(16, dtype=complex)[:, None, :]
        self.grid = AFDMGrid.from_operator(self.operator, **self.cfg['dictionary'])
        self.design = np.ascontiguousarray(self.grid.design * self.grid.norms[None, :])
        gnn = self.cfg['methods']['gnn_aspl_ding2026']
        gnn['checkpoint_path'] = str(ROOT / gnn['checkpoint_path'])
        gamp = self.cfg['methods']['gamp_sbl_mmv']['solver']
        gamp['iterations'] = min(gamp['iterations'], gamp_max_iterations)
        self.gnn = GNNASPLReceiver(self.cfg)
        self.settings = sbl.Settings(**self.off['methods']['offgrid_sbl']['solver'])

    def inputs(self, query, variance):
        # H[antenna,output,input] -> Y[input,antenna,output]. No linear mixing.
        # Restore physical coordinates for the training-fitted GNN slab variance.
        observation = np.ascontiguousarray(query.transpose(2, 0, 1) * self.scale)
        return ReceiverInput(observation, self.operator, variance * self.scale**2)

    def infer(self, method, query, variance):
        inputs = self.inputs(query, variance)
        y = self.grid.stack(inputs.observation)
        if method == 'somp':
            result = solve_somp(self.grid.design, y, inputs.noise_variance,
                                **self.cfg['methods']['somp']['solver'])
            estimate = self.grid.reconstruct(result['mean'])[0]
            status = result['status']
        elif method == 'gamp':
            controls = MMVControls(**self.cfg['methods']['gamp_sbl_mmv']['solver'],
                noise_shape=1+y.size, noise_rate=y.size*inputs.noise_variance)
            result = solve_mmv(self.design, y, controls)
            estimate = self.grid.reconstruct(result['mean']*self.grid.norms[:, None])[0]
            status = result['stopping_reason']
        elif method == 'gnn':
            with torch.no_grad():
                result = self.gnn.model(torch.as_tensor(self.design), torch.as_tensor(y),
                    inputs.noise_variance, 1, collect_trace=False)
            estimate = self.grid.reconstruct(result['mean'].cpu().numpy()*self.grid.norms[:, None])[0]
            status = 'fixed_unfolding_depth'
        elif method == 'offgrid_sbl':
            result = sbl.solve(inputs, self.settings)
            estimate = result['estimate'][0]
            status = result['stopping_reason']
        else:
            raise ValueError(method)
        estimate = estimate / self.scale
        assert estimate.shape == query.shape and np.isfinite(estimate).all()
        details = dict(iterations=result['iterations'], stopping_reason=status)
        for key in ('noise_variance', 'linearization_relative_error', 'screened_columns'):
            if key in result:
                details[key] = result[key]
        return estimate, details
