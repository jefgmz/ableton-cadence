# AbletonCreativeAssistant Remote Script (runs inside Ableton Live; Python 3.7+)
from __future__ import absolute_import, print_function, unicode_literals

from _Framework.ControlSurface import ControlSurface
import hmac
import os
import socket
import sys
import json
import threading
import time
import traceback

# Change queue import for Python 2
try:
    import Queue as queue  # Python 2
except ImportError:
    import queue  # Python 3

# Constants for socket communication
DEFAULT_PORT = 9877
# Loopback, not 0.0.0.0. This socket loads browser items, edits the set and
# drives the transport, so anything that can reach the port controls the DAW.
# Every request must also carry the bridge token (see TOKEN_FILE_NAME), but the
# port stays off the network: binding every interface would expose it to the
# local network and to any network the machine is routable from.
#
# Running Live and the MCP server on different machines is the one legitimate
# reason to widen this; set ACA_LIVE_HOST to do so deliberately, and put it
# behind a trusted network or an explicit relay.
HOST = os.environ.get("ACA_LIVE_HOST") or os.environ.get("ABLETON_MCP_HOST") or "127.0.0.1"

# A command that never completes must not grow the buffer without bound.
# Generous enough for a large add_notes_to_clip payload.
MAX_REQUEST_BYTES = 16 * 1024 * 1024

# Bumped whenever the TCP command surface changes; the MCP server compares
# this to EXPECTED_REMOTE_SCRIPT_VERSION.
SCRIPT_VERSION = "1.14.0"
PROTOCOL_VERSION = 2

# Shared secret written by the installer next to this file (D17). Every request
# must carry it; without the file the script refuses all commands.
TOKEN_FILE_NAME = "bridge_token"


def _read_bridge_token():
    path = os.path.join(os.path.dirname(os.path.abspath(__file__)), TOKEN_FILE_NAME)
    try:
        with open(path, "r") as f:
            token = f.read().strip()
        return token or None
    except (IOError, OSError):
        return None

SCRIPT_CAPABILITIES = [
    "get_script_info",
    "get_session_info",
    "get_session_snapshot",
    "get_clip_notes",
    "get_arrangement_clips",
    "create_midi_track",
    "create_audio_track",
    "delete_clip",
]

# Extended surface: command -> (handler method, needs main thread, timeout s).
EXTENDED_COMMANDS = {
    # Scenes / Session View
    "get_scenes": ("_cmd_get_scenes", True, 10.0),
    "create_scene": ("_cmd_create_scene", True, 10.0),
    "delete_scene": ("_cmd_delete_scene", True, 10.0),
    "set_scene_properties": ("_cmd_set_scene_properties", True, 10.0),
    "fire_scene": ("_cmd_fire_scene", True, 10.0),
    "set_clip_properties": ("_cmd_set_clip_properties", True, 10.0),
    # Song, tracks, mixer
    "set_song_properties": ("_cmd_set_song_properties", True, 10.0),
    "create_return_track": ("_cmd_create_return_track", True, 10.0),
    "set_track_properties": ("_cmd_set_track_properties", True, 10.0),
    "get_track_devices": ("_cmd_get_track_devices", True, 10.0),
    "get_drum_pads": ("_cmd_get_drum_pads", True, 10.0),
    "create_clip_with_notes": ("_cmd_create_clip_with_notes", True, 15.0),
    # Browser and devices
    "search_browser": ("_cmd_search_browser", True, 25.0),
    "load_item_on_track": ("_cmd_load_item_on_track", True, 20.0),
    "set_device_parameters": ("_cmd_set_device_parameters", True, 10.0),
    "delete_device": ("_cmd_delete_device", True, 10.0),
    # Rollback support (D7) and read-only inspection (A10)
    "delete_track": ("_cmd_delete_track", True, 10.0),
    "delete_return_track": ("_cmd_delete_return_track", True, 10.0),
    "lom_get": ("_cmd_lom_get", True, 15.0),
    # Integration layer (session overview, duplication, note editing, native insert)
    "get_overview": ("_cmd_get_overview", True, 20.0),
    "duplicate_track": ("_cmd_duplicate_track", True, 15.0),
    "duplicate_clip_slot": ("_cmd_duplicate_clip_slot", True, 10.0),
    "replace_clip_notes": ("_cmd_replace_clip_notes", True, 15.0),
    "insert_native_device": ("_cmd_insert_native_device", True, 15.0),
    # Audition, clip automation, Arrangement placement (1.12; each probed with api_probe)
    "api_probe": ("_cmd_api_probe", True, 10.0),
    "fire_clip_slot": ("_cmd_fire_clip_slot", True, 10.0),
    "stop_audition": ("_cmd_stop_audition", True, 10.0),
    "set_clip_envelope": ("_cmd_set_clip_envelope", True, 20.0),
    "get_clip_envelope": ("_cmd_get_clip_envelope", True, 10.0),
    "clear_clip_envelope": ("_cmd_clear_clip_envelope", True, 10.0),
    "arrangement_place_clip": ("_cmd_arrangement_place_clip", True, 15.0),
    "arrangement_delete_clip": ("_cmd_arrangement_delete_clip", True, 10.0),
    # Arrangement locators: multi-tick, see _run_cue_jobs
    "create_locators": ("_cmd_create_locators", "deferred", 60.0),
    "delete_locators": ("_cmd_delete_locators", "deferred", 60.0),
}

SCRIPT_CAPABILITIES = SCRIPT_CAPABILITIES + sorted(EXTENDED_COMMANDS)

def create_instance(c_instance):
    """Create and return the control surface instance"""
    return AbletonCreativeAssistant(c_instance)

