"""Base-excitation response by modal superposition of the reduced-order model.

Relative-coordinate equation of motion:  M x'' + C x' + K x = -M r a_b(t)
With M-orthonormal modes x = Phi q and uniform modal damping zeta:
    q_j'' + 2 zeta w_j q_j' + w_j^2 q_j = -Gamma_j a_b(t),     Gamma_j = phi_j^T M r
Frequency domain at response DOF n:
    H_rel(w) = sum_j phi_nj (-Gamma_j) / (w_j^2 - w^2 + 2 i zeta w_j w)       [m per m/s^2]
    T_abs(w) = 1 - w^2 H_rel(w)        (absolute acceleration / base acceleration)
Time domain: each mode below 0.45 fs is discretised exactly for piecewise-linear input (first-order hold) and run
with a recursive filter (no FFT => no circular convolution). Modes above 0.45 fs are kept as a quasi-static
residual q_j = -Gamma_j a_b / w_j^2 so the static response stays complete.
"""
from __future__ import annotations

import numpy as np
from scipy import signal

from app.structural.modal_analysis import DIRECTION_DOF, NDOF


class ModalResponse:
    def __init__(self, modal: dict, direction: str, zeta: float | None = None, node: int | None = None):
        if direction not in DIRECTION_DOF:
            raise ValueError("direction must be X, Y or Z")
        self.direction = direction
        self.zeta = float(modal["damping_ratio"] if zeta is None else zeta)
        self.node = int(modal["response_node"] if node is None else node)
        if self.node < 1:
            raise ValueError("response node must be above the clamped base")
        idx = (self.node - 1) * NDOF + DIRECTION_DOF[direction]
        self.w = np.asarray(modal["_omega"])
        self.phi_n = np.asarray(modal["_phi"])[idx, :]
        self.gamma = np.asarray(modal["_gamma"][direction])
        self.coef = self.phi_n * self.gamma
        keep = np.abs(self.coef) > 1e-14 * np.max(np.abs(self.coef))
        self.w, self.phi_n, self.gamma, self.coef = self.w[keep], self.phi_n[keep], self.gamma[keep], self.coef[keep]

    # ------------------------------------------------------------------ frequency domain
    def frf(self, f_hz: np.ndarray) -> dict:
        w = 2 * np.pi * np.asarray(f_hz, dtype=float)[:, None]
        wj = self.w[None, :]
        H = np.sum(-self.coef[None, :] / (wj ** 2 - w ** 2 + 2j * self.zeta * wj * w), axis=1)
        T = 1 - (w[:, 0] ** 2) * H
        return {"H_rel": H, "T_abs": T}

    # ------------------------------------------------------------------ time domain
    def time_response(self, a_base: np.ndarray, fs: float, periodic: bool = False) -> dict:
        a = np.asarray(a_base, dtype=float)
        n = len(a)
        x_in = np.concatenate([a, a]) if periodic else a
        dt = 1.0 / fs
        rel_d = np.zeros_like(x_in)
        rel_v = np.zeros_like(x_in)
        rel_a = np.zeros_like(x_in)
        z = self.zeta
        for wj, ph, gj in zip(self.w, self.phi_n, self.gamma):
            if wj / (2 * np.pi) < 0.45 * fs:
                A = np.array([[0.0, 1.0], [-wj * wj, -2 * z * wj]])
                B = np.array([[0.0], [-gj]])
                C = np.eye(2)
                D = np.zeros((2, 1))
                Ad, Bd, Cd, Dd, _ = signal.cont2discrete((A, B, C, D), dt, method="foh")
                q = _dss_filter(Ad, Bd, Cd[0:1], Dd[0:1], x_in)
                qd = _dss_filter(Ad, Bd, Cd[1:2], Dd[1:2], x_in)
                qdd = -gj * x_in - 2 * z * wj * qd - wj * wj * q
            else:
                q = -gj * x_in / (wj * wj)
                qd = np.gradient(q, dt)
                qdd = np.zeros_like(x_in)
            rel_d += ph * q
            rel_v += ph * qd
            rel_a += ph * qdd
        if periodic:
            rel_d, rel_v, rel_a = rel_d[n:], rel_v[n:], rel_a[n:]
        return {"relative_displacement_m": rel_d, "relative_velocity_m_s": rel_v,
                "relative_acceleration_m_s2": rel_a, "absolute_acceleration_m_s2": a + rel_a}


def _dss_filter(Ad, Bd, Cd, Dd, u):
    num, den = signal.ss2tf(Ad, Bd, Cd, Dd)
    return signal.lfilter(num[0], den, u)
