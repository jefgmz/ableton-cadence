"""Minimal RIFF/WAVE reader: PCM 8/16/24/32-bit and IEEE float 32/64-bit, any channel count."""

from __future__ import annotations

import struct
from pathlib import Path
from typing import Any, Tuple

import numpy as np


def read_wav(path: Path) -> Tuple["np.ndarray[Any, Any]", int]:
    """(samples as float64 in -1..1 with shape (frames, channels), sample rate)."""
    data = path.read_bytes()
    if len(data) < 12 or data[:4] not in (b"RIFF", b"RF64") or data[8:12] != b"WAVE":
        raise ValueError("%s is not a WAV file (export WAV from Live to analyze it)" % path.name)
    pos = 12
    fmt = None
    raw = None
    while pos + 8 <= len(data):
        cid, size = data[pos:pos + 4], struct.unpack("<I", data[pos + 4:pos + 8])[0]
        body = data[pos + 8:pos + 8 + size]
        if cid == b"fmt ":
            fmt = struct.unpack("<HHIIHH", body[:16])
            if fmt[0] == 0xFFFE and len(body) >= 26:                 # WAVE_FORMAT_EXTENSIBLE: real format in the GUID
                fmt = (struct.unpack("<H", body[24:26])[0],) + fmt[1:]
        elif cid == b"data":
            raw = body
        pos += 8 + size + (size & 1)
    if fmt is None or raw is None:
        raise ValueError("%s has no audio data" % path.name)
    tag, channels, rate, _, _, bits = fmt
    width = bits // 8
    usable = len(raw) - len(raw) % (width * channels)
    raw = raw[:usable]
    if tag == 1:
        if bits == 8:
            x = (np.frombuffer(raw, dtype=np.uint8).astype(np.float64) - 128.0) / 128.0
        elif bits == 16:
            x = np.frombuffer(raw, dtype="<i2").astype(np.float64) / 32768.0
        elif bits == 24:
            b = np.frombuffer(raw, dtype=np.uint8).reshape(-1, 3).astype(np.int32)
            ints = b[:, 0] | (b[:, 1] << 8) | (b[:, 2] << 16)
            ints = np.where(ints >= 1 << 23, ints - (1 << 24), ints)
            x = ints.astype(np.float64) / float(1 << 23)
        elif bits == 32:
            x = np.frombuffer(raw, dtype="<i4").astype(np.float64) / float(1 << 31)
        else:
            raise ValueError("Unsupported PCM bit depth %d" % bits)
    elif tag == 3 and bits in (32, 64):
        x = np.frombuffer(raw, dtype="<f4" if bits == 32 else "<f8").astype(np.float64)
    else:
        raise ValueError("Unsupported WAV encoding (format %d, %d bits)" % (tag, bits))
    return x.reshape(-1, channels), int(rate)
