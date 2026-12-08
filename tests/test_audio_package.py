"""The optional aca-audio package: WAV reading, BS.1770 loudness, spectrum, and the analyzer port."""

import math
import struct
import sys
from pathlib import Path

import pytest

np = pytest.importorskip("numpy")
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "packages" / "aca-audio" / "src"))

from aca_audio import LoudnessAnalyzer, SpectrumAnalyzer, analyzers, loudness, spectrum  # noqa: E402
from aca_audio.wav import read_wav  # noqa: E402

from aca.analysis import audio  # noqa: E402
from aca.contracts.coach import AudioInput  # noqa: E402

RATE = 48000


def _sine(seconds=10.0, freq=1000.0, dbfs=-20.0, channels=1):
    t = np.arange(int(RATE * seconds)) / RATE
    x = 10 ** (dbfs / 20) * np.sin(2 * math.pi * freq * t)
    return np.stack([x] * channels, axis=1)


def _write(path, samples, bits=16, float_=False):
    frames, channels = samples.shape
    if float_:
        raw = samples.astype("<f4").tobytes()
        tag, bits = 3, 32
    elif bits == 16:
        raw = np.clip(np.round(samples * 32767), -32768, 32767).astype("<i2").tobytes()
        tag = 1
    else:                                                    # 24-bit
        ints = np.clip(np.round(samples * (2 ** 23 - 1)), -2 ** 23, 2 ** 23 - 1).astype(np.int32).reshape(-1)
        raw = b"".join(struct.pack("<i", int(v))[:3] for v in ints)
        tag = 1
    block = channels * bits // 8
    fmt = struct.pack("<HHIIHH", tag, channels, RATE, RATE * block, block, bits)
    body = b"WAVE" + b"fmt " + struct.pack("<I", len(fmt)) + fmt + b"data" + struct.pack("<I", len(raw)) + raw
    path.write_bytes(b"RIFF" + struct.pack("<I", len(body)) + body)
    return path


def test_loudness_matches_the_bs1770_reference_tones():
    assert loudness.measure(_sine(), RATE)["integrated_lufs"] == pytest.approx(-23.0, abs=0.1)
    assert loudness.measure(_sine(channels=2), RATE)["integrated_lufs"] == pytest.approx(-20.0, abs=0.1)
    quiet = loudness.measure(_sine(dbfs=-80), RATE)
    assert quiet["integrated_lufs"] is None                  # below the -70 LUFS absolute gate


def test_loudness_range_and_peak():
    loud_soft = np.vstack([_sine(6, dbfs=-10), _sine(6, dbfs=-30)])
    m = loudness.measure(loud_soft, RATE)
    assert 15 < m["loudness_range_lu"] < 21
    assert m["sample_peak_dbfs"] == pytest.approx(-10.0, abs=0.05) and m["true_peak"] == "not measured"


def test_spectrum_puts_energy_in_the_right_band():
    bands = spectrum.measure(_sine(freq=100.0), RATE)["band_energy_db"]
    assert bands["bass"] == pytest.approx(0.0, abs=0.1) and bands["highs"] < -60
    high = spectrum.measure(_sine(freq=8000.0), RATE)
    assert high["band_energy_db"]["highs"] == pytest.approx(0.0, abs=0.1) and 7500 < high["centroid_hz"] < 8500


@pytest.mark.parametrize("bits, float_", [(16, False), (24, False), (32, True)])
def test_wav_reader_formats(tmp_path, bits, float_):
    x = _sine(1.0, channels=2)
    data, rate = read_wav(_write(tmp_path / "a.wav", x, bits, float_))
    assert rate == RATE and data.shape == x.shape and np.max(np.abs(data - x)) < 1e-3


def test_wav_reader_rejects_other_files(tmp_path):
    bad = tmp_path / "song.mp3"
    bad.write_bytes(b"ID3\x03not audio")
    with pytest.raises(ValueError):
        read_wav(bad)


@pytest.fixture
def plugged():
    audio.unregister_all()
    for a in analyzers():
        audio.register(a)
    yield
    audio.unregister_all()


def test_analyzers_plug_into_the_port(plugged, tmp_path):
    wav = _write(tmp_path / "mix.wav", _sine(5.0, channels=2))
    res = audio.request("loudness", AudioInput(path=str(wav)))
    assert res.status == "completed" and res.metrics["integrated_lufs"] == pytest.approx(-20.0, abs=0.15)
    spec = audio.request("spectral", AudioInput(path=str(wav)))
    assert spec.status == "completed" and spec.metrics["band_energy_db"]["mids"] == pytest.approx(0.0, abs=0.1)
    assert audio.request("masking", AudioInput(path=str(wav))).status == "unavailable"      # never claimed
    short = _write(tmp_path / "blip.wav", _sine(0.1))
    assert audio.request("loudness", AudioInput(path=str(short))).status == "failed"


def test_analyze_audio_tool_uses_the_package(plugged, tmp_path):
    from aca.mcp import server
    wav = _write(tmp_path / "mix.wav", _sine(5.0))
    out = server.mcp._tool_manager._tools["analyze_audio"].fn(kind="loudness", file=str(wav))
    assert out["success"] and out["data"]["metrics"]["integrated_lufs"] == pytest.approx(-23.0, abs=0.15)


def test_without_the_package_loudness_says_how_to_enable(monkeypatch):
    audio.unregister_all()
    res = audio.request("loudness")
    assert res.status == "unavailable" and "aca-audio" in res.how_to_enable


def test_analyzer_classes_declare_their_kinds():
    assert LoudnessAnalyzer().kinds == {"loudness"} and SpectrumAnalyzer().kinds == {"spectral"}
