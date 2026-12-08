"""Genre knowledge engine: library integrity, subgenre inheritance, text lookup, hybrids, user styles."""

import json

import pytest

from aca.styles import StyleLibrary, blend, describe, deep_merge, iter_profiles, library, validate_profile

FAMILIES = {"electronic", "house", "techno", "hiphop", "rnb", "pop", "rock", "reggae", "dancehall", "afrobeat",
            "afro_house", "latin", "jazz", "funk", "soul", "ambient", "cinematic", "experimental"}


def test_library_covers_requested_families_and_loads_clean():
    lib = library()
    assert lib.load_errors == {}
    assert FAMILIES <= set(lib.families)
    assert {"deep_house", "tech_house", "progressive_house", "melodic_house"} <= set(lib.families["house"]["subgenres"])
    assert {"minimal_techno", "melodic_techno", "dub_techno"} <= set(lib.families["techno"]["subgenres"])


def test_every_resolved_profile_is_valid():
    for profile in iter_profiles(library()):
        assert validate_profile(profile) == [], profile["id"]
        assert profile["tempo"]["range"][0] <= profile["tempo"]["typical"] <= profile["tempo"]["range"][1]


def test_subgenre_overrides_inherit_the_rest():
    deep = library().resolve("house", "deep_house")
    assert deep["id"] == "house/deep_house"
    assert deep["harmony"]["style"] == "jazz_minor"
    assert deep["rhythm"]["kick"] == "four_on_floor"                # inherited
    assert deep["roles"]["chords"]["style"] == "broken"
    assert deep["roles"]["bass"]["style"] == "offbeat"                # inherited role spec
    assert len(deep["production"]) > len(library().resolve("house")["production"])


@pytest.mark.parametrize("text,expected", [
    ("dark melodic house with rhodes", ("house", "melodic_house")),
    ("a reggae fusion tune", ("reggae", "reggae_fusion")),
    ("lofi beat to study", ("hiphop", "lofi")),
    ("tech-house groove", ("house", "tech_house")),
    ("bossa nova", ("latin", "bossa_nova")),
    ("something hip hop", ("hiphop", None)),
    ("an R&B slow jam", ("rnb", None)),
])
def test_find_matches_names_and_aliases(text, expected):
    assert library().find(text) == expected


def test_find_all_reports_hybrids_in_order():
    assert library().find_all("afro house meets jazz") == [("afro_house", None), ("jazz", None)]
    assert library().find("nothing musical here") is None


def test_resolve_by_name_and_unknown_errors():
    assert library().resolve("Deep house")["id"] == "house/deep_house"
    with pytest.raises(KeyError):
        library().resolve("polka-step")
    with pytest.raises(KeyError):
        library().resolve("house", "polka")


def test_blend_keeps_primary_groove_and_mixes_color():
    lib = library()
    hybrid = blend(lib.resolve("afro_house"), lib.resolve("jazz"), 0.5)
    assert hybrid["hybrid_of"] == ["afro_house", "jazz"]
    assert hybrid["rhythm"]["kick"] == "four_on_floor"
    assert hybrid["harmony"]["style"] == "jazz" and hybrid["harmony"]["extensions"] == "extended"
    assert 0.15 < hybrid["rhythm"]["swing"] < 0.66
    assert "keys" in hybrid["roles"]                                   # jazz brings its keys role
    assert validate_profile(hybrid) == []
    light = blend(lib.resolve("reggae"), lib.resolve("pop"), 0.2)
    assert light["harmony"]["style"] == lib.resolve("reggae")["harmony"]["style"]
    assert light["tempo"]["range"][0] <= light["tempo"]["typical"] <= light["tempo"]["range"][1]


def test_user_defined_style_with_base(tmp_path):
    (tmp_path / "jungle_dub.json").write_text(json.dumps({
        "id": "jungle_dub", "name": "Jungle dub", "base": "reggae",
        "tempo": {"range": [160, 175], "typical": 170}, "rhythm": {"kick": "breakbeat", "snare": "backbeat"}}))
    (tmp_path / "broken.json").write_text(json.dumps({"id": "broken", "name": "Broken"}))
    lib = StyleLibrary(extra_dirs=[tmp_path])
    style = lib.resolve("jungle_dub")
    assert style["tempo"]["typical"] == 170
    assert style["roles"]["bass"]["style"] == "reggae"                 # inherited from reggae
    assert "jungle_dub" in lib.user_ids
    assert "broken" in lib.load_errors and "broken" not in lib.families
    assert describe(style)["groove"]["kick"] == "breakbeat"


def test_validate_profile_reports_bad_vocabulary():
    bad = deep_merge(library().resolve("pop"), {"rhythm": {"kick": "polka"}, "harmony": {"style": "random"},
                                                "tempo": {"range": [100, 90], "typical": 95}})
    errors = " ".join(validate_profile(bad))
    assert "kick" in errors and "harmony" in errors and "tempo" in errors
