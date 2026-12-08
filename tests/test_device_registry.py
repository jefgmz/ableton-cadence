"""Device registry: candidates, native floor and substitution classes (D10, D16)."""

from aca.devices import DeviceRegistry, native_floor
from aca.integrations.fake import FakeAdapter


def registry(browser):
    fake = FakeAdapter(browser=browser)
    return DeviceRegistry(lambda q, cats: fake.browse(q, cats))


def test_first_candidate_is_exact():
    r = registry({"Skanker Bass.adg": 1, "Drift": 1}).resolve("Bass", "instrument", ["Skanker Bass", "Drift"])
    assert r.substitution.cls == "exact" and r.substitution.resolved == "Skanker Bass"


def test_listed_preset_alternative_is_equivalent():
    r = registry({"Selekta Bass.adv": 1}).resolve("Bass", "instrument", ["Skanker Bass", "Selekta Bass"])
    assert r.substitution.cls == "equivalent" and "Selekta Bass" in r.substitution.note


def test_bare_device_in_candidates_is_different():
    r = registry({"Analog": 1}).resolve("Bass", "instrument", ["Skanker Bass", "Analog"])
    assert r.substitution.cls == "different"


def test_native_floor_when_no_candidate_exists():
    r = registry({"Drift": 1}).resolve("Lead", "instrument", ["Sweet Lead", "Sparkle Lead"])
    assert r.substitution.cls == "different" and r.substitution.resolved == "Drift" and r.audible


def test_silent_floor_is_flagged():
    r = registry({"Drum Rack": 1}).resolve("Drums", "drum_kit", ["Selectah Kit"])
    assert r.substitution.resolved == "Drum Rack" and not r.audible and "no sound" in r.substitution.note


def test_missing_effect_is_reported_not_substituted_blindly():
    r = registry({}).resolve("Pad", "audio_effect", ["Chorus-Ensemble"])
    assert r.substitution.cls == "missing" and r.substitution.resolved is None


def test_effect_floor_follows_its_role():
    assert native_floor("audio_effect", "Glue Compressor")[0]["name"] == "Compressor"
    r = registry({"Reverb": 2}).resolve("Verb", "audio_effect", ["Hybrid Reverb"])
    assert r.substitution.resolved == "Reverb" and r.substitution.cls == "different"


def test_browser_is_searched_once_per_name():
    calls = []
    fake = FakeAdapter(browser={"Drift": 1})
    reg = DeviceRegistry(lambda q, cats: calls.append(q) or fake.browse(q, cats))
    reg.resolve("A", "instrument", ["Drift"])
    reg.resolve("B", "instrument", ["Drift"])
    assert calls == ["Drift"]
