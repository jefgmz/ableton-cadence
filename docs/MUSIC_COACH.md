# Music Coach and Project Doctor

Two read-only capabilities built on one picture of the open set:

- **The Project Doctor** inspects the set and returns recommendations, each with its evidence.
- **The Music Coach** teaches at the producer's level and answers questions using that project.

Neither one hears the music. Everything they say is labelled with where it comes from.

```
Live ──(read only: overview, inspect, clip_notes)──► ProjectContext
                                                       │
                ┌──────────────────────────────────────┼──────────────────────┐
         doctor.diagnose                         coach.advise / teach      coach.create
   (recommendations + not_checked)      (considerations, needs_audio,   (explain, improve, demo,
                                          suggestions by level)          exercise: new-track plans)
```

| Module | Role |
|---|---|
| `aca/contracts/coach.py` | `Evidence`, `Recommendation`, `DoctorReport`, `CoachAnswer`, `AudioInput`, `AudioAnalysisResult` |
| `aca/analysis/context.py` | `gather(reader)`: tracks, devices, clips (name, length, MIDI or audio, muted), notes, scenes, roles |
| `aca/analysis/music.py` | Key estimate, chords per bar, Roman numerals, rhythm and register facts (from notes) |
| `aca/analysis/doctor.py` | Project Doctor rules |
| `aca/analysis/audio.py` | Audio analysis port: the extension point for future analyzers. Nothing ships yet |
| `aca/coach/__init__.py` + `data/coach/lessons.json` | Curriculum (24 lessons), level adaptation, contextual guidance |
| `aca/coach/create.py` | Learning through creation |
| `aca/mcp/tools/coach.py` | MCP tools and the `ReadOnlyView` |

## Where every claim comes from

`Evidence.kind` is one of:

| Kind | Meaning |
|---|---|
| `session_metadata` | Read from Live: names, devices, clip slots and lengths, scenes, tempo, mute and solo |
| `midi_content` | Read from MIDI notes |
| `producer_statement` | What the producer said ("my bass sounds muddy") |
| `general_knowledge` | Production practice, not about this project |
| `audio_analysis` | Only from an `AudioAnalysisResult` with `status: completed`. No analyzer ships, so this kind never appears today |

Each recommendation also has a `nature`:
- `technical_fact`: verifiable from the session. Example: "MIDI clips, no instrument".
- `musical_observation`: read from the notes or the structure. Example: "the parts point to A minor", "scene 2 repeats scene 1".
- `creative_suggestion`: a subjective idea. Example: "contrast in density adds energy".

Reports are sorted in that order, then by confidence.

## Project Doctor

`diagnose_project(areas?)` checks four areas.

**Organization**
- Tracks in use that still have Live's default name.
- Duplicate names.
- Empty tracks.
- Exact doubles: the same notes on the same devices.
- Muted tracks that still hold material.
- Many tracks and no groups.
- Families of tracks spread across the list.

**Arrangement**
- Scenes that mix clip lengths.
- Unnamed scenes.
- Scenes that repeat another exactly.
- The same number of parts in every scene.
- A part identical in every scene.
- Parts only ever added, never released.
- One section that is over half of the length.
- Session-only material.
- No locators.

**Musical**
- Tempo and meter.
- Key estimate with confidence.
- Parts that are mostly outside the key.
- Live's Scale setting differing from the notes.
- No part below C3.
- The same progression in every scene.
- Inferred roles, with how each was inferred (name, device, register).

**Technical**
- MIDI clips with no instrument.
- Plugins that expose no parameters (possibly missing).
- Chains longer than 8 devices.
- Soloed tracks.
- Many devices that are usually CPU-heavy. This is a count: CPU load is not readable.
- No returns.

Every recommendation has the same fields:
- the finding and its evidence;
- why it matters;
- a suggestion and the expected benefit;
- a confidence;
- whether it can be automated, and if so, which tool would apply it. Applying it is always a plan that waits for approval.

**What the report lists under `not_checked`:**
- missing media (audio file paths are not readable through this integration);
- Live's own missing-plugin notice;
- CPU and disk load;
- routing;
- every property of sound;
- the content of audio clips;
- anything a failed read left out.

**Read-only.** Analysis gets a `ReadOnlyView` that has `overview`, `inspect` and `clip_notes` and nothing else. The tests check that no operation reaches the adapter and that the set is unchanged.

