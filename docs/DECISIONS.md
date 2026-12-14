# Decisions

Short records of decisions that shape the project. Newest last. Change a decision by adding a
new entry that supersedes the old one, never by editing history.

## D1 — Fork upstream ableton-mcp instead of starting over (Nov 2026)
The upstream project already solves the hard plumbing (Remote Script, socket protocol, main-thread
scheduling, installer). We extend it. Attribution and MIT license are kept.

## D2 — Python with strict typing, not TypeScript (Nov 2026)
The product brief asked for TypeScript strict mode. The Live-side Remote Script must be Python
(Live only loads Python control surfaces), and the server and musical engine (~3k lines, tested
against Live) are Python. A TypeScript rewrite adds a language boundary and a rewrite phase without
adding capability. The brief's intent (typed interfaces, validation, structured errors) is met with
pyright in strict mode, typed models and explicit validation. Decided by the project owner.

## D3 — Live 11 and Live 12 are both verified targets (Nov 2026)
The owner has both installed. A feature counts as supported on a version only after it has been
run against that version (see `LIVE_API_NOTES.md`). Version-specific APIs are guarded and
reported, never assumed. Live edition (Intro/Standard/Suite) differences are handled by the
sound-resolution fallbacks, not by assuming Suite.

## D4 — Remove upstream telemetry and dataset recording (Nov 2026)
Upstream sends anonymous telemetry and optional session data to the original author's Supabase.
That does not belong in this product: it adds ~3.2k lines, six tools, a third-party data flow and
consent prompts. Removed in phase 1. Any future analytics is designed separately and opt-in.

## D5 — Recommend, let the producer choose, then create the essentials (Nov 2026)
The core flow is guide-first: `get_genre_guide` (nothing created) → producer chooses →
`create_session` (dry run available) creates tracks, sounds, routing, empty named scenes and
deactivated GUIDE clips. The full-song generator (`build_template`) is kept as a separate tool.
How much MIDI gets written becomes an explicit content level (ROADMAP phase 2), so "guide only"
and the brief's "create MIDI clips" success criterion are both served without one overriding the other.

## D6 — The adapter seam is `send(command, params)` (Nov 2026)
The engine already talks to Live only through a `send` function, which is what makes it testable
against fakes. Phase 1 formalizes it as a typed `LiveAdapter` protocol. No further abstraction
until a second integration method actually exists.

## D7 — Rollback deletes what we created; never Live's undo (Nov 2026)
`song.undo()` would also undo the producer's own actions and its granularity per API call is not
under our control. On a failed build, the engine removes exactly the tracks, returns and scenes it
created (it knows their indices) and reports what it removed.

## D8 — Locators are placed unnamed (Nov 2026)
`CuePoint.name` is read-only on Live 11.3.22 (verified; first recorded as Live 12 by mistake). The LOM for
Live 12.4.5 lists it as settable, so naming can be enabled per version once verified on Live 12. Sessions still place locators at section
starts and report which number is which section. Named scenes carry the structure in Session View.

## D9 — Detect capabilities; never assume them (Nov 2026)
Owner rule 1. The Remote Script reports the Live version and which APIs exist; a library probe
reports which sounds exist. Features degrade explicitly (with a message) when something is missing.
Supported targets are only those verified (D3). OS differences live in the installer and adapter.

## D10 — Native devices are the guaranteed floor (Nov 2026)
Owner rule 2. Every track role ends its sound candidates with native devices available in every
edition of the targeted Live versions (to be confirmed per edition in phase 1), so a session never
ends up with an empty instrument slot. Suite presets, packs and plugins are preferred when present,
never required. Audit (Nov 2026) found the gap: all guide fallbacks were Suite presets.

## D11 — Model-agnostic server, deterministic music (Nov 2026)
Owner rule 3. The MCP server makes no model calls; generation (patterns, voicings, progressions) is
seeded code. Tool descriptions address "the assistant"/"the producer", not a specific product.
Natural-language interpretation is the client's job. Phase 1 adds a model-free client test that
drives the main workflows through MCP directly. Audit (Nov 2026): the only network code is upstream
telemetry (removed in phase 1, D4).

