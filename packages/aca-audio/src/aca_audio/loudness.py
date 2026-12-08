"""ITU-R BS.1770-4 loudness with EBU R128 measures (integrated, range, short-term, momentary)."""

from __future__ import annotations

import math
from typing import Any, Dict, List, Tuple

import numpy as np



def _impulse_response(stages: List[Tuple[Tuple[float, float, float], Tuple[float, float, float]]], taps: int) -> Any:
    """Impulse response of the cascaded biquads (computed once; short pure-Python loop)."""
    x = [1.0] + [0.0] * (taps - 1)
    for (b0, b1, b2), (_, a1, a2) in stages:
        y: List[float] = []
        x1 = x2 = y1 = y2 = 0.0
        for xn in x:
            yn = b0 * xn + b1 * x1 + b2 * x2 - a1 * y1 - a2 * y2
            y.append(yn)
            x2, x1, y2, y1 = x1, xn, y1, yn
        x = y
    return np.array(x)


def _fir(h: Any, x: Any, block: int = 1 << 16) -> Any:
    """Overlap-add FFT convolution per channel (exact for the truncated impulse response)."""
    n_fft = 1
    while n_fft < block + h.size - 1:
        n_fft <<= 1
    hf = np.fft.rfft(h, n_fft)
    out = np.zeros((x.shape[0] + h.size - 1, x.shape[1]))
    for start in range(0, x.shape[0], block):
        seg = x[start:start + block]
        conv = np.fft.irfft(np.fft.rfft(seg, n_fft, axis=0) * hf[:, None], n_fft, axis=0)[: seg.shape[0] + h.size - 1]
        out[start:start + conv.shape[0]] += conv
    return out[: x.shape[0]]


def k_weighting(rate: int) -> List[Tuple[Tuple[float, float, float], Tuple[float, float, float]]]:
    """The two BS.1770 pre-filters for any sample rate (high shelf, then high pass)."""
    f0, g, q = 1681.974450955533, 3.999843853973347, 0.7071752369554196
    k = math.tan(math.pi * f0 / rate)
    vh = 10 ** (g / 20.0)
    vb = vh ** 0.4996667741545416
    a0 = 1.0 + k / q + k * k
    shelf = ((vh + vb * k / q + k * k) / a0, 2.0 * (k * k - vh) / a0, (vh - vb * k / q + k * k) / a0)
    shelf_a = (1.0, 2.0 * (k * k - 1.0) / a0, (1.0 - k / q + k * k) / a0)
    f0, q = 38.13547087602444, 0.5003270373238773
    k = math.tan(math.pi * f0 / rate)
    a0 = 1.0 + k / q + k * k
    hp = (1.0, -2.0, 1.0)
    hp_a = (1.0, 2.0 * (k * k - 1.0) / a0, (1.0 - k / q + k * k) / a0)
    return [(shelf, shelf_a), (hp, hp_a)]


def _block_loudness(weighted: Any, rate: int, window_s: float, hop_s: float) -> Any:
    win, hop = int(round(window_s * rate)), int(round(hop_s * rate))
    if weighted.shape[0] < win:
        return np.array([])
    power = weighted ** 2
    csum = np.vstack([np.zeros((1, power.shape[1])), np.cumsum(power, axis=0)])
    starts = np.arange(0, weighted.shape[0] - win + 1, hop)
    mean = (csum[starts + win] - csum[starts]) / win            # per channel
    z = mean.sum(axis=1)                                         # L and R weights are 1.0
    with np.errstate(divide="ignore"):
        return -0.691 + 10 * np.log10(np.maximum(z, 1e-20))


def _gated_mean(lk: Any, relative_lu: float) -> float | None:
    abs_gated = lk[lk > -70.0]
    if abs_gated.size == 0:
        return None
    energy = np.mean(10 ** ((abs_gated + 0.691) / 10))
    gate = -0.691 + 10 * math.log10(energy) + relative_lu
    rel = abs_gated[abs_gated > gate]
    if rel.size == 0:
        return None
    return float(-0.691 + 10 * math.log10(np.mean(10 ** ((rel + 0.691) / 10))))


def measure(samples: Any, rate: int) -> Dict[str, Any]:
    taps = int(rate * 0.5)                                       # the 38 Hz high pass has settled after 0.5 s
    x = _fir(_impulse_response(k_weighting(rate), taps), samples)
    momentary = _block_loudness(x, rate, 0.4, 0.1)               # 400 ms, 75% overlap
    short = _block_loudness(x, rate, 3.0, 1.0)                   # 3 s
    integrated = _gated_mean(momentary, -10.0) if momentary.size else None
    lra = None
    if short.size:
        abs_gated = short[short > -70.0]
        if abs_gated.size:
            energy = np.mean(10 ** ((abs_gated + 0.691) / 10))
            rel = abs_gated[abs_gated > -0.691 + 10 * math.log10(energy) - 20.0]
            if rel.size >= 2:
                lra = float(np.percentile(rel, 95) - np.percentile(rel, 10))
    peak = float(np.max(np.abs(samples))) if samples.size else 0.0
    return {
        "integrated_lufs": None if integrated is None else round(integrated, 2),
        "loudness_range_lu": None if lra is None else round(lra, 2),
        "max_short_term_lufs": round(float(short.max()), 2) if short.size else None,
        "max_momentary_lufs": round(float(momentary.max()), 2) if momentary.size else None,
        "sample_peak_dbfs": round(20 * math.log10(peak), 2) if peak > 0 else None,
        "true_peak": "not measured",
        "standard": "ITU-R BS.1770-4 gating; EBU Tech 3342 loudness range",
    }
