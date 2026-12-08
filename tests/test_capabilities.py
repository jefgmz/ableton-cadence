"""Capability registry: static + probe + verification log."""

from aca import capabilities
from aca.contracts.daw import DawInfo, ProbeResult
from aca.integrations.fake import FakeAdapter


def _probe(version="11.3.22", platform="darwin", connected=True):
    return ProbeResult(adapter="ableton_remote_script", connected=connected,
                       daw=DawInfo(version=version, platform=platform))


def test_verified_only_where_logged():
    caps = capabilities.build(_probe(), FakeAdapter().supported_operations())
    assert caps.entries["clip.create_with_notes"].verification == "verified"
    assert caps.entries["clip.create_with_notes"].verified_on == ["live-11.3.22/macos"]
    assert caps.entries["return.create"].verification == "documented"   # never run in real Live yet
    other = capabilities.build(_probe(version="12.4.5"), FakeAdapter().supported_operations())
    assert other.entries["clip.create_with_notes"].verification == "documented"


def test_version_specific_limitations():
    on_11 = capabilities.build(_probe("11.3.22"), {"locator.create_batch"}).entries["locator.create_batch"]
    on_12 = capabilities.build(_probe("12.4.5"), {"locator.create_batch"}).entries["locator.create_batch"]
    assert any("cannot be set" in l for l in on_11.limitations)
    assert not any("cannot be set" in l for l in on_12.limitations)


def test_probe_beats_documentation():
    caps = capabilities.build(_probe(), {"track.create_midi"})
    assert caps.entries["track.create_midi"].available
    assert not caps.entries["track.delete"].available
    assert "does not provide" in (caps.entries["track.delete"].reason or "")


def test_disconnected_means_nothing_available_with_reason():
    caps = capabilities.build(_probe(connected=False), set())
    assert not any(e.available for e in caps.entries.values())
    assert caps.entries["scene.create"].reason == "Not connected to Live"


def test_known_unavailable_operations_are_explained():
    caps = capabilities.build(_probe(), FakeAdapter().supported_operations())
    assert "group" in (caps.entries["group.create"].reason or "")
    summary = capabilities.summary(caps)
    assert summary["midi_editing"]["arrangement_clips"] is False
    assert "return.create" in summary["unverified_on_this_setup"]
