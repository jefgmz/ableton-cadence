"""Standard MIDI File writer and reader (format 1), dependency-free.

Used to export generated parts so they can be auditioned in any DAW, and for byte-stable
fixtures in tests. Times are beats; resolution is PPQ ticks per beat. Drum roles go to
channel 10 (index 9), as General MIDI expects.
"""

from __future__ import annotations

import struct
from typing import Any, Dict, List, Sequence, Tuple

PPQ = 480
DRUM_ROLES = ("drums", "percussion")


def _vlq(value: int) -> bytes:
    out = [value & 0x7F]
    value >>= 7
    while value:
        out.append(0x80 | (value & 0x7F))
        value >>= 7
    return bytes(reversed(out))


def _chunk(kind: bytes, data: bytes) -> bytes:
    return kind + struct.pack(">I", len(data)) + data


def _track(events: List[Tuple[int, int, bytes]]) -> bytes:
    """events: (tick, order, raw bytes). Note-offs sort before note-ons at the same tick."""
    data = b""
    last = 0
    for tick, _, raw in sorted(events, key=lambda e: (e[0], e[1])):
        data += _vlq(tick - last) + raw
        last = tick
    return _chunk(b"MTrk", data + _vlq(0) + b"\xff\x2f\x00")


def _meta_name(name: str) -> bytes:
    encoded = name.encode("utf-8")[:120]
    return b"\xff\x03" + _vlq(len(encoded)) + encoded


def write_smf(parts: Sequence[Dict[str, Any]], tempo_bpm: float, time_signature: Tuple[int, int] = (4, 4),
              ppq: int = PPQ) -> bytes:
    """parts: [{"name", "role", "notes": [{pitch, start_time, duration, velocity, mute?}], "offset_beats"?}]."""
    num, den = time_signature
    den_pow = {1: 0, 2: 1, 4: 2, 8: 3, 16: 4}[den]
    tempo = int(round(60_000_000 / tempo_bpm))
    conductor = _track([
        (0, 0, _meta_name("tempo")),
        (0, 1, b"\xff\x51\x03" + tempo.to_bytes(3, "big")),
        (0, 2, b"\xff\x58\x04" + bytes([num, den_pow, 24, 8])),
    ])
    tracks = [conductor]
    melodic_channel = 0
    for part in parts:
        if part.get("role") in DRUM_ROLES:
            channel = 9
        else:
            channel = melodic_channel
            melodic_channel = (melodic_channel + 1) % 16
            if melodic_channel == 9:
                melodic_channel = 10
        offset = float(part.get("offset_beats", 0.0))
        events: List[Tuple[int, int, bytes]] = [(0, 0, _meta_name(str(part.get("name", part.get("role", "part")))))]
        for n in part["notes"]:
            if n.get("mute"):
                continue
            on = int(round((float(n["start_time"]) + offset) * ppq))
            off = max(on + 1, int(round((float(n["start_time"]) + offset + float(n["duration"])) * ppq)))
            pitch = max(0, min(127, int(n["pitch"])))
            velocity = max(1, min(127, int(round(float(n["velocity"])))))
            events.append((on, 2, bytes([0x90 | channel, pitch, velocity])))
            events.append((off, 1, bytes([0x80 | channel, pitch, 0])))
        tracks.append(_track(events))
    header = _chunk(b"MThd", struct.pack(">HHH", 1, len(tracks), ppq))
    return header + b"".join(tracks)


def read_smf(data: bytes) -> Dict[str, Any]:
    """Minimal reader for files this module writes (and most simple SMFs): tempo, meter, notes per track."""
    if data[:4] != b"MThd":
        raise ValueError("Not a MIDI file")
    _, ntracks, ppq = struct.unpack(">HHH", data[8:14])
    pos = 14
    result: Dict[str, Any] = {"ppq": ppq, "tempo_bpm": 120.0, "time_signature": (4, 4), "tracks": []}
    for _ in range(ntracks):
        if data[pos:pos + 4] != b"MTrk":
            raise ValueError("Bad track chunk")
        length = struct.unpack(">I", data[pos + 4:pos + 8])[0]
        body = data[pos + 8:pos + 8 + length]
        pos += 8 + length
        i, tick, status = 0, 0, 0
        name = ""
        open_notes: Dict[Tuple[int, int], Tuple[int, int]] = {}
        notes: List[Dict[str, Any]] = []
        while i < len(body):
            delta = 0
            while True:
                b = body[i]
                i += 1
                delta = (delta << 7) | (b & 0x7F)
                if not b & 0x80:
                    break
            tick += delta
            if body[i] & 0x80:
                status = body[i]
                i += 1
            if status == 0xFF:
                kind = body[i]
                ln = body[i + 1]
                payload = body[i + 2:i + 2 + ln]
                i += 2 + ln
                if kind == 0x03:
                    name = payload.decode("utf-8", "replace")
                elif kind == 0x51:
                    result["tempo_bpm"] = round(60_000_000 / int.from_bytes(payload, "big"), 3)
                elif kind == 0x58:
                    result["time_signature"] = (payload[0], 2 ** payload[1])
                continue
            kind, channel = status & 0xF0, status & 0x0F
            a, b2 = body[i], body[i + 1] if kind not in (0xC0, 0xD0) else 0
            i += 2 if kind not in (0xC0, 0xD0) else 1
            if kind == 0x90 and b2 > 0:
                open_notes[(channel, a)] = (tick, b2)
            elif kind in (0x80, 0x90) and (channel, a) in open_notes:
                start, vel = open_notes.pop((channel, a))
                notes.append({"pitch": a, "start_time": start / ppq, "duration": (tick - start) / ppq,
                              "velocity": vel, "channel": channel})
        result["tracks"].append({"name": name, "notes": sorted(notes, key=lambda n: (n["start_time"], n["pitch"]))})
    return result
