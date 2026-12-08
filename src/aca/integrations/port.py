"""The DawAdapter port (docs/architecture/ADAPTER_ARCHITECTURE.md).

Synchronous for now (A16): the only transport is a blocking local socket and
the MCP tools are synchronous. Make it async when an adapter needs it.
"""

from __future__ import annotations

from typing import Any, Protocol, Sequence

from aca.contracts.daw import Operation, OperationResult, ProbeResult, SessionContext

# Closed catalogue of operations (A4). Adapters declare which they support.
OPERATIONS: dict[str, str] = {
    # changes
    "song.set_properties": "tempo, time signature, key and scale",
    "track.create_midi": "append a MIDI track",
    "track.create_audio": "append an audio track",
    "track.set_properties": "name, color and mixer of a track, return or master",
    "return.create": "append a return track",
    "scene.create": "append a scene",
    "scene.set_properties": "name, tempo and color of a scene",
    "device.load": "load a browser item onto a track",
    "device.set_parameters": "set device parameters by name",
    "clip.create_with_notes": "create a session MIDI clip with notes",
    "clip.set_properties": "name, loop, launch and activation of a clip",
    "locator.create_batch": "place arrangement locators",
    "track.duplicate": "duplicate a track (copy lands right after it)",
    "clip.duplicate": "duplicate a session clip into the next slot",
    "notes.replace": "replace all notes of a session MIDI clip",
    "drums.fit_pads": "move a drum track's General MIDI notes onto the pads its Drum Rack really has",
    "device.insert_native": "insert a native device by name (Live 12.3+)",
    "clip.fire": "launch a session clip (audition; changes playback only)",
    "scene.fire": "launch a scene (audition; changes playback only)",
    "playback.stop": "stop clips and the transport (audition)",
    "envelope.set": "write a clip automation envelope (ramps as small steps)",
    "arrangement.place_clip": "copy a session clip into the Arrangement at a time, never over existing clips",
    # compensation (rollback)
    "track.delete": "delete a track the plan created",
    "return.delete": "delete a return the plan created",
    "scene.delete": "delete a scene the plan created",
    "clip.delete": "delete a clip the plan created",
    "device.delete": "delete a device the plan created",
    "locator.delete_batch": "delete locators the plan placed (by time)",
    "envelope.clear": "remove a clip envelope the plan wrote",
    "arrangement.delete_clip": "delete an Arrangement clip the plan placed",
    # reads
    "session.read": "structure of the set",
    "session.overview": "tracks, kinds, groups, devices, selection, arrangement",
    "inspect": "read allowlisted properties (verification)",
    "browser.search": "find loadable browser items by name",
}


class DawAdapter(Protocol):
    name: str

    def probe(self) -> ProbeResult: ...
    def session(self) -> SessionContext: ...
    def inspect(self, queries: Sequence[dict[str, Any]]) -> list[dict[str, Any]]: ...
    def browse(self, query: str, categories: Sequence[str] | None = None, limit: int = 5) -> list[dict[str, Any]]: ...
    def execute(self, op: Operation) -> OperationResult: ...
    def overview(self) -> dict[str, Any]: ...
    def clip_notes(self, track_index: int, clip_index: int) -> list[dict[str, Any]]: ...
    def track_devices(self, track_kind: str, track_index: int, include_params: bool) -> dict[str, Any]: ...
    def drum_pads(self, track_index: int) -> dict[str, Any]: ...
    def supported_operations(self) -> set[str]: ...
