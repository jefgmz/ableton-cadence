"""Export a ProductionPlan as a Standard MIDI File (sections laid end to end) for auditioning."""

from __future__ import annotations

from typing import Any, Dict, List

from aca.contracts.music import ProductionPlan
from aca.midi.smf import write_smf


def plan_to_smf(plan: ProductionPlan) -> bytes:
    """One MIDI track per plan track; each section's clip is looped to the section's length."""
    bar_beats = plan.time_signature[0] * 4 / plan.time_signature[1]
    parts: List[Dict[str, Any]] = []
    for track in plan.tracks:
        notes: List[Dict[str, Any]] = []
        for section in plan.sections:
            pattern = track.patterns.get(section.name)
            if pattern is None:
                continue
            start = section.start_bar * bar_beats
            section_len = section.bars * bar_beats
            loop = 0.0
            while loop < section_len - 1e-6:
                for n in pattern.notes:
                    t = loop + n.start_time
                    if t < section_len - 1e-6:
                        notes.append({"pitch": n.pitch, "start_time": start + t,
                                      "duration": min(n.duration, section_len - t), "velocity": n.velocity})
                loop += pattern.length_beats
        parts.append({"name": track.name, "role": track.role, "notes": notes})
    return write_smf(parts, plan.tempo_bpm, plan.time_signature)