class AbletonCreativeAssistant(ControlSurface):
    """Ableton Creative Assistant Remote Script for Ableton Live"""
    
    def __init__(self, c_instance):
        """Initialize the control surface"""
        ControlSurface.__init__(self, c_instance)
        self.log_message(
            "Creative Assistant Remote Script initializing... (script v%s)"
            % SCRIPT_VERSION
        )
        self._bridge_token = _read_bridge_token()
        if not self._bridge_token:
            self.log_message("No bridge token found: all commands will be refused. "
                             "Run the installer (aca-install-remote-script).")
        
        # Socket server for communication
        self.server = None
        self.client_threads = []
        self.server_thread = None
        self.running = False
        
        # Cache the song reference for easier access
        self._song = self.song()

        # Start the socket server
        self.start_server()

        self.log_message("Creative Assistant initialized")
        
        # Show a message in Ableton
        self.show_message("Creative Assistant: Listening for commands on port " + str(DEFAULT_PORT))
    
    def disconnect(self):
        """Called when Ableton closes or the control surface is removed"""
        self.log_message("Creative Assistant disconnecting...")
        self.running = False

        # Stop the server
        if self.server:
            try:
                self.server.close()
            except:
                pass
        
        # Wait for the server thread to exit
        if self.server_thread and self.server_thread.is_alive():
            self.server_thread.join(1.0)
            
        # Clean up any client threads
        for client_thread in self.client_threads[:]:
            if client_thread.is_alive():
                # We don't join them as they might be stuck
                self.log_message("Client thread still alive during disconnect")
        
        ControlSurface.disconnect(self)
        self.log_message("Creative Assistant disconnected")
    
    def start_server(self):
        """Start the socket server in a separate thread"""
        try:
            self.server = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            self.server.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            self.server.bind((HOST, DEFAULT_PORT))
            self.server.listen(5)  # Allow up to 5 pending connections
            
            self.running = True
            self.server_thread = threading.Thread(target=self._server_thread)
            self.server_thread.daemon = True
            self.server_thread.start()
            
            self.log_message("Server started on port " + str(DEFAULT_PORT))
        except Exception as e:
            self.log_message("Error starting server: " + str(e))
            self.show_message("Creative Assistant: Error starting server - " + str(e))
    
    def _server_thread(self):
        """Server thread implementation - handles client connections"""
        try:
            self.log_message("Server thread started")
            # Set a timeout to allow regular checking of running flag
            self.server.settimeout(1.0)
            
            while self.running:
                try:
                    # Accept connections with timeout
                    client, address = self.server.accept()
                    self.log_message("Connection accepted from " + str(address))
                    self.show_message("Creative Assistant: Client connected")
                    
                    # Handle client in a separate thread
                    client_thread = threading.Thread(
                        target=self._handle_client,
                        args=(client,)
                    )
                    client_thread.daemon = True
                    client_thread.start()
                    
                    # Keep track of client threads
                    self.client_threads.append(client_thread)
                    
                    # Clean up finished client threads
                    self.client_threads = [t for t in self.client_threads if t.is_alive()]
                    
                except socket.timeout:
                    # No connection yet, just continue
                    continue
                except Exception as e:
                    if self.running:  # Only log if still running
                        self.log_message("Server accept error: " + str(e))
                    time.sleep(0.5)
            
            self.log_message("Server thread stopped")
        except Exception as e:
            self.log_message("Server thread error: " + str(e))
    
    def _handle_client(self, client):
        """Handle communication with a connected client"""
        self.log_message("Client handler started")
        client.settimeout(None)  # No timeout for client socket
        # Accumulate raw bytes, never per-chunk text. A multi-byte UTF-8
        # character (an accented clip name, an emoji) can straddle two recv()
        # boundaries; decoding each chunk on its own raises there, and the old
        # code answered that with an error frame pushed into a stream the
        # client was still reading a real response from — desynchronising the
        # connection for good.
        buffer = b''

        try:
            while self.running:
                try:
                    # Receive data
                    data = client.recv(8192)

                    if not data:
                        # Client disconnected
                        self.log_message("Client disconnected")
                        break

                    buffer += data

                    if len(buffer) > MAX_REQUEST_BYTES:
                        buffer = b''
                        raise ValueError(
                            "Request exceeded %d bytes without a complete JSON command"
                            % MAX_REQUEST_BYTES)

                    try:
                        # Only a fully received command decodes and parses.
                        # Either error means "not all here yet", so wait.
                        command = json.loads(buffer.decode('utf-8'))
                    except (ValueError, UnicodeDecodeError):
                        continue

                    buffer = b''  # Clear buffer after successful parse

                    self.log_message("Received command: " + str(command.get("type", "unknown")))

                    # Process the command and get response
                    response = self._process_command(command)

                    # Send the response with explicit encoding
                    client.sendall(json.dumps(response).encode('utf-8'))

                except Exception as e:
                    self.log_message("Error handling client data: " + str(e))
                    self.log_message(traceback.format_exc())

                    # Every error that reaches here leaves the request/response
                    # stream in an unknown state, so report it and close rather
                    # than carry on out of step with the client.
                    error_response = {
                        "status": "error",
                        "message": str(e)
                    }
                    try:
                        client.sendall(json.dumps(error_response).encode('utf-8'))
                    except Exception:
                        pass
                    break
        except Exception as e:
            self.log_message("Error in client handler: " + str(e))
        finally:
            try:
                client.close()
            except:
                pass
            self.log_message("Client handler stopped")
    
    def _token_ok(self, supplied):
        expected = getattr(self, "_bridge_token", None)
        if not expected or not isinstance(supplied, str):
            return False
        return hmac.compare_digest(supplied.encode("utf-8"), expected.encode("utf-8"))

    def _process_command(self, command):
        """Process a command from the client and return a response"""
        command_type = command.get("type", "")
        params = command.get("params", {})
        if not self._token_ok(command.get("token")):
            self.log_message("Refused '%s': missing or wrong bridge token" % command_type)
            return {
                "status": "error",
                "code": "bridge.auth_failed",
                "message": ("Bridge token missing or wrong. Re-run aca-install-remote-script "
                            "and restart Live."),
            }
        
        # Initialize response
        response = {
            "status": "success",
            "result": {}
        }
        
        try:
            # Route the command to the appropriate handler
            if command_type == "get_script_info":
                response["result"] = self._get_script_info()
            elif command_type == "get_session_info":
                response["result"] = self._get_session_info()
            # Commands that modify Live's state run on the main thread
            elif command_type in ("create_midi_track", "create_audio_track", "delete_clip"):
                response_queue = queue.Queue()

                def main_thread_task():
                    try:
                        if command_type == "create_midi_track":
                            result = self._create_midi_track(params.get("index", -1))
                        elif command_type == "create_audio_track":
                            result = self._create_audio_track(params.get("index", -1))
                        else:
                            result = self._delete_clip(params.get("track_index", 0), params.get("clip_index", 0))
                        response_queue.put({"status": "success", "result": result})
                    except Exception as e:
                        self.log_message("Error in main thread task: " + str(e))
                        self.log_message(traceback.format_exc())
                        response_queue.put({"status": "error", "message": str(e)})

                try:
                    self.schedule_message(0, main_thread_task)
                except AssertionError:
                    main_thread_task()
                try:
                    task_response = response_queue.get(timeout=10.0)
                    if task_response.get("status") == "error":
                        response["status"] = "error"
                        response["message"] = task_response.get("message", "Unknown error")
                    else:
                        response["result"] = task_response.get("result", {})
                except queue.Empty:
                    response["status"] = "error"
                    response["message"] = "Timeout waiting for operation to complete"
            # Read-only commands
            elif command_type == "get_arrangement_clips":
                response["result"] = self._get_arrangement_clips(params.get("track_index", 0))
            elif command_type == "get_clip_notes":
                response["result"] = self._get_clip_notes(params.get("track_index", 0), params.get("clip_index", 0))
            elif command_type == "get_session_snapshot":
                response["result"] = self._get_session_snapshot(
                    include_notes=params.get("include_notes", True),
                    include_params=params.get("include_params", True),
                )
            elif command_type in EXTENDED_COMMANDS:
                response = self._run_extended_command(command_type, params)
            else:
                response["status"] = "error"
                response["message"] = "Unknown command: " + command_type
        except Exception as e:
            self.log_message("Error processing command: " + str(e))
            self.log_message(traceback.format_exc())
            response["status"] = "error"
            response["message"] = str(e)
        
        return response
    
    # Command implementations

    def _get_script_info(self):
        """Handshake payload for MCP server version / capability checks."""
        return {
            "name": "AbletonCreativeAssistant",
            "script_version": SCRIPT_VERSION,
            "protocol_version": PROTOCOL_VERSION,
            "port": DEFAULT_PORT,
            "capabilities": list(SCRIPT_CAPABILITIES),
            "snapshot_schema": "ableton_mcp_snapshot_v2",
            "live_version": self._live_version(),
            "python_version": "%d.%d.%d" % tuple(sys.version_info[:3]),
            "platform": sys.platform,
        }

    def _live_version(self):
        try:
            app = self.application()
            return "%d.%d.%d" % (app.get_major_version(), app.get_minor_version(), app.get_bugfix_version())
        except Exception:
            return None
    
    def _safe_song_property(self, attr, cast, default):
        """Read self._song.<attr> with cast, returning default on common failures.
        Catches only narrow exceptions so genuine bugs still surface."""
        try:
            return cast(getattr(self._song, attr))
        except (AttributeError, TypeError, ValueError):
            return default

    def _get_session_info(self):
        """Get information about the current session"""
        try:
            result = {
                "tempo": self._song.tempo,
                "signature_numerator": self._song.signature_numerator,
                "signature_denominator": self._song.signature_denominator,
                "track_count": len(self._song.tracks),
                "return_track_count": len(self._song.return_tracks),
                "master_track": {
                    "name": "Master",
                    "volume": self._song.master_track.mixer_device.volume.value,
                    "panning": self._song.master_track.mixer_device.panning.value
                },
                # Read via _safe_song_property so an attribute missing on a
                # given Live version falls back to its default.
                "is_playing":        self._safe_song_property("is_playing",        bool,  False),
                "current_song_time": self._safe_song_property("current_song_time", float, 0.0),
                "song_length":       self._safe_song_property("song_length",       float, 0.0),
                "loop":              self._safe_song_property("loop",              bool,  False),
                "loop_start":        self._safe_song_property("loop_start",        float, 0.0),
                "loop_length":       self._safe_song_property("loop_length",       float, 0.0),
            }
            return result
        except Exception as e:
            self.log_message("Error getting session info: " + str(e))
            raise
    
    def _safe_arm(self, track):
        """Read track.arm, returning False for tracks that have no arm state.

        Live raises RuntimeError("Master and Return Tracks have no 'Arm'
        state!") for group tracks as well as return and main tracks. A
        `getattr(track, "arm", False)` does not guard this: the attribute
        exists, so getattr's default never applies -- reading it is what
        throws, and the error is a RuntimeError rather than an AttributeError.

        Check can_be_armed first so the common path does not rely on raising,
        and keep a narrow catch for Live versions that do not expose that
        property on every track type.
        """
        try:
            if not getattr(track, "can_be_armed", False):
                return False
            return bool(track.arm)
        except (AttributeError, RuntimeError):
            return False

    def _create_midi_track(self, index):
        """Create a new MIDI track at the specified index"""
        try:
            # Create the track
            self._song.create_midi_track(index)
            
            # Get the new track
            new_track_index = len(self._song.tracks) - 1 if index == -1 else index
            new_track = self._song.tracks[new_track_index]
            
            result = {
                "index": new_track_index,
                "name": new_track.name
            }
            return result
        except Exception as e:
            self.log_message("Error creating MIDI track: " + str(e))
            raise

    def _create_audio_track(self, index):
        """Create a new audio track at the specified index"""
        try:
            # Create the track
            self._song.create_audio_track(index)

            # Get the new track
            new_track_index = len(self._song.tracks) - 1 if index == -1 else index
            new_track = self._song.tracks[new_track_index]

            result = {
                "index": new_track_index,
                "name": new_track.name
            }
            return result
        except Exception as e:
            self.log_message("Error creating audio track: " + str(e))
            raise


    def _delete_clip(self, track_index, clip_index):
        """Delete the clip in the given clip slot, freeing the slot for reuse."""
        try:
            if track_index < 0 or track_index >= len(self._song.tracks):
                raise IndexError("Track index out of range")

            track = self._song.tracks[track_index]

            if clip_index < 0 or clip_index >= len(track.clip_slots):
                raise IndexError("Clip index out of range")

            clip_slot = track.clip_slots[clip_index]

            if not clip_slot.has_clip:
                return {"deleted": False, "reason": "Clip slot was already empty"}

            clip_slot.delete_clip()

            return {"deleted": True}
        except Exception as e:
            self.log_message("Error deleting clip: " + str(e))
            raise


    def _get_arrangement_clips(self, track_index):
        """Return all clips placed in the Arrangement timeline for a track.

        Each clip dict contains:
          name, start_time, end_time, length, color,
          is_midi_clip, is_audio_clip, is_playing
        """
        try:
            if track_index < 0 or track_index >= len(self._song.tracks):
                raise IndexError("Track index out of range")

            track = self._song.tracks[track_index]
            clips = []

            # track.arrangement_clips is available in Live 11 / 12
            for clip in track.arrangement_clips:
                clips.append({
                    "name": clip.name,
                    "start_time": clip.start_time,
                    "end_time": clip.end_time,
                    "length": clip.length,
                    "color": clip.color,
                    "is_midi_clip": clip.is_midi_clip,
                    "is_audio_clip": clip.is_audio_clip,
                    "is_playing": clip.is_playing
                })

            return {
                "track_index": track_index,
                "track_name": track.name,
                "clip_count": len(clips),
                "clips": clips
            }
        except Exception as e:
            self.log_message("Error getting arrangement clips: " + str(e))
            raise


    _URI_ROOT_HINTS = (
        ('plugins',       ('vst:', 'vst3:', 'au:', 'query:plugins', 'plugin#')),
        ('max_for_live',  ('max for live', 'maxforlive', 'm4l', 'query:max')),
        ('user_library',  ('user library', 'userlibrary', 'query:user library', 'query:user-library')),
        ('packs',         ('query:packs', '/packs/')),
        ('samples',       ('query:samples', 'sample:', '/samples/')),
        ('drums',         ('query:drums', '/drums/')),
        ('instruments',   ('query:instruments', '/instruments/')),
        ('sounds',        ('query:sounds', '/sounds/')),
        ('audio_effects', ('query:audio effects', 'audioeffects', '/audio_effects/')),
        ('midi_effects',  ('query:midi effects', 'midieffects', '/midi_effects/')),
    )

    def _order_roots_by_uri(self, roots, uri):
        """Reorder ``roots`` so the URI's likely root is walked first."""
        if not isinstance(uri, (bytes, str)) or not uri:
            return roots
        lowered = uri.lower()
        for attr, markers in self._URI_ROOT_HINTS:
            if any(m in lowered for m in markers):
                head = [(a, r) for (a, r) in roots if a == attr]
                tail = [(a, r) for (a, r) in roots if a != attr]
                return head + tail
        return roots

    def _find_browser_item_by_uri(self, browser_or_item, uri, max_depth=10, current_depth=0):
        """Find a browser item by its URI.

        Top-level lookups are memoised on ``self._uri_cache`` so repeated
        loads of the same URI don't re-walk the entire browser tree.
        """
        if current_depth == 0:
            cache = getattr(self, '_uri_cache', None)
            if cache is None:
                self._uri_cache = cache = {}
            if uri in cache:
                return cache[uri]
            result = self._walk_browser_for_uri(browser_or_item, uri, max_depth, 0)
            if result is not None:
                cache[uri] = result
            return result
        return self._walk_browser_for_uri(browser_or_item, uri, max_depth, current_depth)

    def _walk_browser_for_uri(self, browser_or_item, uri, max_depth, current_depth):
        """Recursive walk used by :py:meth:`_find_browser_item_by_uri`."""
        try:
            # Check if this is the item we're looking for
            if hasattr(browser_or_item, 'uri') and browser_or_item.uri == uri:
                return browser_or_item

            # Stop recursion if we've reached max depth
            if current_depth >= max_depth:
                return None

            # Check if this is a browser with root categories
            if hasattr(browser_or_item, 'instruments'):
                roots = [
                    ('instruments', browser_or_item.instruments),
                    ('sounds', browser_or_item.sounds),
                    ('drums', browser_or_item.drums),
                    ('audio_effects', browser_or_item.audio_effects),
                    ('midi_effects', browser_or_item.midi_effects),
                ]
                for extra_attr in ('plugins', 'max_for_live', 'user_library', 'packs', 'samples'):
                    if hasattr(browser_or_item, extra_attr):
                        try:
                            roots.append((extra_attr, getattr(browser_or_item, extra_attr)))
                        except (AttributeError, RuntimeError) as e:
                            self.log_message("Could not access browser.{0}: {1}".format(extra_attr, str(e)))

                for _attr, category in self._order_roots_by_uri(roots, uri):
                    item = self._find_browser_item_by_uri(category, uri, max_depth, current_depth + 1)
                    if item:
                        return item

                return None

            # Check if this item has children
            if hasattr(browser_or_item, 'children') and browser_or_item.children:
                for child in browser_or_item.children:
                    item = self._find_browser_item_by_uri(child, uri, max_depth, current_depth + 1)
                    if item:
                        return item

            return None
        except Exception as e:
            self.log_message("Error finding browser item by URI: {0}".format(str(e)))
            return None
    
    # Helper methods

    def _get_device_type(self, device):
        """Get the type of a device"""
        try:
            if device.can_have_drum_pads:
                return "drum_machine"
            live_type = getattr(device, "type", None)
            try:
                live_type = int(live_type)
            except (TypeError, ValueError):
                live_type = None
            if device.can_have_chains:
                return {1: "instrument_rack", 2: "audio_effect_rack", 4: "midi_effect_rack"}.get(live_type, "rack")
            if live_type == 1:
                return "instrument"
            if live_type == 2:
                return "audio_effect"
            if live_type == 4:
                return "midi_effect"
            # Fallback for Live versions without Device.type
            if "instrument" in device.class_display_name.lower():
                return "instrument"
            elif "audio_effect" in device.class_name.lower():
                return "audio_effect"
            elif "midi_effect" in device.class_name.lower():
                return "midi_effect"
            else:
                return "unknown"
        except:
            return "unknown"

    def _safe_attr(self, obj, attr, cast=None, default=None):
        try:
            val = getattr(obj, attr)
            if callable(val):
                return default
            if cast is not None:
                return cast(val)
            return val
        except Exception:
            return default

    def _notes_from_clip(self, clip):
        """Extract MIDI notes from a clip (incl. MPE/expression when available)."""
        notes = []
        if not clip or not getattr(clip, "is_midi_clip", False):
            return notes

        if hasattr(clip, "get_notes_extended"):
            try:
                raw = clip.get_notes_extended(0, 128, 0.0, float(clip.length) + 1.0)
                for n in raw:
                    entry = {
                        "pitch": int(getattr(n, "pitch", 0)),
                        "start_time": float(getattr(n, "start_time", 0.0)),
                        "duration": float(getattr(n, "duration", 0.0)),
                        "velocity": float(getattr(n, "velocity", 0)),
                        "mute": bool(getattr(n, "mute", False)),
                    }
                    for opt, caster in [
                        ("probability", float),
                        ("velocity_deviation", float),
                        ("release_velocity", float),
                        ("note_id", int),
                    ]:
                        if hasattr(n, opt):
                            try:
                                entry[opt] = caster(getattr(n, opt))
                            except Exception:
                                pass
                    for opt in ("pitch_bend_range", "pressure", "timbre", "slide"):
                        if hasattr(n, opt):
                            try:
                                entry[opt] = float(getattr(n, opt))
                            except Exception:
                                pass
                    notes.append(entry)
                return notes
            except Exception as e:
                self.log_message("get_notes_extended failed, falling back: " + str(e))

        if hasattr(clip, "get_notes"):
            try:
                raw = clip.get_notes(0.0, 0, float(clip.length) + 1.0, 128)
                for n in raw:
                    notes.append({
                        "pitch": int(n[0]),
                        "start_time": float(n[1]),
                        "duration": float(n[2]),
                        "velocity": float(n[3]),
                        "mute": bool(n[4]) if len(n) > 4 else False,
                    })
            except Exception as e:
                self.log_message("get_notes failed: " + str(e))
        return notes

    def _warp_markers_from_clip(self, clip):
        markers = []
        try:
            raw = getattr(clip, "warp_markers", None)
            if not raw:
                return markers
            for m in raw:
                markers.append({
                    "beat_time": float(getattr(m, "beat_time", getattr(m, "time", 0.0))),
                    "sample_time": float(
                        getattr(m, "sample_time", getattr(m, "time", 0.0))
                    ),
                })
        except Exception as e:
            self.log_message("warp_markers read failed: " + str(e))
        return markers

    def _automated_params_for_device(self, device):
        automated = []
        try:
            for param in device.parameters:
                is_auto = False
                try:
                    if hasattr(param, "automation_state"):
                        is_auto = int(param.automation_state) != 0
                    elif hasattr(param, "is_automated"):
                        is_auto = bool(param.is_automated)
                except Exception:
                    continue
                if is_auto:
                    automated.append(param.name)
        except Exception:
            pass
        return automated

    # Racks nest, and a pathological project could nest deeply. Cap the walk so
    # a snapshot can never blow the stack or the payload size.
    _MAX_CHAIN_DEPTH = 4

    def _serialize_device(self, device, device_index, include_params=True, depth=0):
        info = {
            "index": device_index,
            "name": device.name,
            "class_name": device.class_name,
            "type": self._get_device_type(device),
        }
        automated = self._automated_params_for_device(device)
        if automated:
            info["automated_parameters"] = automated
            info["automation_enabled"] = True
        else:
            info["automation_enabled"] = False

        if include_params:
            params = []
            try:
                for p_index, param in enumerate(device.parameters):
                    try:
                        entry = {
                            "index": p_index,
                            "name": param.name,
                            "value": float(param.value),
                            "min": float(param.min),
                            "max": float(param.max),
                            "is_enabled": bool(getattr(param, "is_enabled", True)),
                            "is_quantized": bool(getattr(param, "is_quantized", False)),
                        }
                        if hasattr(param, "value_string"):
                            entry["value_string"] = str(param.value_string)
                        if hasattr(param, "automation_state"):
                            try:
                                entry["automation_state"] = int(param.automation_state)
                            except Exception:
                                pass
                        params.append(entry)
                    except Exception:
                        continue
            except Exception as e:
                self.log_message("Error reading device parameters: " + str(e))
            info["parameters"] = params

        # Devices inside a rack carry the actual sound design — a drum rack's
        # nested Operator, an instrument rack's filter. Without this walk a rack
        # contributes only its 8 macros and the timbral state is invisible.
        if getattr(device, "can_have_chains", False):
            if depth >= self._MAX_CHAIN_DEPTH:
                info["chains_truncated"] = True
            else:
                info["chains"] = self._serialize_chains(
                    device, include_params=include_params, depth=depth
                )
        return info

    def _serialize_chains(self, rack, include_params=True, depth=0):
        chains = []
        try:
            chain_lists = [("chains", getattr(rack, "chains", []))]
            returns = getattr(rack, "return_chains", None)
            if returns:
                chain_lists.append(("return_chains", returns))

            for kind, chain_list in chain_lists:
                for chain_index, chain in enumerate(chain_list):
                    entry = {
                        "index": chain_index,
                        "kind": kind,
                        "chain_name": self._safe_attr(chain, "name", str, ""),
                        "mute": bool(self._safe_attr(chain, "mute", bool, False)),
                        "solo": bool(self._safe_attr(chain, "solo", bool, False)),
                    }
                    try:
                        mixer = chain.mixer_device
                        entry["volume"] = float(mixer.volume.value)
                        entry["panning"] = float(mixer.panning.value)
                    except Exception:
                        pass

                    # Drum racks expose the pad's note, which is what ties a
                    # nested device back to the kick/snare/hat it voices.
                    note = self._safe_attr(chain, "out_note", int, None)
                    if note is not None:
                        entry["out_note"] = note

                    nested = []
                    try:
                        for d_i, dev in enumerate(chain.devices):
                            nested.append(
                                self._serialize_device(
                                    dev,
                                    d_i,
                                    include_params=include_params,
                                    depth=depth + 1,
                                )
                            )
                    except Exception as e:
                        self.log_message("Error reading chain devices: " + str(e))
                    entry["devices"] = nested
                    chains.append(entry)
        except Exception as e:
            self.log_message("Error serializing rack chains: " + str(e))
        return chains

    def _serialize_clip_common(self, clip):
        info = {
            "looping": bool(self._safe_attr(clip, "looping", bool, False)),
            "loop_start": self._safe_attr(clip, "loop_start", float, None),
            "loop_end": self._safe_attr(clip, "loop_end", float, None),
            "warping": bool(self._safe_attr(clip, "warping", bool, False)),
            "warp_mode": self._safe_attr(clip, "warp_mode", int, None),
            "gain": self._safe_attr(clip, "gain", float, None),
            "pitch_coarse": self._safe_attr(clip, "pitch_coarse", int, None),
            "pitch_fine": self._safe_attr(clip, "pitch_fine", int, None),
            "launch_mode": self._safe_attr(clip, "launch_mode", int, None),
            "muted": self._safe_attr(clip, "muted", bool, None),
        }
        for attr in ("file_path", "file_path_relative"):
            path = self._safe_attr(clip, attr, str, None)
            if path:
                info["file_path"] = path
                break
        markers = self._warp_markers_from_clip(clip)
        if markers:
            info["warp_markers"] = markers
            info["warp_marker_count"] = len(markers)
        return dict((k, v) for k, v in info.items() if v is not None)

    def _serialize_session_clip(self, clip, include_notes=True):
        info = {
            "name": clip.name,
            "length": float(clip.length),
            "is_playing": bool(clip.is_playing),
            "is_recording": bool(getattr(clip, "is_recording", False)),
            "is_midi_clip": bool(getattr(clip, "is_midi_clip", False)),
            "is_audio_clip": bool(getattr(clip, "is_audio_clip", False)),
            "color": int(getattr(clip, "color", 0)),
        }
        info.update(self._serialize_clip_common(clip))
        if include_notes and info["is_midi_clip"]:
            info["notes"] = self._notes_from_clip(clip)
            info["note_count"] = len(info["notes"])
        return info

    def _serialize_arrangement_clip(self, clip, include_notes=True):
        info = {
            "name": clip.name,
            "start_time": float(clip.start_time),
            "end_time": float(clip.end_time),
            "length": float(clip.length),
            "color": int(getattr(clip, "color", 0)),
            "is_midi_clip": bool(getattr(clip, "is_midi_clip", False)),
            "is_audio_clip": bool(getattr(clip, "is_audio_clip", False)),
            "is_playing": bool(getattr(clip, "is_playing", False)),
        }
        info.update(self._serialize_clip_common(clip))
        if include_notes and info["is_midi_clip"]:
            info["notes"] = self._notes_from_clip(clip)
            info["note_count"] = len(info["notes"])
        return info

    def _serialize_sends(self, track):
        sends = []
        try:
            for i, send in enumerate(track.mixer_device.sends):
                sends.append({
                    "index": i,
                    "value": float(send.value),
                    "name": str(getattr(send, "name", "Send %d" % i)),
                })
        except Exception:
            pass
        return sends

    def _serialize_scenes(self):
        scenes = []
        try:
            for i, scene in enumerate(self._song.scenes):
                scenes.append({
                    "index": i,
                    "name": str(scene.name),
                    "tempo": self._safe_attr(scene, "tempo", float, None),
                    "is_triggered": bool(self._safe_attr(scene, "is_triggered", bool, False)),
                })
        except Exception as e:
            self.log_message("scenes serialize failed: " + str(e))
        return scenes

    def _serialize_cue_points(self):
        cues = []
        try:
            for cue in self._song.cue_points:
                cues.append({
                    "name": str(getattr(cue, "name", "")),
                    "time": float(getattr(cue, "time", 0.0)),
                })
        except Exception as e:
            self.log_message("cue_points serialize failed: " + str(e))
        return cues

    def _serialize_return_tracks(self, include_params=True):
        returns = []
        try:
            for i, track in enumerate(self._song.return_tracks):
                devices = []
                for d_i, device in enumerate(track.devices):
                    devices.append(
                        self._serialize_device(device, d_i, include_params=include_params)
                    )
                returns.append({
                    "index": i,
                    "name": track.name,
                    "mute": bool(track.mute),
                    "solo": bool(track.solo),
                    "volume": float(track.mixer_device.volume.value),
                    "panning": float(track.mixer_device.panning.value),
                    "devices": devices,
                })
        except Exception as e:
            self.log_message("return_tracks serialize failed: " + str(e))
        return returns

    def _serialize_master_track(self, include_params=True):
        """Master chain — the bus compressor/limiter that shapes the final sound."""
        try:
            track = self._song.master_track
            devices = []
            for d_i, device in enumerate(track.devices):
                devices.append(
                    self._serialize_device(device, d_i, include_params=include_params)
                )
            return {
                "volume": float(track.mixer_device.volume.value),
                "panning": float(track.mixer_device.panning.value),
                "devices": devices,
            }
        except Exception as e:
            self.log_message("master_track serialize failed: " + str(e))
            return None

    def _get_clip_notes(self, track_index, clip_index):
        try:
            if track_index < 0 or track_index >= len(self._song.tracks):
                raise IndexError("Track index out of range")
            track = self._song.tracks[track_index]
            if clip_index < 0 or clip_index >= len(track.clip_slots):
                raise IndexError("Clip index out of range")
            slot = track.clip_slots[clip_index]
            if not slot.has_clip:
                raise Exception("No clip in slot")
            clip = slot.clip
            if not getattr(clip, "is_midi_clip", False):
                raise Exception("Clip is not a MIDI clip")
            notes = self._notes_from_clip(clip)
            return {
                "track_index": track_index,
                "clip_index": clip_index,
                "clip_name": clip.name,
                "length": float(clip.length),
                "note_count": len(notes),
                "notes": notes,
            }
        except Exception as e:
            self.log_message("Error getting clip notes: " + str(e))
            raise

    def _get_session_snapshot(self, include_notes=True, include_params=True):
        """Full v2 project state dump."""
        try:
            session = self._get_session_info()
            tracks = []
            for track_index, track in enumerate(self._song.tracks):
                clip_slots = []
                for slot_index, slot in enumerate(track.clip_slots):
                    clip_info = None
                    if slot.has_clip:
                        clip_info = self._serialize_session_clip(
                            slot.clip, include_notes=include_notes
                        )
                    clip_slots.append({
                        "index": slot_index,
                        "has_clip": bool(slot.has_clip),
                        "clip": clip_info,
                    })

                devices = []
                for device_index, device in enumerate(track.devices):
                    devices.append(
                        self._serialize_device(
                            device, device_index, include_params=include_params
                        )
                    )

                arrangement_clips = []
                try:
                    for clip in track.arrangement_clips:
                        arrangement_clips.append(
                            self._serialize_arrangement_clip(
                                clip, include_notes=include_notes
                            )
                        )
                except Exception as e:
                    self.log_message(
                        "arrangement_clips unavailable on track %d: %s"
                        % (track_index, str(e))
                    )

                tracks.append({
                    "index": track_index,
                    "name": track.name,
                    "is_audio_track": bool(track.has_audio_input),
                    "is_midi_track": bool(track.has_midi_input),
                    "mute": bool(track.mute),
                    "solo": bool(track.solo),
                    "arm": self._safe_arm(track),
                    "volume": float(track.mixer_device.volume.value),
                    "panning": float(track.mixer_device.panning.value),
                    "sends": self._serialize_sends(track),
                    "clip_slots": clip_slots,
                    "devices": devices,
                    "arrangement_clips": arrangement_clips,
                })

            return {
                "schema": "ableton_mcp_snapshot_v2",
                "session": session,
                "tracks": tracks,
                "scenes": self._serialize_scenes(),
                "return_tracks": self._serialize_return_tracks(
                    include_params=include_params
                ),
                "master_track": self._serialize_master_track(
                    include_params=include_params
                ),
                "cue_points": self._serialize_cue_points(),
                "include_notes": bool(include_notes),
                "include_params": bool(include_params),
            }
        except Exception as e:
            self.log_message("Error getting session snapshot: " + str(e))
            raise

    def _run_extended_command(self, command_type, params):
        """Dispatch one EXTENDED_COMMANDS entry, on Live's main thread if needed."""
        method_name, main_thread, timeout = EXTENDED_COMMANDS[command_type]
        handler = getattr(self, method_name)
        if not main_thread:
            return {"status": "success", "result": handler(params or {})}

        response_queue = queue.Queue()

        if main_thread == "deferred":
            # The handler spreads its work over several ticks (e.g. it must let
            # the playhead move before acting) and calls finish() when done.
            def start():
                try:
                    handler(params or {}, response_queue.put)
                except Exception as e:
                    self.log_message("Error in %s: %s" % (command_type, str(e)))
                    response_queue.put({"status": "error", "message": str(e)})
            try:
                self.schedule_message(0, start)
            except AssertionError:
                start()
            try:
                return response_queue.get(timeout=timeout)
            except queue.Empty:
                return {"status": "error", "message": "Timeout waiting for operation to complete"}

        def main_thread_task():
            try:
                response_queue.put({"status": "success", "result": handler(params or {})})
            except Exception as e:
                self.log_message("Error in %s: %s" % (command_type, str(e)))
                self.log_message(traceback.format_exc())
                response_queue.put({"status": "error", "message": str(e)})

        try:
            self.schedule_message(0, main_thread_task)
        except AssertionError:
            main_thread_task()

        try:
            return response_queue.get(timeout=timeout)
        except queue.Empty:
            return {"status": "error", "message": "Timeout waiting for operation to complete"}

    # ── shared helpers ────────────────────────────────────────────────────

    def _scene_at(self, index):
        scenes = self._song.scenes
        if index is None or index < 0 or index >= len(scenes):
            raise IndexError("Scene index out of range (0-%d)" % (len(scenes) - 1))
        return scenes[index]

    def _resolve_track(self, params):
        """Resolve {track_kind: track|return|master, track_index} to a Track."""
        kind = str(params.get("track_kind", "track") or "track").lower()
        if kind == "master":
            return self._song.master_track
        index = int(params.get("track_index", 0))
        if kind == "return":
            tracks = self._song.return_tracks
        elif kind == "track":
            tracks = self._song.tracks
        else:
            raise ValueError("Unknown track_kind '%s' (use track, return or master)" % kind)
        if index < 0 or index >= len(tracks):
            raise IndexError("%s index %d out of range" % (kind, index))
        return tracks[index]

    def _scene_has_clips(self, scene_index):
        for track in self._song.tracks:
            try:
                if track.clip_slots[scene_index].has_clip:
                    return True
            except Exception:
                continue
        return False

    def _scene_info(self, index, scene):
        info = {
            "index": index,
            "name": str(scene.name),
            "has_clips": self._scene_has_clips(index),
            "is_triggered": bool(self._safe_attr(scene, "is_triggered", bool, False)),
            "color_index": self._safe_attr(scene, "color_index", int, None),
        }
        tempo = self._safe_attr(scene, "tempo", float, None)
        tempo_enabled = self._safe_attr(scene, "tempo_enabled", bool, None)
        if tempo_enabled is None:
            # Pre-Live-12: a disabled scene tempo reads back as -1.
            tempo_enabled = tempo is not None and tempo > 0
        info["tempo"] = tempo if tempo_enabled else None
        return info

    # ── scenes ────────────────────────────────────────────────────────────

    def _cmd_get_scenes(self, params):
        scenes = [self._scene_info(i, s) for i, s in enumerate(self._song.scenes)]
        return {"scene_count": len(scenes), "scenes": scenes}

    def _apply_scene_properties(self, scene, params):
        if params.get("name") is not None:
            scene.name = str(params["name"])
        if params.get("color_index") is not None:
            scene.color_index = int(params["color_index"])
        if "tempo" in params:
            tempo = params.get("tempo")
            if tempo is None or float(tempo) <= 0:
                if hasattr(scene, "tempo_enabled"):
                    scene.tempo_enabled = False
                else:
                    scene.tempo = -1.0
            else:
                scene.tempo = float(tempo)
                if hasattr(scene, "tempo_enabled"):
                    scene.tempo_enabled = True

    def _cmd_create_scene(self, params):
        index = int(params.get("index", -1))
        self._song.create_scene(index)
        new_index = len(self._song.scenes) - 1 if index == -1 else index
        scene = self._song.scenes[new_index]
        self._apply_scene_properties(scene, params)
        return self._scene_info(new_index, scene)

    def _cmd_delete_scene(self, params):
        index = int(params.get("index", 0))
        self._scene_at(index)
        if len(self._song.scenes) <= 1:
            raise ValueError("Live sets need at least one scene")
        name = str(self._song.scenes[index].name)
        self._song.delete_scene(index)
        return {"deleted_index": index, "name": name, "scene_count": len(self._song.scenes)}

    def _cmd_set_scene_properties(self, params):
        index = int(params.get("index", 0))
        scene = self._scene_at(index)
        self._apply_scene_properties(scene, params)
        return self._scene_info(index, scene)

    def _cmd_fire_scene(self, params):
        index = int(params.get("index", 0))
        scene = self._scene_at(index)
        scene.fire()
        return {"fired": index, "name": str(scene.name)}

    def _cmd_set_clip_properties(self, params):
        """Launch / loop settings for a session clip (useful per scene)."""
        track = self._resolve_track({"track_index": params.get("track_index", 0)})
        clip_index = int(params.get("clip_index", 0))
        if clip_index < 0 or clip_index >= len(track.clip_slots):
            raise IndexError("Clip index out of range")
        slot = track.clip_slots[clip_index]
        if not slot.has_clip:
            raise Exception("No clip in slot")
        clip = slot.clip
        for key, attr, cast in (
            ("name", "name", str),
            ("color_index", "color_index", int),
            ("looping", "looping", bool),
            ("loop_start", "loop_start", float),
            ("loop_end", "loop_end", float),
            ("launch_mode", "launch_mode", int),
            ("launch_quantization", "launch_quantization", int),
            ("legato", "legato", bool),
            ("muted", "muted", bool),
            ("velocity_amount", "velocity_amount", float),
        ):
            if params.get(key) is not None:
                setattr(clip, attr, cast(params[key]))
        return {
            "track_index": int(params.get("track_index", 0)),
            "clip_index": clip_index,
            "name": str(clip.name),
            "looping": bool(self._safe_attr(clip, "looping", bool, False)),
            "loop_start": self._safe_attr(clip, "loop_start", float, None),
            "loop_end": self._safe_attr(clip, "loop_end", float, None),
            "launch_mode": self._safe_attr(clip, "launch_mode", int, None),
            "muted": self._safe_attr(clip, "muted", bool, None),
        }

    # ── locators (arrangement cue points) ─────────────────────────────────
    # Live only offers set_or_delete_cue(), which toggles a cue at the
    # playhead, and the playhead moves on the next tick after
    # current_song_time is set. So each cue takes a few ticks: move, toggle,
    # then name. Playback is stopped first because a moving playhead would
    # put cues in the wrong place.

    _CUE_TOLERANCE = 1e-3
    _CUE_MAX_WAIT_TICKS = 10

    def _cue_at(self, time_val):
        for cue in self._song.cue_points:
            if abs(float(cue.time) - time_val) < self._CUE_TOLERANCE:
                return cue
        return None

    def _run_cue_jobs(self, jobs, finish, describe):
        """jobs: [{"time": t, "action": "create"|"delete", "name": str}]"""
        song = self._song
        stopped = False
        if song.is_playing:
            song.stop_playing()
            stopped = True
        original_time = float(song.current_song_time)
        done, errors = [], []
        state = {"i": 0, "phase": "move", "waited": 0}

        def tick():
            try:
                if state["i"] >= len(jobs):
                    try:
                        song.current_song_time = original_time
                    except Exception:
                        pass
                    finish({"status": "success", "result": {
                        describe: done, "errors": errors, "stopped_playback": stopped,
                        "locators": [{"name": str(c.name), "time": float(c.time)} for c in song.cue_points]}})
                    return
                job = jobs[state["i"]]
                t = float(job["time"])
                cue = self._cue_at(t)
                if state["phase"] == "move":
                    if job["action"] == "create" and cue is not None:
                        state["phase"] = "name"
                    elif job["action"] == "delete" and cue is None:
                        errors.append({"time": t, "error": "no locator there"})
                        self._next_cue_job(state)
                    elif job["action"] == "create" and t > float(getattr(song, "song_length", t)):
                        # Verified on 11.3.22: Live refuses to move the playhead past the end
                        # of the Arrangement ("Cannot set the Songtime behind the Songlength").
                        errors.append({"time": t, "name": job.get("name", ""),
                                       "error": "beyond the end of the Arrangement (%.0f beats); "
                                                "Live cannot place a locator there yet" % float(song.song_length)})
                        self._next_cue_job(state)
                    else:
                        song.current_song_time = t
                        state["phase"], state["waited"] = "toggle", 0
                elif state["phase"] == "toggle":
                    if abs(float(song.current_song_time) - t) > self._CUE_TOLERANCE:
                        state["waited"] += 1
                        if state["waited"] > self._CUE_MAX_WAIT_TICKS:
                            errors.append({"time": t, "error": "playhead did not move"})
                            self._next_cue_job(state)
                    else:
                        song.set_or_delete_cue()
                        state["phase"] = "name" if job["action"] == "create" else "check"
                elif state["phase"] == "name":
                    if cue is None:
                        errors.append({"time": t, "error": "cue was not created"})
                    else:
                        named = not job.get("name") or str(cue.name) == str(job["name"])
                        if not named:
                            # CuePoint.name is read-only in the Live API
                            # ("can't set attribute"); keep the cue, report it.
                            try:
                                cue.name = str(job["name"])
                                named = str(cue.name) == str(job["name"])
                            except Exception:
                                named = False
                        done.append({"name": str(cue.name), "time": float(cue.time),
                                     "wanted_name": job.get("name", ""), "named": named})
                    self._next_cue_job(state)
                elif state["phase"] == "check":
                    if cue is None:
                        done.append({"time": t})
                    else:
                        errors.append({"time": t, "error": "cue still there"})
                    self._next_cue_job(state)
                self.schedule_message(1, tick)
            except Exception as e:
                # One bad locator must not abort the batch: the cues already placed
                # stay reported in `done`, so the caller can still undo them.
                self.log_message("cue job failed: " + traceback.format_exc())
                if state["i"] < len(jobs):
                    errors.append({"time": float(jobs[state["i"]]["time"]), "error": str(e)})
                    self._next_cue_job(state)
                    self.schedule_message(1, tick)
                else:
                    finish({"status": "error", "message": str(e)})

        tick()

    def _next_cue_job(self, state):
        state["i"] += 1
        state["phase"], state["waited"] = "move", 0

    def _cmd_create_locators(self, params, finish):
        items = params.get("locators") or []
        if not items:
            raise ValueError("locators: [{name, time}] is required")
        jobs = [{"action": "create", "time": float(i["time"]), "name": i.get("name", "")} for i in items]
        self._run_cue_jobs(jobs, finish, "created")

    def _cmd_delete_locators(self, params, finish):
        names = set(str(n) for n in (params.get("names") or []))
        times = [float(t) for t in (params.get("times") or [])]
        if params.get("all"):
            times = [float(c.time) for c in self._song.cue_points]
        times += [float(c.time) for c in self._song.cue_points if str(c.name) in names]
        jobs = [{"action": "delete", "time": t} for t in sorted(set(times))]
        if not jobs:
            finish({"status": "success", "result": {"deleted": [], "errors": [], "stopped_playback": False,
                                                     "locators": [{"name": str(c.name), "time": float(c.time)} for c in self._song.cue_points]}})
            return
        self._run_cue_jobs(jobs, finish, "deleted")

    # ── song / tracks / mixer ─────────────────────────────────────────────

    def _cmd_set_song_properties(self, params):
        song = self._song
        if params.get("tempo") is not None:
            song.tempo = float(params["tempo"])
        if params.get("signature_numerator") is not None:
            song.signature_numerator = int(params["signature_numerator"])
        if params.get("signature_denominator") is not None:
            song.signature_denominator = int(params["signature_denominator"])
        applied_scale = False
        if params.get("root_note") is not None and hasattr(song, "root_note"):
            song.root_note = int(params["root_note"]) % 12
            applied_scale = True
        if params.get("scale_name") and hasattr(song, "scale_name"):
            try:
                song.scale_name = str(params["scale_name"])
                applied_scale = True
            except Exception as e:
                self.log_message("scale_name not accepted: " + str(e))
        return {
            "tempo": float(song.tempo),
            "signature_numerator": int(song.signature_numerator),
            "signature_denominator": int(song.signature_denominator),
            "root_note": self._safe_attr(song, "root_note", int, None),
            "scale_name": self._safe_attr(song, "scale_name", str, None),
            "scale_applied": applied_scale,
        }

    def _cmd_create_return_track(self, params):
        self._song.create_return_track()
        index = len(self._song.return_tracks) - 1
        track = self._song.return_tracks[index]
        if params.get("name"):
            track.name = str(params["name"])
        return {"index": index, "name": str(track.name)}

    def _cmd_set_track_properties(self, params):
        """Name, color and mixer for a track, return or master in one call.

        volume / panning / sends use Live's raw values: volume 0.0-1.0
        (0.85 ~ 0 dB), panning -1.0 (L) .. 1.0 (R), sends 0.0-1.0.
        """
        track = self._resolve_track(params)
        kind = str(params.get("track_kind", "track") or "track").lower()
        if params.get("name") is not None and kind != "master":
            track.name = str(params["name"])
        if params.get("color_index") is not None:
            track.color_index = int(params["color_index"])
        mixer = track.mixer_device
        if params.get("volume") is not None:
            mixer.volume.value = max(0.0, min(1.0, float(params["volume"])))
        if params.get("panning") is not None:
            mixer.panning.value = max(-1.0, min(1.0, float(params["panning"])))
        if kind != "master":
            for key in ("mute", "solo"):
                if params.get(key) is not None:
                    setattr(track, key, bool(params[key]))
            if params.get("arm") is not None and getattr(track, "can_be_armed", False):
                track.arm = bool(params["arm"])
        sends = params.get("sends")
        if sends:
            items = sends.items() if isinstance(sends, dict) else enumerate(sends)
            for send_index, value in items:
                send_index = int(send_index)
                if value is None:
                    continue
                if send_index < 0 or send_index >= len(mixer.sends):
                    raise IndexError("Send index %d out of range" % send_index)
                mixer.sends[send_index].value = max(0.0, min(1.0, float(value)))
        return {
            "track_kind": kind,
            "name": str(track.name),
            "volume": float(mixer.volume.value),
            "panning": float(mixer.panning.value),
            "sends": [float(s.value) for s in mixer.sends] if kind != "master" else [],
        }

    def _cmd_get_track_devices(self, params):
        track = self._resolve_track(params)
        include_params = bool(params.get("include_params", False))
        return {
            "track_name": str(track.name),
            "devices": [
                self._serialize_device(d, i, include_params=include_params)
                for i, d in enumerate(track.devices)
            ],
        }

    def _cmd_get_drum_pads(self, params):
        """Read-only: the pads of the first Drum Rack on a track (or device_index), as {note, name} for
        every pad that holds a sound. Cadence maps its drum voices to these instead of guessing GM notes."""
        track = self._resolve_track(params)
        devices = list(track.devices)
        index = params.get("device_index")
        if index is None:
            index = next((i for i, d in enumerate(devices) if getattr(d, "can_have_drum_pads", False)), None)
        if index is None:
            return {"track_name": str(track.name), "device_index": None, "pads": []}
        index = int(index)
        if not 0 <= index < len(devices) or not getattr(devices[index], "can_have_drum_pads", False):
            raise ValueError("Device %d on this track is not a Drum Rack" % index)
        rack = devices[index]
        pads = []
        for pad in getattr(rack, "drum_pads", []):
            try:
                if not list(pad.chains):
                    continue
                pads.append({"note": int(pad.note), "name": str(pad.name)})
            except Exception:
                continue
        return {"track_name": str(track.name), "device_index": index, "device_name": str(rack.name), "pads": pads}

    # ── clips with notes in one round trip ────────────────────────────────

    def _cmd_create_clip_with_notes(self, params):
        track = self._resolve_track({"track_index": params.get("track_index", 0)})
        clip_index = int(params.get("clip_index", 0))
        # Grow the session grid so a template can write past the last scene.
        while clip_index >= len(self._song.scenes):
            self._song.create_scene(-1)
        slot = track.clip_slots[clip_index]
        if slot.has_clip:
            if not params.get("replace", False):
                raise Exception("Clip slot already has a clip (pass replace=true)")
            slot.delete_clip()
        length = float(params.get("length", 4.0))
        slot.create_clip(length)
        clip = slot.clip
        notes = params.get("notes") or []
        live_notes = []
        for note in notes:
            live_notes.append((
                int(note.get("pitch", 60)),
                float(note.get("start_time", 0.0)),
                float(note.get("duration", 0.25)),
                int(round(float(note.get("velocity", 100)))),
                bool(note.get("mute", False)),
            ))
        if live_notes:
            clip.set_notes(tuple(live_notes))
        if params.get("name"):
            clip.name = str(params["name"])
        if params.get("color_index") is not None:
            clip.color_index = int(params["color_index"])
        return {"clip_index": clip_index, "length": float(clip.length), "note_count": len(live_notes)}

    # ── browser search and loading onto any track kind ────────────────────

    _SEARCH_ROOTS = (
        "instruments", "drums", "sounds", "audio_effects", "midi_effects",
        "plugins", "max_for_live", "user_library", "packs", "samples",
    )
    _STRIP_EXTENSIONS = (".adg", ".adv", ".amxd", ".aupreset", ".vstpreset", ".fxp", ".wav", ".aif", ".aiff")

    def _normalize_browser_name(self, name):
        text = str(name or "").strip().lower()
        for ext in self._STRIP_EXTENSIONS:
            if text.endswith(ext):
                text = text[: -len(ext)]
                break
        return " ".join(text.replace("_", " ").replace("-", " ").split())

    def _cmd_search_browser(self, params):
        """Find loadable browser items by name (exact > prefix > contains).

        Breadth-first with depth and node budgets so a huge User Library or
        Packs folder cannot stall Live's main thread.
        """
        query = self._normalize_browser_name(params.get("query", ""))
        if not query:
            raise ValueError("query is required")
        categories = params.get("categories") or list(self._SEARCH_ROOTS)
        if isinstance(categories, str):
            categories = [categories]
        max_results = int(params.get("max_results", 10))
        max_depth = int(params.get("max_depth", 6))
        node_budget = int(params.get("node_budget", 6000))

        browser = self.application().browser
        matches = []
        visited = 0
        for category in categories:
            root = getattr(browser, str(category).lower(), None)
            if root is None:
                continue
            frontier = [(child, 1, [str(category)]) for child in root.children]
            while frontier and visited < node_budget:
                next_frontier = []
                for item, depth, path in frontier:
                    visited += 1
                    if visited >= node_budget:
                        break
                    name = self._normalize_browser_name(item.name)
                    if getattr(item, "is_loadable", False):
                        score = 0
                        if name == query:
                            score = 3
                        elif name.startswith(query):
                            score = 2
                        elif query in name:
                            score = 1
                        if score:
                            matches.append({
                                "name": str(item.name),
                                "uri": str(item.uri),
                                "category": str(category),
                                "path": "/".join(path + [str(item.name)]),
                                "is_device": bool(getattr(item, "is_device", False)),
                                "score": score,
                                "depth": depth,
                            })
                    # Live (verified 11.3) groups effects ("Delay & Loop") and nests presets
                    # under device items (Drift -> presets) without is_folder,
                    # so descend into anything that is not a plain preset/file.
                    is_leaf_file = getattr(item, "is_loadable", False) and not (
                        getattr(item, "is_folder", False) or getattr(item, "is_device", False))
                    if depth < max_depth and not is_leaf_file:
                        try:
                            for child in item.children:
                                next_frontier.append((child, depth + 1, path + [str(item.name)]))
                        except Exception:
                            pass
                frontier = next_frontier
                # Stop early once an exact hit is in hand at a shallow depth.
                if any(m["score"] == 3 for m in matches) and len(matches) >= max_results:
                    break
            if any(m["score"] == 3 for m in matches) and len(matches) >= max_results:
                break

        matches.sort(key=lambda m: (-m["score"], m["depth"], len(m["name"])))
        return {
            "query": params.get("query", ""),
            "matches": matches[:max_results],
            "visited": visited,
            "budget_exhausted": visited >= node_budget,
        }

    def _cmd_load_item_on_track(self, params):
        """Load a browser item (by URI) onto a track, return or master."""
        track = self._resolve_track(params)
        uri = params.get("uri", "")
        app = self.application()
        item = self._find_browser_item_by_uri(app.browser, uri)
        if not item:
            raise ValueError("Browser item with URI '%s' not found" % uri)
        before_keys = [self._device_key(d) for d in track.devices]
        devices_before = len(before_keys)
        self._song.view.selected_track = track
        app.browser.load_item(item)
        after = list(track.devices)
        # Live puts instruments at the front of the chain and effects at the
        # end (or after the selected device), so find the device that is new.
        new_index = None
        for i, d in enumerate(after):
            if self._device_key(d) not in before_keys:
                new_index = i
                break
        return {
            "loaded": True,
            "item_name": str(item.name),
            "track_name": str(track.name),
            "devices_before": devices_before,
            "new_device_index": new_index,
            "devices": [str(d.name) for d in after],
        }

    def _device_key(self, device):
        ptr = getattr(device, "_live_ptr", None)
        return ptr if ptr is not None else id(device)

    # ── integration layer ─────────────────────────────────────────────────

    def _device_origin(self, device):
        cls = str(self._safe_attr(device, "class_name", str, "") or "")
        if "PluginDevice" in cls:
            return "plugin"
        if cls.startswith("Mx"):
            return "max_for_live"
        return "native"

    def _device_brief(self, index, device):
        params = list(getattr(device, "parameters", []) or [])
        return {"index": index, "name": str(device.name), "class_name": str(device.class_name),
                "type": self._get_device_type(device), "origin": self._device_origin(device),
                "parameter_count": len(params)}

    def _track_kind(self, track):
        if self._safe_attr(track, "is_foldable", bool, False):
            return "group"
        if self._safe_attr(track, "has_midi_input", bool, False):
            return "midi"
        return "audio"

    def _cmd_get_overview(self, params):
        song = self._song
        tracks = list(song.tracks)
        returns = list(song.return_tracks)
        view = song.view
        selected = getattr(view, "selected_track", None)
        selection = {"track": None, "scene": None, "clip_slot": None, "detail_clip": None}
        for kind, pool in (("track", tracks), ("return", returns)):
            for i, t in enumerate(pool):
                if selected is not None and t == selected:
                    selection["track"] = {"kind": kind, "index": i, "name": str(t.name)}
        if selected is not None and selected == song.master_track:
            selection["track"] = {"kind": "master", "index": 0, "name": "Master"}
        try:
            selection["scene"] = list(song.scenes).index(view.selected_scene)
        except Exception:
            pass
        slot = getattr(view, "highlighted_clip_slot", None)
        if slot is not None:
            for ti, t in enumerate(tracks):
                for si, s in enumerate(t.clip_slots):
                    if s == slot:
                        selection["clip_slot"] = {"track_index": ti, "slot_index": si,
                                                  "has_clip": bool(s.has_clip),
                                                  "clip_name": str(s.clip.name) if s.has_clip else None}
        detail = getattr(view, "detail_clip", None)
        if detail is not None:
            selection["detail_clip"] = str(detail.name)

        def track_info(i, t, kind):
            group = self._safe_attr(t, "group_track", None, None)
            info = {"index": i, "name": str(t.name), "kind": kind if kind != "track" else self._track_kind(t),
                    "color_index": self._safe_attr(t, "color_index", int, None),
                    "mute": self._safe_attr(t, "mute", bool, False), "solo": self._safe_attr(t, "solo", bool, False),
                    "is_grouped": self._safe_attr(t, "is_grouped", bool, False),
                    "group": str(group.name) if group is not None and getattr(group, "name", None) else None,
                    "devices": [self._device_brief(d_i, d) for d_i, d in enumerate(t.devices)]}
            if kind == "track":
                info["arm"] = self._safe_arm(t)
                info["clips"] = [si for si, s in enumerate(t.clip_slots) if s.has_clip]
                try:
                    info["arrangement_clips"] = len(list(t.arrangement_clips))
                except Exception:
                    info["arrangement_clips"] = None
            return info

        path = self._safe_attr(song, "file_path", str, "") or ""
        return {
            "set_name": os.path.basename(path) or None,   # file name only, never the folder
            "saved": bool(path),
            "tempo": float(song.tempo),
            "time_signature": [int(song.signature_numerator), int(song.signature_denominator)],
            "root_note": self._safe_attr(song, "root_note", int, None),
            "scale_name": self._safe_attr(song, "scale_name", str, None),
            "is_playing": self._safe_attr(song, "is_playing", bool, False),
            "song_length": self._safe_attr(song, "song_length", float, None),
            "loop": {"on": self._safe_attr(song, "loop", bool, False),
                     "start": self._safe_attr(song, "loop_start", float, None),
                     "length": self._safe_attr(song, "loop_length", float, None)},
            "tracks": [track_info(i, t, "track") for i, t in enumerate(tracks)],
            "returns": [track_info(i, t, "return") for i, t in enumerate(returns)],
            "master": {"devices": [self._device_brief(d_i, d) for d_i, d in enumerate(song.master_track.devices)]},
            "scene_count": len(song.scenes),
            "cue_points": [{"name": str(c.name), "time": float(c.time)} for c in song.cue_points],
            "selection": selection,
        }

    def _cmd_duplicate_track(self, params):
        index = int(params.get("index", -1))
        tracks = self._song.tracks
        if index < 0 or index >= len(tracks):
            raise IndexError("Track index out of range")
        expected = params.get("expected_name")
        if expected is not None and str(tracks[index].name) != expected:
            raise ValueError("Track %d is '%s', not '%s'; not duplicated" % (index, tracks[index].name, expected))
        self._song.duplicate_track(index)
        new = self._song.tracks[index + 1]
        return {"index": index + 1, "name": str(new.name), "source_index": index}

    def _cmd_duplicate_clip_slot(self, params):
        track = self._resolve_track({"track_index": params.get("track_index", 0)})
        index = int(params.get("clip_index", 0))
        if index < 0 or index >= len(track.clip_slots) or not track.clip_slots[index].has_clip:
            raise ValueError("No clip in that slot")
        before = [s.has_clip for s in track.clip_slots]
        result = track.duplicate_clip_slot(index)
        after = [s.has_clip for s in track.clip_slots]
        new_slots = [i for i, has in enumerate(after) if has and (i >= len(before) or not before[i])]
        return {"source_index": index, "new_slots": new_slots, "live_result": result if isinstance(result, int) else None,
                "scene_count": len(self._song.scenes)}

    def _cmd_replace_clip_notes(self, params):
        """Replace every note of a session MIDI clip (the supported way to modify notes)."""
        track = self._resolve_track({"track_index": params.get("track_index", 0)})
        index = int(params.get("clip_index", 0))
        if index < 0 or index >= len(track.clip_slots) or not track.clip_slots[index].has_clip:
            raise ValueError("No clip in that slot")
        clip = track.clip_slots[index].clip
        if not getattr(clip, "is_midi_clip", False):
            raise ValueError("Not a MIDI clip")
        notes = params.get("notes") or []
        span = float(clip.length) + 1.0
        spec_cls = None
        try:
            import Live  # noqa: F401 - provided by Live's runtime
            spec_cls = getattr(getattr(Live, "Clip", None), "MidiNoteSpecification", None)
        except Exception:
            spec_cls = None
        if spec_cls is not None and hasattr(clip, "remove_notes_extended") and hasattr(clip, "add_new_notes"):
            clip.remove_notes_extended(0, 128, 0.0, span)
            specs = []
            for n in notes:
                kwargs = {"pitch": int(n.get("pitch", 60)), "start_time": float(n.get("start_time", 0.0)),
                          "duration": float(n.get("duration", 0.25)),
                          "velocity": float(n.get("velocity", 100)), "mute": bool(n.get("mute", False))}
                for opt in ("probability", "velocity_deviation", "release_velocity"):
                    if n.get(opt) is not None:
                        kwargs[opt] = float(n[opt])
                specs.append(spec_cls(**kwargs))
            clip.add_new_notes(tuple(specs))
            api = "extended"
        else:
            clip.remove_notes(0.0, 0, span, 128)
            clip.set_notes(tuple((int(n.get("pitch", 60)), float(n.get("start_time", 0.0)),
                                  float(n.get("duration", 0.25)), int(round(float(n.get("velocity", 100)))),
                                  bool(n.get("mute", False))) for n in notes))
            api = "legacy"
        expression = any(n.get(k) is not None for n in notes for k in ("probability", "velocity_deviation", "release_velocity"))
        return {"note_count": len(notes), "api": api, "expression_applied": expression and api == "extended",
                "expression_ignored": expression and api != "extended"}

    def _cmd_insert_native_device(self, params):
        track = self._resolve_track(params)
        if not hasattr(track, "insert_device"):
            raise ValueError("Unknown command: insert_device requires Live 12.3 or later")
        name = str(params.get("name", ""))
        before = [self._device_key(d) for d in track.devices]
        if params.get("index") is None:
            track.insert_device(name)
        else:
            track.insert_device(name, int(params["index"]))
        new_index = None
        for i, d in enumerate(track.devices):
            if self._device_key(d) not in before:
                new_index = i
                break
        return {"inserted": name, "new_device_index": new_index, "devices": [str(d.name) for d in track.devices]}

    def _cmd_delete_track(self, params):
        index = int(params.get("index", -1))
        tracks = self._song.tracks
        if index < 0 or index >= len(tracks):
            raise IndexError("Track index out of range")
        expected = params.get("expected_name")
        name = str(tracks[index].name)
        if expected is not None and name != expected:
            # Never delete a track that is not the one the caller created.
            raise ValueError("Track %d is '%s', not '%s'; not deleted" % (index, name, expected))
        self._song.delete_track(index)
        return {"deleted": name, "track_count": len(self._song.tracks)}

    def _cmd_delete_return_track(self, params):
        index = int(params.get("index", -1))
        returns = self._song.return_tracks
        if index < 0 or index >= len(returns):
            raise IndexError("Return track index out of range")
        expected = params.get("expected_name")
        name = str(returns[index].name)
        if expected is not None and name != expected:
            raise ValueError("Return %d is '%s', not '%s'; not deleted" % (index, name, expected))
        self._song.delete_return_track(index)
        return {"deleted": name, "return_count": len(self._song.return_tracks)}

    # ── read-only generic LOM access (allowlisted, A10) ───────────────────
    _LOM_CHILDREN = {
        "song": ("tracks", "return_tracks", "master_track", "scenes", "cue_points"),
        "track": ("clip_slots", "devices", "mixer_device", "arrangement_clips"),
        "clip_slot": ("clip",),
        "device": ("parameters",),
        "mixer_device": ("volume", "panning", "sends"),
    }
    _LOM_KIND = {
        "tracks": "track", "return_tracks": "track", "master_track": "track",
        "scenes": "scene", "cue_points": "cue_point", "clip_slots": "clip_slot",
        "clip": "clip", "devices": "device", "parameters": "parameter",
        "mixer_device": "mixer_device", "volume": "parameter", "panning": "parameter", "sends": "parameter",
        "arrangement_clips": "clip",
    }
    _LOM_PROPS = frozenset((
        "name", "color_index", "mute", "solo", "arm", "has_clip", "length", "muted", "looping",
        "loop_start", "loop_end", "is_midi_clip", "is_audio_clip", "class_name", "type", "value",
        "min", "max", "tempo", "tempo_enabled", "signature_numerator", "signature_denominator",
        "root_note", "scale_name", "time", "is_playing", "has_midi_input", "has_audio_input",
        "can_have_chains", "can_have_drum_pads", "is_triggered", "launch_mode", "song_length",
        "start_time", "end_time", "has_envelopes",
    ))

    def _lom_resolve(self, path):
        obj, kind = self._song, "song"
        i = 0
        while i < len(path):
            child = path[i]
            if child not in self._LOM_CHILDREN.get(kind, ()):
                raise ValueError("Path element '%s' not allowed under %s" % (child, kind))
            value = getattr(obj, child)
            if child in ("master_track", "clip", "mixer_device", "volume", "panning"):
                obj = value
                i += 1
            else:
                if i + 1 >= len(path):
                    raise ValueError("Missing index after '%s'" % child)
                index = int(path[i + 1])
                items = list(value)
                if index < 0 or index >= len(items):
                    raise IndexError("%s index %d out of range" % (child, index))
                obj = items[index]
                i += 2
            if obj is None:
                raise ValueError("Nothing at %s" % "/".join(str(p) for p in path[:i]))
            kind = self._LOM_KIND[child]
        return obj, kind

    def _cmd_lom_get(self, params):
        """Read allowlisted properties. queries: [{path: [...], props: [...], counts: [...]}]."""
        results = []
        for query in params.get("queries") or []:
            try:
                obj, kind = self._lom_resolve(list(query.get("path") or []))
                values = {}
                for prop in query.get("props") or []:
                    if prop not in self._LOM_PROPS:
                        raise ValueError("Property '%s' not allowed" % prop)
                    value = self._safe_attr(obj, prop)
                    values[prop] = value if isinstance(value, (bool, int, float, str)) or value is None else str(value)
                for child in query.get("counts") or []:
                    if child not in self._LOM_CHILDREN.get(kind, ()):
                        raise ValueError("Cannot count '%s' on %s" % (child, kind))
                    values["count:" + child] = len(list(getattr(obj, child)))
                results.append({"ok": True, "kind": kind, "values": values})
            except Exception as e:
                results.append({"ok": False, "error": str(e)})
        return {"results": results}

    def _cmd_delete_device(self, params):
        track = self._resolve_track(params)
        index = int(params.get("device_index", 0))
        if index < 0 or index >= len(track.devices):
            raise IndexError("Device index out of range")
        name = str(track.devices[index].name)
        track.delete_device(index)
        return {"deleted": name, "devices": [str(d.name) for d in track.devices]}

    def _param_key(self, name):
        """'Dry/Wet', 'Dry Wet' and 'dry-wet' all match."""
        return "".join(ch for ch in str(name).lower() if ch.isalnum())

    def _cmd_set_device_parameters(self, params):
        """Set several parameters of one device by name in one round trip.

        values: {"Param Name": value}. A string ending in "%" is a position in
        the parameter's range ("30%" = min + 0.3 * (max - min)). Matching is
        case-insensitive; unknown names are reported, not fatal.
        """
        track = self._resolve_track(params)
        device_index = int(params.get("device_index", 0))
        if device_index < 0 or device_index >= len(track.devices):
            raise IndexError("Device index out of range")
        device = track.devices[device_index]
        by_name = {}
        for param in device.parameters:
            by_name.setdefault(self._param_key(param.name), param)

        applied, missing, failed = [], [], []
        for name, raw in (params.get("values") or {}).items():
            param = by_name.get(self._param_key(name))
            if param is None:
                missing.append(name)
                continue
            try:
                lo, hi = float(param.min), float(param.max)
                if isinstance(raw, str) and raw.strip().endswith("%"):
                    value = lo + (float(raw.strip()[:-1]) / 100.0) * (hi - lo)
                elif isinstance(raw, bool):
                    value = hi if raw else lo
                else:
                    value = float(raw)
                value = max(lo, min(hi, value))
                param.value = value
                applied.append({"name": str(param.name), "value": float(param.value)})
            except Exception as e:
                failed.append({"name": name, "error": str(e)})
        return {
            "device": str(device.name),
            "applied": applied,
            "missing": missing,
            "failed": failed,
            "available": [str(p.name) for p in device.parameters] if missing else [],
        }

    # ── 1.12: API probe, audition, clip envelopes, Arrangement placement ──────

    def _cmd_api_probe(self, params):
        """Which optional Live API features this Live exposes (True / False / None = could not tell)."""
        try:
            import Live  # noqa: F401 - only inside Live
        except ImportError:
            Live = None

        def live_class(module_name, class_name):
            mod = getattr(Live, module_name, None) if Live is not None else None
            return getattr(mod, class_name, None) if mod is not None else None

        def has(candidates, name):
            seen = False
            for obj in candidates:
                if obj is None:
                    continue
                seen = True
                if hasattr(obj, name):
                    return True
            return False if seen else None

        song = self._song
        tracks = list(song.tracks)
        track = tracks[0] if tracks else None
        clip = None
        slot = None
        for t in tracks:
            for s_ in t.clip_slots:
                slot = slot or s_
                if s_.has_clip:
                    clip = s_.clip
                    break
            if clip is not None:
                break
        track_cls = live_class("Track", "Track")
        clip_cls = live_class("Clip", "Clip")
        env_cls = live_class("Clip", "AutomationEnvelope")
        envelope_instance = None
        if clip is not None and hasattr(clip, "automation_envelope"):
            try:
                envelope_instance = clip.automation_envelope(track.mixer_device.volume) if track is not None else None
            except Exception:
                envelope_instance = None
        return {"features": {
            "clip_fire": has([live_class("ClipSlot", "ClipSlot"), slot], "fire"),
            "scene_fire": has([live_class("Scene", "Scene")] + list(song.scenes)[:1], "fire"),
            "stop_all_clips": has([live_class("Song", "Song"), song], "stop_all_clips"),
            "clip_envelopes": (has([clip_cls, clip], "automation_envelope") and has([clip_cls, clip], "create_automation_envelope")
                               and has([clip_cls, clip], "clear_envelope")),
            "envelope_insert_step": has([env_cls, envelope_instance], "insert_step"),
            "envelope_value_at_time": has([env_cls, envelope_instance], "value_at_time"),
            "arrangement_duplicate": has([track_cls, track], "duplicate_clip_to_arrangement"),
            "arrangement_delete": has([track_cls, track], "delete_clip"),
            "arrangement_clips": has([track_cls, track], "arrangement_clips"),
        }, "live_module": Live is not None}

    def _slot_clip(self, params):
        track = self._resolve_track({"track_index": params.get("track_index", 0)})
        index = int(params.get("clip_index", 0))
        if index < 0 or index >= len(track.clip_slots):
            raise IndexError("Clip slot index out of range")
        slot = track.clip_slots[index]
        if not slot.has_clip:
            raise ValueError("No clip in slot %d of '%s'" % (index, track.name))
        return track, slot

    def _cmd_fire_clip_slot(self, params):
        track, slot = self._slot_clip(params)
        slot.fire()
        clip = slot.clip
        return {"fired": True, "track": str(track.name), "clip": str(clip.name),
                "is_triggered": bool(getattr(clip, "is_triggered", False)), "is_playing": bool(getattr(clip, "is_playing", False))}

    def _cmd_stop_audition(self, params):
        self._song.stop_all_clips()
        if params.get("stop_transport", True) and hasattr(self._song, "stop_playing"):
            self._song.stop_playing()
        return {"stopped": True}

    def _envelope_target(self, track, target):
        kind = str((target or {}).get("kind", "mixer"))
        mixer = track.mixer_device
        if kind == "mixer":
            which = str(target.get("param", "volume"))
            if which not in ("volume", "panning"):
                raise ValueError("mixer param must be volume or panning")
            return getattr(mixer, which)
        if kind == "send":
            index = int(target.get("index", 0))
            sends = list(mixer.sends)
            if index < 0 or index >= len(sends):
                raise IndexError("Send index out of range")
            return sends[index]
        if kind == "device":
            d = int(target.get("device_index", 0))
            devices = list(track.devices)
            if d < 0 or d >= len(devices):
                raise IndexError("Device index out of range")
            wanted = self._param_key(target.get("parameter", ""))
            for p in devices[d].parameters:
                if self._param_key(p.name) == wanted:
                    return p
            raise ValueError("Device '%s' has no parameter '%s'" % (devices[d].name, target.get("parameter")))
        raise ValueError("Unknown envelope target kind '%s'" % kind)

    def _envelope_value(self, param, raw):
        lo, hi = float(param.min), float(param.max)
        if isinstance(raw, str) and raw.strip().endswith("%"):
            value = lo + (float(raw.strip()[:-1]) / 100.0) * (hi - lo)
        else:
            value = float(raw)
        return max(lo, min(hi, value))

    def _cmd_set_clip_envelope(self, params):
        """Write a clip envelope as small steps between the given points (linear ramps).

        points: [[time_beats, value or "NN%"], ...] in clip time. Refuses to touch an existing
        envelope for that parameter unless replace=true.
        """
        track, slot = self._slot_clip(params)
        clip = slot.clip
        for name in ("automation_envelope", "create_automation_envelope", "clear_envelope"):
            if not hasattr(clip, name):
                raise ValueError("This Live version does not expose clip automation envelopes (%s missing)" % name)
        param = self._envelope_target(track, params.get("target") or {})
        points = sorted([(float(p[0]), self._envelope_value(param, p[1])) for p in params.get("points") or []])
        if len(points) < 2:
            raise ValueError("Give at least two points")
        if points[0][0] < 0 or points[-1][0] > float(clip.length) + 1e-6:
            raise ValueError("Points must lie inside the clip (0..%s beats)" % clip.length)
        existing = clip.automation_envelope(param)
        if existing is not None:
            if not params.get("replace"):
                raise ValueError("The clip already has automation for %s; pass replace to overwrite it" % param.name)
            clip.clear_envelope(param)
        envelope = clip.create_automation_envelope(param)
        if envelope is None:
            raise ValueError("Live did not create an envelope for %s" % param.name)
        step = max(1.0 / 16.0, float(params.get("resolution", 0.25)))
        written = 0
        for (t0, v0), (t1, v1) in zip(points, points[1:]):
            t = t0
            while t < t1 - 1e-9:
                frac = (t - t0) / (t1 - t0) if t1 > t0 else 1.0
                envelope.insert_step(t, min(step, t1 - t), v0 + (v1 - v0) * frac)
                written += 1
                t += step
        last_t, last_v = points[-1]
        envelope.insert_step(min(last_t, float(clip.length) - step) if last_t >= float(clip.length) else last_t, step, last_v)
        written += 1
        return {"parameter": str(param.name), "steps": written, "replaced": existing is not None,
                "start": points[0][0], "end": points[-1][0], "min": float(param.min), "max": float(param.max)}

    def _cmd_get_clip_envelope(self, params):
        track, slot = self._slot_clip(params)
        clip = slot.clip
        if not hasattr(clip, "automation_envelope"):
            raise ValueError("This Live version does not expose clip automation envelopes")
        param = self._envelope_target(track, params.get("target") or {})
        envelope = clip.automation_envelope(param)
        if envelope is None:
            return {"parameter": str(param.name), "exists": False, "values": []}
        times = [float(t) for t in params.get("times") or []]
        values = [float(envelope.value_at_time(t)) for t in times] if hasattr(envelope, "value_at_time") else []
        return {"parameter": str(param.name), "exists": True, "values": values}

    def _cmd_clear_clip_envelope(self, params):
        track, slot = self._slot_clip(params)
        clip = slot.clip
        param = self._envelope_target(track, params.get("target") or {})
        existed = hasattr(clip, "automation_envelope") and clip.automation_envelope(param) is not None
        if existed:
            clip.clear_envelope(param)
        return {"parameter": str(param.name), "cleared": bool(existed)}

    def _cmd_arrangement_place_clip(self, params):
        """Copy a Session clip into the Arrangement at `time` (beats); never over existing Arrangement clips."""
        track, slot = self._slot_clip(params)
        if not hasattr(track, "duplicate_clip_to_arrangement"):
            raise ValueError("This Live version cannot place clips in the Arrangement")
        time_ = float(params.get("time", 0.0))
        clip = slot.clip
        end = time_ + float(clip.length)
        for existing in list(track.arrangement_clips):
            if float(existing.start_time) < end - 1e-6 and float(existing.end_time) > time_ + 1e-6:
                raise ValueError("Arrangement already has '%s' on '%s' at beats %s-%s; nothing was placed" % (
                    existing.name, track.name, existing.start_time, existing.end_time))
        track.duplicate_clip_to_arrangement(clip, time_)
        placed = [(i, c) for i, c in enumerate(track.arrangement_clips) if abs(float(c.start_time) - time_) < 1e-6]
        if not placed:
            raise ValueError("Live did not report the placed clip")
        index, new = placed[0]
        return {"track_index": int(params.get("track_index", 0)), "arrangement_index": index, "index": index, "name": str(new.name),
                "start_time": float(new.start_time), "end_time": float(new.end_time)}

    def _cmd_arrangement_delete_clip(self, params):
        """Delete one Arrangement clip placed by a plan (matched by start time and name)."""
        track = self._resolve_track({"track_index": params.get("track_index", 0)})
        if not hasattr(track, "delete_clip"):
            raise ValueError("This Live version cannot delete Arrangement clips through its API")
        time_ = float(params.get("start_time", -1))
        for c in list(track.arrangement_clips):
            if abs(float(c.start_time) - time_) < 1e-6:
                if params.get("expected_name") is not None and str(c.name) != str(params["expected_name"]):
                    raise ValueError("The clip at %s is '%s', not '%s'; not deleted" % (time_, c.name, params["expected_name"]))
                track.delete_clip(c)
                return {"deleted": True, "start_time": time_}
        raise ValueError("No Arrangement clip starts at %s on '%s'" % (time_, track.name))