## D12 — Curated, ear-reviewed musical material (Nov 2026)
Owner rule 4. Each built-in pattern, style and genre guide carries a review status
(`draft` → `reviewed` → `approved`) recorded with the reviewer's notes. Automated musical checks
(range, density, velocity variation, in-key, voice-leading jumps, groove placement) catch errors but
do not approve anything. An audition workflow lets a producer hear material in Live before it ships.
Everything written so far is `draft`: it has been verified technically, not listened to.

## D13 — MVP boundary (Nov 2026)
Owner rule 5. MVP = phases 1–4 (reliability, musical quality, quick start, idea generator), Ableton
only. Sound map/plugins, Project Doctor, Music Coach and Workflow Assistant come after the MVP; the
architecture keeps the adapter seam (D6) but no other integration is built now.

## D14 — Brief v2 asks for TypeScript; Python stays (Nov 2026)
Brief v2 §10 asks for TypeScript for the main application and MCP server. The owner reviewed the
conflict with D2 and kept Python with strict typing: the Remote Script must be Python anyway, the
musical engine is already verified against Live, and a rewrite adds no capability. The brief keeps
the requirement text with a pointer here.

## D15 — Experience level and execution mode are separate axes (Nov 2026)
- **Level** (beginner / intermediate / advanced) decides how much is explained and which defaults
  are offered. Today only two levels exist (beginner / experienced) → three in phase 3.
- **Mode** (guided / copilot / autopilot) decides when approval is needed.
  - guided: dry run + explanation before every build; teach what each step does.
  - copilot: dry run, then build only after the producer approves that plan.
  - autopilot: build directly within what the producer authorized (e.g. "create", "add clips").
- In every mode, destructive or high-impact operations (deleting, replacing clips, changing
  existing tracks, significant substitutions — D16) require explicit confirmation.
- Mechanism: a dry run returns a `plan_id`; building requires that `plan_id` (or autopilot with an
  authorized scope); destructive tools take `confirm=true`. Limitation, stated plainly: an MCP server
  cannot prove a human approved — the client relays approval. The tokens make approval explicit,
  auditable and impossible to skip by accident, not unforgeable.

## D16 — No silent substitution of sounds (Nov 2026)
Brief §6. Audit found a real violation: when a preset is missing, the engine loads the next
candidate and the summary still names the requested sound. New rule:
1. Before building, resolve every sound against the live library (capability probe) and show the
   result in the dry run: requested → resolved, and why.
2. Classify each fallback: `exact`, `equivalent` (an alternative the guide author listed as the
   same character) or `different` (another kind of sound, or the native floor of D10).
3. `different` substitutions require approval in guided and copilot modes; in autopilot only if the
   producer allowed substitutions.
4. Results always report what was actually loaded, verified by read-back (phase 1 verification).

