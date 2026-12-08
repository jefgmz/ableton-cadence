"""Loudness and spectrum analyzers for Ableton Creative Assistant (optional package).

Registered through the "aca.audio_analyzers" entry point; aca.analysis.audio loads them on first use.
Measurements only: they describe an exported file, they don't judge it.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any, List

import numpy as np

from aca.contracts.coach import AudioAnalysisResult, AudioInput
from aca_audio.wav import read_wav
from aca_audio import loudness as _loud
from aca_audio import spectrum as _spec

MAX_SECONDS = 20 * 60


class LoudnessAnalyzer:
    name = "aca-audio loudness"
    kinds = {"loudness"}

    def analyze(self, audio: AudioInput, kind: str) -> AudioAnalysisResult:
        samples, rate = read_wav(Path(audio.path))
        _check(samples, rate)
        return AudioAnalysisResult(kind=kind, status="completed", analyzer=self.name, metrics=_loud.measure(samples, rate),
                                   reason="Measured from %s (%d Hz, %d channel(s), %.1f s)" % (
                                       Path(audio.path).name, rate, samples.shape[1], samples.shape[0] / rate))


class SpectrumAnalyzer:
    name = "aca-audio spectrum"
    kinds = {"spectral"}

    def analyze(self, audio: AudioInput, kind: str) -> AudioAnalysisResult:
        samples, rate = read_wav(Path(audio.path))
        _check(samples, rate)
        return AudioAnalysisResult(kind=kind, status="completed", analyzer=self.name, metrics=_spec.measure(samples, rate),
                                   reason="Average spectrum of %s" % Path(audio.path).name)


def _check(samples: "np.ndarray[Any, Any]", rate: int) -> None:
    if samples.shape[0] < rate // 2:
        raise ValueError("The file is shorter than half a second")
    if samples.shape[0] > MAX_SECONDS * rate:
        raise ValueError("The file is longer than %d minutes" % (MAX_SECONDS // 60))
    if samples.shape[1] > 2:
        raise ValueError("Only mono and stereo files are supported")


def analyzers() -> List[Any]:
    return [LoudnessAnalyzer(), SpectrumAnalyzer()]


__all__: List[str] = ["LoudnessAnalyzer", "SpectrumAnalyzer", "analyzers"]
