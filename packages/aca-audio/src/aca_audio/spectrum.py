"""Average spectrum: band energy shares, centroid and roll-off."""

from __future__ import annotations

import math
from typing import Any, Dict, List, Tuple

import numpy as np

BANDS: List[Tuple[str, float, float]] = [("sub", 20, 60), ("bass", 60, 250), ("low_mids", 250, 500), ("mids", 500, 2000),
                                         ("high_mids", 2000, 6000), ("highs", 6000, 20000)]


def measure(samples: Any, rate: int, frame: int = 4096) -> Dict[str, Any]:
    mono = samples.mean(axis=1)
    if mono.size < frame:
        mono = np.pad(mono, (0, frame - mono.size))
    hop = frame // 2
    window = np.hanning(frame)
    starts = range(0, mono.size - frame + 1, hop)
    power = np.zeros(frame // 2 + 1)
    count = 0
    for s in starts:
        spec = np.fft.rfft(mono[s:s + frame] * window)
        power += np.abs(spec) ** 2
        count += 1
    power /= max(1, count)
    freqs = np.fft.rfftfreq(frame, 1.0 / rate)
    total = float(power[(freqs >= 20) & (freqs <= min(20000, rate / 2))].sum()) or 1e-30
    bands: Dict[str, float] = {}
    for name, lo, hi in BANDS:
        sel = (freqs >= lo) & (freqs < min(hi, rate / 2))
        share = float(power[sel].sum()) / total
        bands[name] = round(10 * math.log10(share), 1) if share > 0 else None  # type: ignore[assignment]
    audible = (freqs >= 20) & (freqs <= min(20000, rate / 2))
    p, f = power[audible], freqs[audible]
    centroid = float((p * f).sum() / p.sum()) if p.sum() > 0 else 0.0
    cumulative = np.cumsum(p)
    rolloff = float(f[np.searchsorted(cumulative, 0.85 * cumulative[-1])]) if cumulative.size and cumulative[-1] > 0 else 0.0
    return {"band_energy_db": bands, "centroid_hz": round(centroid, 1), "rolloff_85_hz": round(rolloff, 1),
            "note": "Shares of the total energy (0 dB = all of it). A measurement of the file, not a verdict."}
