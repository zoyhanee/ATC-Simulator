"""
Baseline trajectory predictors. Every learned predictor has to beat
these on the same samples.

  cv          constant velocity: straight line at the reported track,
              ground speed and vertical rate at t0 - the extrapolation
              the simulator's STCA uses (conflict.prediction)
  turn60      keeps the current turn rate (last 30 s, at most 3 deg/s)
              for up to 60 s, then flies straight
  stationary  stays where it is (sanity check)

A predictor maps sample arrays and the future offsets t (s, [T]) to
x, y (NM, relative to t0) and altitude (ft), each [N, T].
"""

from __future__ import annotations

import numpy as np

from ml.trajectory.geo import wrap_deg


def _vertical(s, t):
    return np.clip(s["alt0"][:, None] + s["vs0"][:, None] / 60.0 * t[None, :], 0.0, None)


def constant_velocity(s, t):
    d = s["gs0"][:, None] / 3600.0 * t[None, :]
    psi = np.radians(s["trk0"])[:, None]
    return d * np.sin(psi), d * np.cos(psi), _vertical(s, t)


def turn_rate_dps(s, window_steps: int = 3, max_rate_dps: float = 3.0) -> np.ndarray:
    dt = float(s["dt_s"][0])
    trk = s["past_trk"]
    window = min(window_steps, trk.shape[1] - 1)
    rate = wrap_deg(trk[:, -1] - trk[:, -1 - window]) / (window * dt)
    return np.clip(rate, -max_rate_dps, max_rate_dps)


def capped_turn(s, t, turn_limit_s: float = 60.0):
    v = s["gs0"][:, None] / 3600.0                      # NM/s
    psi0 = np.radians(s["trk0"])[:, None]
    w = np.radians(turn_rate_dps(s))[:, None]           # rad/s
    straight = np.abs(w) < 1e-6
    w_safe = np.where(straight, 1.0, w)
    tl = np.minimum(t, turn_limit_s)[None, :]
    x_turn = np.where(straight, v * tl * np.sin(psi0), v / w_safe * (np.cos(psi0) - np.cos(psi0 + w * tl)))
    y_turn = np.where(straight, v * tl * np.cos(psi0), v / w_safe * (np.sin(psi0 + w * tl) - np.sin(psi0)))
    psi1 = psi0 + w * turn_limit_s
    rest = np.maximum(t - turn_limit_s, 0.0)[None, :]
    return x_turn + v * rest * np.sin(psi1), y_turn + v * rest * np.cos(psi1), _vertical(s, t)


def stationary(s, t):
    zeros = np.zeros((len(s["gs0"]), len(t)))
    return zeros, zeros.copy(), np.repeat(s["alt0"][:, None], len(t), axis=1)


BASELINES = {
    "cv": constant_velocity,
    "turn60": capped_turn,
    "stationary": stationary,
}
