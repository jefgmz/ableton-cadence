"""Audio analysis port (roadmap). No analyzer ships today.

Live's API gives this integration no access to audio, so spectral, loudness, phase, masking,
transient and mix analysis are never claimed. An analyzer can be registered later (for example
one that reads an exported WAV); until then every request answers "unavailable" with the reason
and what would enable it. The coach and the doctor only cite audio evidence from a result whose
status is "completed".

    class MyLoudness:
        name = "my-loudness"
        kinds = {"loudness"}
        def analyze(self, audio: AudioInput, kind: str) -> AudioAnalysisResult: ...

    register(MyLoudness())
"""

from __future__ import annotations

from pathlib import Path
from typing import Protocol

from aca.contracts.coach import AUDIO_KINDS, AudioAnalysisResult, AudioInput

AUDIO_EXTENSIONS = (".wav", ".aif", ".aiff", ".flac")
WHY = ("This integration reads Live's session (names, devices, clips, notes), not its audio, and no audio "
       "analyzer for this kind is installed")
ENABLE = ("Export or bounce the audio (File > Export Audio/Video) and install an audio analyzer for this kind; "
          "until then, judge it by ear or with Live's Spectrum and a meter")


class AudioAnalyzer(Protocol):
    name: str
    kinds: set[str]

    def analyze(self, audio: AudioInput, kind: str) -> AudioAnalysisResult: ...


_ANALYZERS: list[AudioAnalyzer] = []
ENTRY_POINT_GROUP = "aca.audio_analyzers"
_plugins_loaded = False
PLUGIN_ERRORS: list[str] = []


def register(analyzer: AudioAnalyzer) -> None:
    _ANALYZERS.append(analyzer)


def unregister_all() -> None:
    global _plugins_loaded
    _ANALYZERS.clear()
    _plugins_loaded = True          # tests start from a clean slate; plugins are not reloaded


def load_plugins() -> None:
    """Register analyzers from installed packages (entry point group "aca.audio_analyzers"), once.
    Only packages the producer installed are loaded; a broken plugin is reported, never fatal."""
    global _plugins_loaded
    if _plugins_loaded:
        return
    _plugins_loaded = True
    from importlib.metadata import entry_points
    for ep in entry_points(group=ENTRY_POINT_GROUP):
        try:
            for analyzer in ep.load()():
                register(analyzer)
        except Exception as e:  # noqa: BLE001
            PLUGIN_ERRORS.append("%s: %s" % (ep.name, e))


def analyzers() -> list[str]:
    load_plugins()
    return [a.name for a in _ANALYZERS]


def available(kind: str) -> bool:
    load_plugins()
    return any(kind in a.kinds for a in _ANALYZERS)


def request(kind: str, audio: AudioInput | None = None) -> AudioAnalysisResult:
    """Run an analysis if (and only if) suitable audio and an analyzer exist."""
    if kind not in AUDIO_KINDS:
        return AudioAnalysisResult(kind=kind, status="unavailable",
                                   reason="Unknown analysis '%s' (known: %s)" % (kind, ", ".join(AUDIO_KINDS)))
    load_plugins()
    analyzer = next((a for a in _ANALYZERS if kind in a.kinds), None)
    if analyzer is None:
        enable = ENABLE if kind not in ("loudness", "spectral") else (
            "Install the optional analyzer: uv pip install aca-audio (in this repository: ./packages/aca-audio), then "
            "export the audio from Live and pass the file")
        return AudioAnalysisResult(kind=kind, status="unavailable", reason=WHY, how_to_enable=enable)
    if audio is None:
        return AudioAnalysisResult(kind=kind, status="unavailable", analyzer=analyzer.name,
                                   reason="No audio was given; %s needs an audio file" % kind,
                                   how_to_enable="Pass an exported audio file")
    path = Path(audio.path).expanduser()
    if path.suffix.lower() not in AUDIO_EXTENSIONS or not path.is_file():
        return AudioAnalysisResult(kind=kind, status="unavailable", analyzer=analyzer.name,
                                   reason="%s is not a readable audio file (%s)" % (audio.path, ", ".join(AUDIO_EXTENSIONS)))
    try:
        res = analyzer.analyze(audio, kind)
    except Exception as e:  # noqa: BLE001 - an analyzer failing is reported, never turned into a claim
        return AudioAnalysisResult(kind=kind, status="failed", analyzer=analyzer.name, reason=str(e))
    if res.status == "completed" and not res.metrics:
        return AudioAnalysisResult(kind=kind, status="failed", analyzer=analyzer.name,
                                   reason="the analyzer returned no measurements")
    return res


__all__ = ["AudioAnalyzer", "analyzers", "available", "register", "request", "unregister_all"]
