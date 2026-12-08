"""Regenerate the auditionable MIDI fixtures in tests/fixtures/midi from fixed prompts and seeds.

    uv run python scripts/make_midi_fixtures.py

Each .mid opens in any DAW; the matching .json holds the plan summary. Tests compare fresh
output with these files byte for byte, so any change to generation shows up in review.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from aca.planner import plan_from_text, summary  # noqa: E402
from aca.planner.export import plan_to_smf  # noqa: E402

FIXTURES = {
    "house_deep_loop": "deep house loop in A minor, 8 bars",
    "techno_melodic_loop": "melodic techno loop at 128 bpm",
    "reggae_one_drop_song": "roots reggae song in D minor",
    "hiphop_lofi_loop": "lofi hip hop beat with rhodes",
    "trap_dark_loop": "dark trap beat",
    "pop_happy_song": "happy pop song in G major",
    "rnb_neo_soul_loop": "neo soul loop",
    "afro_house_loop": "afro house loop",
    "afrobeat_loop": "afrobeat groove loop",
    "latin_bossa_loop": "bossa nova loop",
    "jazz_head": "jazz head in F",
    "funk_loop": "funk groove loop",
    "ambient_lydian_loop": "ambient textures in D lydian",
    "cinematic_68_loop": "dark cinematic loop in 6/8",
    "experimental_78_loop": "experimental idm loop in 7/8",
    "hybrid_afro_house_jazz": "afro house meets jazz loop",
    "melody_c_major": "just a melody in C major, pop",
}
OUT = ROOT / "tests" / "fixtures" / "midi"


def build(name: str, text: str) -> tuple[bytes, str]:
    plan, _, _ = plan_from_text(text, seed=7)
    return plan_to_smf(plan), json.dumps(summary(plan), indent=1, sort_keys=True, ensure_ascii=False) + "\n"


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    for name, text in FIXTURES.items():
        midi, info = build(name, text)
        (OUT / (name + ".mid")).write_bytes(midi)
        (OUT / (name + ".json")).write_text(info, encoding="utf-8")
        print("%-26s %6d bytes  %s" % (name, len(midi), text))


if __name__ == "__main__":
    main()
