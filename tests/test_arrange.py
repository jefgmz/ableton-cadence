"""Arrangement engine: genre forms, energy, role entries, and edits."""

import pytest

from aca.arrange import (FORMS, add_role, arrange, energy_curve, extend, fit_length, insert, remove, remove_role,
                         simplify, total_bars, vary)

ROLES = ["drums", "percussion", "bass", "chords", "pad", "lead", "arp"]


@pytest.mark.parametrize("form", list(FORMS))
def test_every_form_is_contiguous_and_has_contrast(form):
    sections = arrange(form, ROLES, unit=8)
    assert all(b.start_bar == a.start_bar + a.bars for a, b in zip(sections, sections[1:]))
    energies = [s.energy for s, in zip(sections)]
    assert max(energies) - min(energies) >= 0.3
    assert len({s.name for s in sections}) == len(sections)


def test_forms_are_genre_specific():
    club = [s.kind for s in arrange("club", ROLES, unit=16)]
    pop = [s.kind for s in arrange("pop_song", ROLES)]
    jazz = [s.kind for s in arrange("head_solos", ROLES)]
    assert "drop" in club and "chorus" not in club
    assert pop.count("chorus") == 3 and "bridge" in pop
    assert jazz.count("head") == 2 and "solo" in jazz


def test_breakdown_drops_the_drums_and_drop_has_everything():
    sections = {s.kind: s for s in arrange("club", ROLES, unit=16)}
    assert "drums" not in sections["breakdown"].roles
    assert set(ROLES) == set(sections["drop"].roles)


def test_loop_and_section_outputs():
    loop = arrange("club", ROLES, output="loop", total_bars=16)
    assert len(loop) == 1 and loop[0].bars == 16
    chosen = arrange("pop_song", ROLES, kinds=["verse", "chorus"])
    assert [s.kind for s in chosen] == ["verse", "chorus"] and chosen[1].energy > chosen[0].energy


def test_edits():
    s = arrange("pop_song", ROLES)
    longer = extend(s, "Bridge", 4)
    assert total_bars(longer) == total_bars(s) + 4
    with_break = insert(s, "breakdown", 4, after="Chorus", roles=ROLES)
    assert [x.kind for x in with_break].index("breakdown") == [x.name for x in s].index("Chorus") + 1
    assert total_bars(remove(s, "Bridge")) == total_bars(s) - 8
    assert all("arp" not in x.roles for x in remove_role(s, "arp"))
    assert all("fx" in x.roles for x in add_role(s, "fx", kinds=["chorus"]) if x.kind == "chorus")
    assert all(len(x.roles) <= 2 for x in simplify(s, 2))
    assert "variation" in [x for x in vary(s, "Chorus 2") if x.name == "Chorus 2"][0].notes
    assert energy_curve(s)[0][0] == "Intro"
    with pytest.raises(KeyError):
        extend(s, "Nope", 2)


def test_fit_length_scales_to_target():
    s = fit_length(arrange("pop_song", ROLES), 32)
    assert 28 <= total_bars(s) <= 40 and all(x.bars % 2 == 0 for x in s)
