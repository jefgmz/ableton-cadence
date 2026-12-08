# Universal Template Builder

Templates describe a production setup: groups, tracks, instruments, effects, MIDI patterns,
sections, returns and routing. The builder adapts each template to the producer's experience
level, the complexity they ask for, the Live version they run and the devices they actually
have. Then it shows a preview and builds through the same verified, approvable and reversible
operation engine as every other change.

```
TemplateDoc (JSON, aca.template v2)
   │  customize(doc, options)          level, complexity, partial selection, instrumentation
   ▼
Concrete ── preview(c, env, session) ── structure, devices, missing dependencies, MIDI, manual steps
   │  build_steps(c, env, session, target)
   ▼
engine.plan_build steps ──► operation engine (plan → approval → execute → read-back → undo)
```

| Module | Role |
|---|---|
| `aca/contracts/templates.py` | Schema: `TemplateDoc`, `TrackSpec`, `DeviceSpec`, `ClipSpec`, `SectionSpec`, `GroupSpec`, `ReturnSpec`, `RouteSpec`, `TemplateOptions`, `Preset` |
| `aca/templates/library.py` | Storage: built-in, user, imported and community libraries; validation; v1 upgrade; duplicate, customize, import, export; presets |
| `aca/templates/builder.py` | Customization, MIDI rendering, device resolution per track, preview, compilation, existing-work protection |
| `aca/devices/resolver.py` + `data/devices/catalog.json` | Device requirement resolver and the native device catalog |
| `aca/patterns` + `data/patterns/*.json` | MIDI pattern library |
| `aca/templates/engine.py` | Low-level build spec → steps (unchanged role; v1 sketches) |
| `aca/mcp/tools/templates.py` | MCP tools |

## Template format

A template is plain JSON with `"format": "aca.template"` and `"schema_version": 2`. It is data
only: nothing in it is executed. The required fields are `id`, `name`, `description`, `category`
(`genre` or `workflow`), `tempo` (`bpm` and/or `range`), at least one track and at least one
section. The optional fields are:

- **Musical context:** `genre`, `subgenre`, `mood`, `time_signature`, `key`, `progression`,
  `bars_per_chord`, `swing`, `humanize`, `seed`.
- **Who it's for:** `level` (the default level) and `levels` (the levels it supports).
- **Structure:** `groups`, `returns`, `routing`.
- **Guidance:** `production_notes` and `notes_by_level`.
- **Requirements:** `dependencies` (`min_live_version`, `capabilities`, optional `packs`).
- **Metadata:** `tags`, `author`, `license`, `version` (semver), `derived_from`.

**Tracks** have a `name`, a `role` (drums, bass, keys, vocal… free text), a `type` (midi or audio),
an optional `group`, `color_index`, `tier` and `priority`. They can also carry:

- `instrument`, which is a `DeviceSpec`.
- `effects`, a list of `DeviceSpec`.
- `mixer`, with `volume`, `pan` and `sends` by return name.
- A default `clip`, plus `clips` per section; `null` in `clips` silences the track in that section.
- `arm`, which is turned into a manual step for safety.
- `notes`, an explanation shown to beginners.

**Clips** come in three kinds. A `pattern` clip is a library pattern with a variation, an
optional `voices` filter for split kits, a `voice_map`, `transpose`, `octave`, `center` and
`fill`. A `notes` clip holds literal notes. An `empty` clip is a placeholder. Any clip can be a
`guide`: it is created deactivated, as a reference.

**Device requirements** describe what a track needs, never a specific product:
`{"kind": "instrument", "function": "synth_bass", "character": ["warm"], "preferred": ["…"]}`.
The `preferred` names can be anything, from any manufacturer. None of them is assumed to be
installed.

**Tiers** decide what each complexity includes. Each track, effect, group, return, route and
section has a tier: `minimal`, `standard` or `advanced`. An element appears at its tier and at
every tier above it.

`library.check(doc)` validates the cross-field rules:
- unique names;
- references to groups, returns, sections and tracks;
- pattern existence, variation and role compatibility;
- pattern meter against the template meter;
- MIDI only on MIDI tracks;
- key and progression numerals.

The validator runs on every load, save and import. A bad file is reported, never fatal.

## Levels and complexity

| | Beginner | Intermediate | Advanced |
|---|---|---|---|
| Default tier (tracks, sections, processing) | minimal | standard | advanced |
| MIDI | basic: one variation, no fills | full | full |
| Variation scenes per section | 1 | 2 (`Verse`, `Verse B`) | 3 |
| Notes | track and section explanations | production notes | production and advanced notes |
| Routing | inputs | + standard routes | + sidechain and bus routes |

`TemplateOptions` overrides any of these:
- the level settings: `complexity`, `arrangement`, `processing` (`none` removes every effect and
  return), `midi` (`none` builds scenes and tracks without clips), `groups` and `variations`;
- `max_tracks`, which keeps tracks by priority;
- `only_groups`, `only_tracks` and `only_sections`, for partial builds and building one group;
- `remove_tracks` and `add_tracks`;
- `instrumentation`, a list of preferred devices for a track or role;
- `tempo`, `key`, `progression` and `seed`.

Presets save a template together with its options so they can be reused.

## Device resolution