## Music Coach

### Lessons (`get_lesson`)

There are 24 lessons in three levels.

| Level | Lessons |
|---|---|
| Beginner | Live basics, MIDI and audio, clips and tracks, instruments and effects, drum programming, music theory, chord progressions, song structure, mixing basics |
| Intermediate | Groove, harmonic development, bass and drums, sound selection, transitions, automation, effects chains, mixing techniques |
| Advanced | Routing, resampling, sound design, parallel processing, complex automation, dynamic arrangements, production workflows |

A lesson changes with the producer's level:
- **Above their level:** the lesson starts with prerequisites and shows only the first 3 steps.
- **Below their level:** they get the short version and pointers to deeper lessons.
- **Live open:** the lesson cites their project. For example: "'Drums' has 6 notes per bar, velocities 96-118, 0 ghost notes".

Beginner lessons are tested for plain language: no advanced jargon and short sentences.

### Questions (`ask_coach`)

The question is matched to a symptom (English or Spanish). The symptoms are muddy, harsh, thin, boring, stiff, cluttered, weak drop, vocals buried, out of key, CPU and loudness.

The coach then:
1. Finds the track the question is about, by name, then by role.
2. Reads that track's role, instrument and effect chain, its note range, overlapping notes, other parts in the same register in the same scenes, and the arrangement density.
3. Returns three things, kept separate:
   - **`considerations`**: what it read, each with evidence.
   - **`needs_audio`**: what only listening or an audio analyzer could confirm.
   - **`suggestions`**: general advice for the producer's level.

Register overlap comes from MIDI pitches and is reported as a fact. Whether it masks anything is labelled an audio question.

### Learning through creation

| Tool | What it does |
|---|---|
| `explain_pattern` | Explains your clip or a library pattern in words for your level (beats, off-beats, syncopation, velocities, ghost notes, chords, range) |
| `vary_clip` (groove_ kinds) | Improved notes and what changed: accents, ghost notes, swing, humanize (beats stay anchored) or a variation with a fill; as a preview, a copy in a new slot, or in place with undo |
| `explain_progression` | Each chord's notes, job and tension, from your words or read from a clip. Beginner: home / moving away / tension. Advanced: common tones and voice leading |
| `teach_transition` | Build, fill, breakdown, drop, riser or filter sweep, with demo clips where it can make them. Breakdown and drop advice uses your busiest scene |
| `create_exercise` | An exercise built from your material (groove, harmony in your key, arrangement contrast), with a check to pass |

With `create_in_live=true`, the example is created as a plan that only adds one new track with clips. It waits for approval. Your clips are copied, never modified.

## Audio analysis (roadmap)

`aca.analysis.audio` defines the `AudioAnalyzer` protocol (`name`, `kinds`, `analyze(AudioInput, kind)`) and a registry. `request(kind, audio)` returns `unavailable` with the reason and a way to enable it in any of these cases:
- no analyzer is registered for that kind;
- no audio was given;
- the file isn't readable audio.

An analyzer that reports `completed` with no measurements is turned into `failed`, so empty results never become claims. `analyze_audio` exposes this, and today it always explains what is missing.

The system never claims spectral, loudness, phase, masking, transient or mix analysis until a real analyzer has actually received suitable audio.

A future analyzer would read an exported WAV, through `AudioInput`, with a library such as numpy or soundfile in its own optional package. It would register itself at startup. The coach would then add its results as `audio_analysis` evidence.

## Limitations

- **No sound is judged.** Tone, loudness, masking, phase, stereo image, transients and balance are out of reach.
- **Keys and chords are estimates from MIDI notes.** Audio clips, samples and drum tuning are ignored. Relative keys (C major / A minor) share their notes; the opening bass note is the tie-breaker, and confidence is capped at medium.
- **Roles are guesses** from names, devices and register, and each guess is labelled.
- **Not read:** routing, sends, automation, clip envelopes, warp markers and Arrangement clip contents. Arrangement clips are only counted.
- **Large sets are read partially.** At most 256 clips are read; the rest are reported as not checked.
- **Rules are general practice.** Creative suggestions are opinions and are labelled as such.
- **Tested with the fake adapter.** The live check of these tools is listed in the ROADMAP.
