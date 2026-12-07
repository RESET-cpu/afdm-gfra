"""Experiment settings shared by the runner, summaries and plots."""

from fileio import read_json
from workspace import CONFIGS, RESULT

OUTPUT = RESULT / "q12"
PILOT = read_json(CONFIGS / "experiments/pilot_frames.json")
DENOISING = read_json(CONFIGS / "experiments/channel_denoising.json")
ABLATION = read_json(CONFIGS / "experiments/ablation.json")
CALIBRATION = read_json(CONFIGS / "experiments/bg_mmse_calibration.json")
VARIANTS = ABLATION["variants"]
FRAMES = PILOT["frames"]
SNR_DB = ABLATION["snr_db"]
REFERENCE_SNR = PILOT["parameters"]["snr_db"]
FIRST_SCENE = PILOT["first_scene"]
NMSE_SCENES = range(FIRST_SCENE, FIRST_SCENE + PILOT["scenes"])
AER_SCENES = range(FIRST_SCENE, FIRST_SCENE + ABLATION["aer_scenes"])
DENOISING_SCENES = range(DENOISING["scenes"])
CONVERGENCE_ITERATIONS = ABLATION["convergence_iterations"]
SCAN_ITERATIONS = read_json(CONFIGS / "gp_mp.json")["ep"]["iterations"]
METHODS = dict(
    denoise=DENOISING["methods"], pilot=PILOT["methods"], conv=list(VARIANTS), scan=list(VARIANTS)
)
RECORD_COUNTS = dict(
    denoise=len(DENOISING_SCENES) * len(DENOISING["variances"]),
    pilot=len(NMSE_SCENES) * len(FRAMES),
    conv=len(NMSE_SCENES),
    scan=len(AER_SCENES) * len(SNR_DB),
)


def parameters(frames=None, snr_db=None):
    values = PILOT["parameters"].copy()
    if frames is not None:
        values["frames"] = frames
    if snr_db is not None:
        values["snr_db"] = snr_db
    return values


def record_path(panel, method, condition, scene):
    return OUTPUT / "data" / panel / method / str(condition) / f"{scene}.json"