## D17 — Shared token on the Live socket (Nov 2026)
The Remote Script accepts unauthenticated JSON commands on 127.0.0.1:9877; any local process could
drive Live. The installer will generate a random token, store it for the server in the user's
config directory (owner-only permissions) and next to the Remote Script; the script rejects
commands without it. Loopback binding stays. Not a defence against a compromised user account,
which could read the token; it stops other local programs that connect to the port. (Browsers can
only send HTTP to localhost, which the script's raw-JSON parser does not accept; not verified.)

## D18 — Correction: everything so far was verified on Live 11.3.22 (Nov 2026)
The development Mac has only Live 11.3.22 Suite installed; earlier docs said "Live 12". Notes were
corrected in LIVE_API_NOTES.md. D3 (Live 11 and 12 as verified targets) stands, but Live 12 is not yet
available for testing on this machine — an open item for the owner.

## D19 — Integration architecture: multiple adapters, Remote Script first (Nov 2026)
From `docs/research/UNIVERSAL_INTEGRATION_RESEARCH.md`. Architecture is **D (multiple adapters)**; the
primary adapter is **B (extend our fork's Remote Script)**, the only path covering Live 11 and 12,
every edition, macOS and Windows, with browser access. An Extensions SDK adapter (TypeScript, the
SDK's only language) is added after the MVP for Live 12.4.5+ Suite, once the SDK leaves beta, and is
chosen per operation by capability. Rejected: reusing another bridge unchanged (no musical batch
commands, no published protocol / insecure defaults), a from-scratch bridge, Max for Live as the
primary path (Suite/add-on only, lives inside the user's set, no browser). The MCP server talks only
to the engine; the engine talks only to a `LiveAdapter` with typed operations and `capabilities()`.

## D20 — Architecture approved (Nov 2026)
The owner approved `docs/architecture/` (A1–A15) as proposed, including the single distribution with
enforced boundaries, the rename to `aca` / `ableton-creative-assistant` and a 30-day local journal.
Phase 1 is reorganized into 1a (clean foundation), 1b (operations you can trust), 1c (compatibility).
Open: a Live 12 machine for verification.

## D21 — Creative Engine: rules and data, deterministic, references as attributes only (Nov 2026)
The Creative Engine is rule-based Python over data: style profiles in JSON, functional-harmony
grammars, rhythm conventions, phrase rules. No model call and no trained model generates notes
(D11), so the same idea and seed give the same plan, and any MCP client gets the same result.
Intent, musical plan and DAW instructions are separate layers (`aca.intent` → `ProductionPlan` →
build spec). References in a prompt are kept as text and steer attributes only; nothing is copied.
Validation checks are necessary, not sufficient: all generated material stays `draft` until heard
(D12). Python kept over the TypeScript the task text named (owner, Nov 2026: "sigue con python").

## D22 — Universal Template Builder: v2 format compiles to the v1 build spec (Nov 2026)
Templates are versioned JSON documents (`aca.template`, schema 2) validated on every load, save and
import; they are data and never run code. A template is adapted (level, complexity tiers, partial
selection, instrumentation), previewed, then compiled into the existing build-spec engine, so every
build reuses the verified, approvable, reversible operation path; v1 sketches are upgraded at load.
Devices are described by function and character with optional preferred names; the resolver never
assumes a plugin or manufacturer is installed, checks Live's browser when connected, offers native
alternatives filtered by Live version, and explains any change of character. Live's API cannot create
track groups or set routing in this integration, so those are manual steps stated in the preview, and
arming is never automatic (feedback risk). Builds only create; `check_protection` refuses any step that
would touch existing tracks, scenes or clips. See `docs/TEMPLATE_BUILDER.md`.

## D23 — Music Coach and Project Doctor: read-only, evidence-labelled, no audio claims (Nov 2026)
Analysis reads the set through a view with only read methods (overview, inspect, clip notes), so it cannot
change the project as a side effect. Every recommendation carries evidence labelled by source (session
metadata, MIDI content, the producer's words, general knowledge) and a nature (technical fact, musical
observation, creative suggestion); confidence is stated. Audio evidence may only come from an audio
analyzer that actually received audio; none ships, and `analyze_audio` says so instead of guessing. Key and
chords are estimates from MIDI notes. Examples created in Live are separate plans that only add a new track
and wait for approval. See `docs/MUSIC_COACH.md`.

## D24 — Companion app: a local web UI served by the Python backend (Nov 2026)
Compared Tauri, Electron, Qt (PySide6) and a local web UI served by Python. Chosen: Starlette + uvicorn
(already shipped with the MCP SDK, no new dependency) serving plain HTML/CSS/JS modules with no build
step, opened in the browser or a pywebview window. One language and one source of truth: the frontend has no
musical logic and calls the shared backend (Service, templates, planner, profile) directly, never the MCP
transport (import-linter contract). Bound to 127.0.0.1 with a per-launch token and Host check. Profile and
settings writes are revision-checked so nothing is overwritten blindly. A Tauri wrapper can reuse the same
static files if signed native installers are needed. See `docs/COMPANION.md`.

## D25 — Tool profiles, audition outside plans, automation as clip envelopes, optional audio package (Nov 2026)
Tools are grouped in `aca/mcp/catalog.py` and annotated (read-only, destructive, idempotent, closed-world).
Three profiles: essentials (25), standard (40, under the tool limits some clients have) and full (all, the
default), chosen by `--profile`, `ACA_TOOL_PROFILE` or `tool_profile` in the producer profile; every profile
keeps approve, status and undo. Audition (launch/stop) changes playback only, so it runs directly, without a
plan, and reads the playing state back. Transition automation is written as Session clip envelopes (the only
automation the LOM exposes), planned and undoable; Arrangement placement copies Session clips with
`duplicate_clip_to_arrangement`, never overlaps existing material, and is undone with `Track.delete_clip`.
Each of these is gated by an `api_probe` of the running Live and stays unverified until a live run. Audio
analysis ships as a separate optional package (`packages/aca-audio`, numpy) discovered through the
`aca.audio_analyzers` entry point: loudness per ITU-R BS.1770-4 / EBU R128 and band energy of exported WAV
files; without it, analyze_audio still says what is missing. One-command install is `uvx --from git+…`; PyPI
publishing is left to the owner.

## D26 — Trim for a public release: 49 tools, one genre system, smaller Remote Script (Nov 2026)
Overlapping tools were merged so a client sees one way to do each thing: four generate_* tools and the two
pattern tools became `generate_part` (pattern library as the single source); three variation tools became
`vary_clip` (preview, new slot, or in place with undo; the selected clip by default); analysis tools folded into
`diagnose_project` (with next steps) and Live concepts into `get_lesson`; tempo and meter into `set_song` (with
key); template storage into `save_template`; capability and track listings into `get_session_context` and
`get_track_details`. 76 tools became 49 (essentials 18, standard 33). The genre guides (7 genres) and the
built-in v1 templates were retired: their knowledge lives in the style library and the v2 templates, and their
build specs are kept as test fixtures for the engine; v1 files saved by producers still load. The Remote
Script dropped 30 upstream commands and helpers nothing used (3519 → 2208 lines, script 1.13). Per-response
socket logging moved to DEBUG. CI runs the tests on macOS, Windows and Linux.


## D27 — Musical performance layer: voicing, shared feel, phrasing, ensemble, parts fitted to the set (Nov 2026)
The first full test in Live (a reggae fusion track, 12 Nov 2026) built correctly but showed drafts that read as
machine-made: chords placed tone by tone near a centre (Dmaj7 as A-C#-D-F#, a half step at the bottom), every
bar of a clip identical, flat velocities, swing on the drums only, two comping parts on the same off-beats, and
an organ the words asked for dropped because the keys role was already taken by the Rhodes. Decisions:
- **Voicing is its own pure module** (`theory/voicing.py`): low-interval limits, no minor-second neighbours,
  third and seventh always kept, root dropped first over a bass (rootless), fifth next; the progression is
  voiced as a whole (dynamic programming, loop back included) with a smooth top voice. Both generators use it.
- **One feel per piece** (`rhythm/feel.py`): swing is a time warp of every note's start and end, defined so the
  existing 0..1 values keep their meaning (1 = triplet, shown as a drum-machine percentage); the unit is a
  sixteenth or, for jazz, an eighth. Every part of a plan swings with the drums. Humanisation moves notes that
  start together as one, keeps beats anchored to the meter's pulse (dotted quarters in 6/8, eighths in 7/8)
  and drifts per bar instead of jittering. Same-pitch overlaps are trimmed; hits closer than a flam merge.
- **Phrases, not tiles**: the pattern library closes every 4-bar phrase with an answer variation (patterns can
  name their answer, or none: the son clave must never flip); the creative engine closes phrases idiomatically
  (bass pickup into the next root, skank "chk-a", bubble breath, push into the next chord), drums add a soft
  pickup, hats get metric accents and phrases a small velocity arc. `phrase=loop` keeps the old behaviour.
- **Ensemble before parts**: comping styles declare the rhythmic slots they occupy and a later part that would
  double an earlier one moves to its complement; the genre's own idiom asked for in words keeps its style first
  (an organ in reggae plays the bubble). Each harmony style has its register; calm sections thin busy comping;
  harmony steps back under a melody; the lead moves up an octave when it would sit under the chords; bass roots
  move to the nearest octave inside a window.
- **Instruments named for one role get a track each** (Rhodes and organ), with Spanish aliases.
- **generate_part fits the set**: with Live connected and key or progression left empty it uses the song's key
  and each scene's chords (from its chords/keys/pad track, then the bass), writes one clip per scene in a single
  plan (`scenes=[...]` or `"all"`), sized to the scene, lighter in intros and verses, with a fill before a bigger
  section, never over an occupied slot, and can load a chosen instrument on a new track.
Patterns and styles stay drafts: the rules are what a player does without thinking; whether it sounds good is
still decided by ear (D12).

## D28 — Latin and Caribbean styles, written percussion, two new templates (Nov 2026)
The style library knew reggaeton, bossa nova and a thin cumbia; the owner works in Latin and Caribbean music.
Added subgenres: salsa (son clave 3-2, tumbao, montuno, bongo bell and conga tumbao, no drum kit), bolero
(requinto arpeggios, soft bongó and maracas, sevenths), bachata (güira, bongó, anticipated bass, requinto),
a rebuilt cumbia (guacharaca, llamador, swaying bass, off-beat comp), and in reggae, ska (upstrokes, walking
bass, horns) and rocksteady. To express them: percussion layers can be written as step strings over several
bars (the son clave is not euclidean), subgenres can drop a family role with `null`, kicks gain `half_note`,
harmony gains `three_chord` and `latin_minor` grammars, and the pattern library gains tones for arpeggios that
follow the led voicing (`v1`..`v9`), the anticipated next root (`next_root`) and the fifth below (`low_fifth`).
The library's son clave pattern had six hits; it now has five, in both directions. New templates: cumbia and
salsa/son; reggae fusion's organ now plays the bubble pattern. Walking bass lines were rewritten to put chord
tones on strong beats, and the hook melody keeps its contour across chord changes. Names are spelled for the key.
All of it is draft until reviewed by ear (D12); the montuno in particular is a one-bar approximation, not a
guajeo written against the clave.

## D29 — Drum voices are mapped to the kit's real pads; the build loads what the preview named (Nov 2026)
Building the cumbia template on Live 11.3.22 showed that Live's kits do not follow General MIDI: on the
Percussion Core Kit the "kick" and "rim" notes played a conga and a clave, and the conga and güiro notes landed
on empty pads (the llamador and güiro tracks were silent). Remote Script 1.14 adds a read-only `get_drum_pads`
(pad note and name). `aca.devices.drum_map` maps each abstract voice to the best-named pad (with fallbacks: the
guacharaca plays on a güiro, else a cabasa, shaker, egg or maracas); a voice no pad can play is left out and
reported, never played on whatever sound sits on its GM note. Layouts read from Live are recorded in
`data/devices/kits.json` (only kits actually read, with where); templates and `build_from_idea` use them at
planning time so the preview names the pads, and `generate_part` reads the pads of an existing track directly.
The same test showed the template build re-resolving devices with a looser search than the preview (the preview
chose Basic Silk Horns, the build loaded "Accordion Unisono Pad"): build steps now carry only the resolved device.
The cumbia template's Bombo uses the 808 Core Kit (the Percussion Core Kit has no kick).

## D30 — Drum clips are fitted to the loaded kit inside the build plan (Dec 2026)
D29's recorded layouts only helped kits someone had already read; any other kit (the reggae Selectah Kit was one)
still got General MIDI notes on the wrong or empty pads. Builds now add a `drums.fit_pads` step after a kit is
loaded and its clips are written: the operation engine reads the pads Live reports, moves each voice to the pad
named for it (device knowledge, not a musical decision: timing and velocity are untouched), and verifies the
clips by reading them back. It runs in the same plan, so a failure rolls back with the build, and with an older
Remote Script it reports that the notes stayed General MIDI instead of failing. Recorded layouts now only let the
preview say in advance where each voice goes; nothing is remapped at planning time (remapping twice would misread
pad notes as General MIDI). A voice with no pad of its own falls back to the nearest family: the one drop's rim
plays on a snare rather than disappearing.

## D31 — The default tool profile is standard (Dec 2026)
Without `--profile`, `ACA_TOOL_PROFILE` or `tool_profile`, the server now offers the standard profile (34
tools) instead of full (50). Install docs, the MCP Registry entry and the Claude Desktop bundle already
recommended standard; Glama's tool-definition score marked 50 tools as too many for a model to choose well
from. Nothing is removed: `--profile full` (or `ACA_TOOL_PROFILE=full`) offers every tool, and every profile
keeps approve, status and undo. Supersedes the "full is the default" part of D25.
