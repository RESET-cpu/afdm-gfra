"""VI-F. Paired SNR sweeps across the NTN-TDL profiles."""

from experiment.run import sweep


def main(argv=None):
    return sweep('cross_channel', argv)
