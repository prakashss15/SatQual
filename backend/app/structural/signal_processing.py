"""FFT, Welch PSD, RMS and spectral-peak classification.

One-sided amplitude spectrum with window coherent-gain correction:
    A(f_k) = 2 |X_k| / sum(w)      (k = 1 .. N/2-1);   DC and Nyquist are not doubled
so a sinusoid of amplitude A0 on an exact bin returns A0 (Hann window).
Welch PSD (one-sided, density scaling): integral of PSD over frequency = signal variance.
"""
from __future__ import annotations

import numpy as np
from scipy import signal


def rms(x: np.ndarray) -> float:
    x = np.asarray(x, dtype=float)
    return float(np.sqrt(np.mean(x * x)))


def amplitude_spectrum(x: np.ndarray, fs: float, window: str = "hann", detrend: bool = True) -> tuple[np.ndarray, np.ndarray]:
    x = np.asarray(x, dtype=float)
    if detrend:
        x = signal.detrend(x, type="linear")
    n = len(x)
    w = signal.get_window(window, n, fftbins=True)
    X = np.fft.rfft(x * w)
    amp = np.abs(X) / np.sum(w)
    if n % 2 == 0:
        amp[1:-1] *= 2
    else:
        amp[1:] *= 2
    return np.fft.rfftfreq(n, 1.0 / fs), amp


def welch_psd(x: np.ndarray, fs: float, nperseg: int = 4096) -> tuple[np.ndarray, np.ndarray]:
    x = np.asarray(x, dtype=float)
    nperseg = int(min(nperseg, len(x)))
    return signal.welch(x, fs=fs, window="hann", nperseg=nperseg, noverlap=nperseg // 2,
                        detrend="constant", scaling="density", return_onesided=True)


def integrate_psd(f: np.ndarray, p: np.ndarray, f_lo: float | None = None, f_hi: float | None = None) -> float:
    f, p = np.asarray(f), np.asarray(p)
    m = np.ones_like(f, dtype=bool)
    if f_lo is not None:
        m &= f >= f_lo
    if f_hi is not None:
        m &= f <= f_hi
    return float(np.trapezoid(p[m], f[m]))


def dominant_frequency(f: np.ndarray, amp: np.ndarray, f_min: float = 0.0) -> float:
    m = f > f_min
    return float(f[m][np.argmax(amp[m])])


def spectral_peaks(f: np.ndarray, y: np.ndarray, n_max: int = 8, rel_prominence: float = 0.05,
                   f_min: float = 0.0) -> list[dict]:
    m = f > f_min
    fm, ym = f[m], y[m]
    if len(ym) < 3 or np.max(ym) <= 0:
        return []
    idx, props = signal.find_peaks(ym, prominence=rel_prominence * np.max(ym))
    order = np.argsort(props["prominences"])[::-1][:n_max]
    return sorted(({"frequency_hz": float(fm[idx[i]]), "value": float(ym[idx[i]]),
                    "prominence": float(props["prominences"][i])} for i in order), key=lambda d: d["frequency_hz"])


def classify_peaks(peaks: list[dict], modal_hz: list[float], excitation_hz: list[float] | None = None,
                   tol: float = 0.05) -> list[dict]:
    """Label each spectral peak. A peak is a 'structural resonance' only if it lies within tol of a predicted modal
    frequency; 'excitation' if it matches a known forcing frequency; otherwise 'unclassified'.
    Not every FFT peak is a natural frequency."""
    out = []
    for p in peaks:
        f = p["frequency_hz"]
        label, ref = "unclassified", None
        for fx in excitation_hz or []:
            if abs(f - fx) <= tol * fx:
                label, ref = "excitation", fx
        for fm in modal_hz:
            if abs(f - fm) <= tol * fm:
                label, ref = "structural resonance", fm
                break
        out.append({**p, "classification": label, "matched_hz": ref})
    return out


def half_power_damping(f: np.ndarray, mag: np.ndarray, f_peak: float) -> float | None:
    """Estimate damping ratio from the half-power bandwidth zeta ~ (f2 - f1) / (2 fn)."""
    i = int(np.argmin(np.abs(f - f_peak)))
    hp = mag[i] / np.sqrt(2)
    lo = i
    while lo > 0 and mag[lo] > hp:
        lo -= 1
    hi = i
    while hi < len(mag) - 1 and mag[hi] > hp:
        hi += 1
    if lo == 0 or hi == len(mag) - 1:
        return None
    f1 = np.interp(hp, [mag[lo], mag[lo + 1]], [f[lo], f[lo + 1]])
    f2 = np.interp(hp, [mag[hi], mag[hi - 1]], [f[hi], f[hi - 1]])
    return float((f2 - f1) / (2 * f[i]))