`resolve(spec, owner, role, env)` works in this order:

1. **Capabilities.** If this integration cannot load devices, the result is `missing`, with the reason.
2. **Candidates, in order.** First the producer's choices (the profile's `sound_map` by track,
   role or function, and per-build `instrumentation`). Then the template's `preferred` names.
   Last, native alternatives from the catalog that do the same `function`, ranked by character
   match. Natives newer than the known Live version are left out: Drift needs 11.3, Meld and Roar
   need 12.
3. **Availability.** Each candidate is checked against an inventory. When Live is connected,
   that is a browser search. Offline, nothing is confirmed: the status is `unconfirmed`, and the
   explanation says so.
4. **Result.** The status is one of:
   - `exact`: the template's first choice;
   - `user_choice`: the producer's own selection;
   - `equivalent`: an alternative the template lists;
   - `different`: a native alternative, with the differences listed (character words it lacks,
     "needs a sample", a general-purpose device);
   - `missing`.

   `different` and non-optional `missing` set `needs_review`. The operation engine also asks for
   approval whenever a substitution changes the character, so nothing is replaced silently.

Editions in the catalog are advisory: they come from product information and are not verified.

## Preview

`preview_template` returns the following, with or without Live:
- the template and the settings it was adapted to;
- the project: tempo, meter, key and progression;
- the structure: groups and their tracks, each with its instrument and effects as resolved;
- the returns;
- the sections and variation scenes, with the tracks that play in each;
- every MIDI clip, with its note count, length and pitch range;
- the device resolutions;
- `missing_dependencies`: `blocking` problems (Live version, capabilities, a non-empty set for
  target `new`), `advisory` problems (substitutions, missing devices, optional packs) and the
  missing devices themselves;
- the manual steps;
- what was left out, and why;
- notes and warnings;
- a readable `text` version of all of this.

## Execution and protection

`build_template` returns a plan that waits for approval according to the mode. Run it with
`execute_production_plan`.

- **`target: "new"`.** The set must be blank: no clips, only Live's default tracks and returns.
  The template's tempo, key and meter are applied. Live's default tracks are left in place.
  Opening a new Live Set is the producer's action; the API cannot do it.
- **`target: "add"`.** Everything is appended after the producer's work: new tracks at the end,
  scenes after the last one in use, and returns reused by name. The set's tempo and key stay
  unless `apply_song_settings=true`.
- **`check_protection` before every build.** The build is refused if any step would delete,
  replace clip content, write into an existing track or scene, or change an existing track. The
  plan contains create operations only. Undo restores the set.
- **Groups and routing are manual steps.** Live's API cannot create groups or set routing in this
  integration. Group tracks are placed next to each other and colored, and the preview says
  exactly which tracks to group with Cmd+G (Ctrl+G on Windows). Inputs, sidechains, resampling
  and bus outputs are written as steps for the producer. Arming is too: arming a track with
  monitoring on can cause feedback, so it is never done automatically.

## MIDI pattern library

There are 43 built-in patterns:
- 13 drums, including 3/4 and 6/8;
- 5 percussion, 9 bass, 8 chords, 3 melody, 2 arp and 3 motif.

Every pattern has at least two variations, and many drum patterns also have a `fill`. Patterns
name no instrument and no key:
- **Drums** are abstract voices on step strings (`X` accent, `x` hit, `o` ghost, `.` rest),
  mapped to General MIDI by default or remapped per track.
- **Melodic roles** use chord tones (`root`, `third`, `fifth`, `seventh`, `octave`, `chord`,
  `approach`) or scale degrees (`sd`), so a pattern follows any key, scale and progression.

Rendering is deterministic per seed. Strong beats stay anchored when the timing is humanized.
Swing delays only the off steps.

Your own patterns go in `<user data dir>/patterns/*.json` and override built-ins that have the
same id. The tool is `generate_part` (no pattern: list; with a pattern: render).

## Storage

| Where | What |
|---|---|
| `data/template_library/{genre,workflow}/*.json` | Built-in v2 templates (10 genre, 8 workflow) |
| your v1 files | Templates saved by earlier versions are upgraded at load (the built-in v1 sketches were retired, D26) |
| `<user templates dir>/*.json` | Your templates. Built-in ids can't be overwritten: duplicate them first |
| `<user templates dir>/community/*.json` | Community templates: validated, read-only, cannot shadow another id |
| `<user templates dir>/presets/*.json` | Saved build options |
| `<user data dir>/exports/templates/` | `export_template` output (never overwritten without `overwrite`) |

`save_template` with `base` and `changes` bumps the minor version and records `derived_from`. A schema version newer
than this code understands is rejected with a clear message.

## The initial templates

The genre templates are electronic production, house, techno, hip-hop/R&B, pop, rock,
reggae/reggae fusion, cumbia, salsa/son and ambient/cinematic. The workflow templates are songwriting, vocal
production, beatmaking (with a split kit), live performance, sound design, mixing preparation,
recording and remix production. They show how flexible the format is; they are not a closed
catalog.

All generated MIDI is `draft` until someone has listened to it (D12). Verified in Live 11.3.22 on
macOS: preview against the real browser, add, partial and new-target builds, each read back operation
by operation and undone (see ROADMAP). Not yet verified on Live 12 or Windows.
