"""Path-dependent frequency offsets and a first-order Doppler spread prior."""

from dataclasses import replace
from functools import lru_cache

import numpy as np

from channel import config as cfg
from fileio import read_json
from scenario.geometry import C_LIGHT_M_S
from workspace import CONFIGS


@lru_cache(maxsize=1)
def settings():
    return read_json(CONFIGS / "scenario.json")


def frequency_scale(speed_kmh=None):
    speed = settings()["terminal_speed_scale_kmh"] if speed_kmh is None else speed_kmh
    return cfg.CARRIER_HZ * (speed / 3.6) / C_LIGHT_M_S


def offsets(speed_kmh=None):
    return frequency_scale(speed_kmh) * np.asarray(settings()["path_projections"])


def shifted_paths(paths, speed_kmh=None):
    residual = offsets(speed_kmh)
    return tuple(replace(p, doppler_hz=p.doppler_hz + residual[p.path_id]) for p in paths)


def derivative_variance(initial_variance):
    """Second moment of normalized j2pi sum_l delta_nu_l H_l.

    Use isotropic diffuse Doppler with E[cos(theta)^2]=1/2 and the nominal
    diffuse power fraction. The coefficients and offsets of individual paths
    are unavailable to the receiver. initial_variance already includes activity.
    """
    powers = np.power(10., np.asarray(cfg.NTN_TDL_D_POWER_DB) / 10.)
    diffuse = sum(p for p, kind in zip(powers, cfg.NTN_TDL_D_FADING) if kind != "los")
    return initial_variance * (2 * np.pi * frequency_scale())**2 * diffuse / (2 * powers.sum())
