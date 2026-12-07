"""Vectorized physical alias screening; same candidate set and score."""
import numpy as np
from channel.phase_atoms import sensed_atoms
from channel.unknown_phase import FRAME_DURATION_S
from channel import config as cfg

def physical_candidates(pilot,user,received,peaks,controls,old_position=None):
    positions=[]
    for delay,beta,_ in peaks:
        cycles=np.arange(-int(np.ceil(cfg.NU_MAX_HZ*FRAME_DURATION_S))-1,
                         int(np.ceil(cfg.NU_MAX_HZ*FRAME_DURATION_S))+2)
        values=(beta/(2*np.pi)+cycles)/FRAME_DURATION_S/cfg.DELTA_F_HZ
        positions.extend((delay,f) for f in values[abs(values)<=cfg.NU_MAX_HZ/cfg.DELTA_F_HZ])
    positions=np.asarray(positions)
    atoms=sensed_atoms(pilot,user,positions)
    correlation=np.einsum('gl,lm->gm',atoms.conj(),received,optimize=False)
    norms=np.sum(abs(atoms)**2,axis=1)
    scores=np.sum(abs(correlation)**2,axis=1)/norms
    order=np.argsort(-scores,kind='stable')[:controls.alias_refinements]
    selected=[positions[i] for i in order]
    if old_position is not None:selected.append(np.asarray(old_position).copy())
    return selected
