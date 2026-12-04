"""VI-E. Paired sweeps of SNR, pilot frames, candidate devices and activity probability."""

from experiment.run import JADCE, sweep


def main(name, argv=None):
    if name not in JADCE:
        raise ValueError(f'Unknown JADCE sweep: {name}')
    return sweep(name, argv)
