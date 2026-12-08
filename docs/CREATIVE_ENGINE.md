# Creative Engine and Music Theory Engine

The musical layer that turns an idea in plain words into a production plan, generated MIDI and
a DAW-neutral build spec. Everything here is pure Python with strict typing (D2, D14), seeded and
deterministic (D11), and independent of Live (layer rules in `pyproject.toml`).

```
idea text ──► intent ──► styles ──► compose / arrange ──► validation ──► planner ──► build spec ──► templates/operations ──► Live
             (words)   (genre      (MIDI parts,         (rule checks,  (Production  (template     (verified, approvable,
                        knowledge)  sections)            draft status)  Plan)        spec)         reversible)
```

## Modules and responsibilities

| Module | Responsibility | Depends on |
|---|---|---|
| `aca.theory.core` | Notes, scales, roman numerals, bar lengths for any meter | — |
| `aca.theory.voicing` | Chord voicing: low-interval limits, no clusters, rootless over a bass, whole-progression voice leading (D27) | — |
| `aca.theory.harmony` | Intervals, 24 chord qualities, inversions, diatonic chords, function (T/S/D) and tension, progression grammars with scoring, explanations | theory.core |
| `aca.rhythm` | Meter-aware grids and metric weight, euclidean rhythms, syncopation, accents, half/double time, displacement, evolving bars, convention-driven drums with phrase pickups | theory |
| `aca.rhythm.feel` | One feel per piece: swing as a time warp (sixteenths or eighths), humanisation that keeps chords together and beats anchored, phrase velocity arc, pocket, overlap trimming (D27) | — |
| `aca.styles` | Genre Knowledge Engine: 18 families / 40 subgenres as JSON (`data/styles/`), subgenre inheritance, text lookup, hybrid blending, user-defined styles, profile validation | theory, rhythm |
| `aca.intent` | Intent Interpreter: deterministic lexicon parser (English and Spanish) → `CreativeIntent`, recording which words set each field and which defaults will be assumed | styles, contracts |
| `aca.compose` | MIDI Generator: tempo/key/progression choice, mode-aware harmony, diatonic extensions, per-role parts (drums, percussion, bass, chords, keys, pad, lead, arp), phrase-built melodies, register fitting, energy and complexity | theory, rhythm, styles, midi |
| `aca.arrange` | Arrangement Engine: genre-specific forms, energy per section, which roles play, and edits (extend, insert, remove, add/remove role, simplify, vary, fit length) | contracts |
| `aca.validation` | Musical Validation Engine: structure, register, harmony, phrase, groove, density, masking, repetition/variation, energy and form checks | compose, rhythm, styles |
| `aca.planner` | Production Plan Generator: intent → `ProductionPlan` (musical decisions, explanations, assumptions, validation) → build spec; MIDI export | all of the above |
| `aca.midi.smf` | Dependency-free Standard MIDI File writer and reader | — |

Musical contracts live in `aca.contracts.music` (`CreativeIntent`, `ProductionPlan`, `SectionPlan`,
`TrackPlan`, `MidiPattern`, `DeviceRequirement`, ...). Times are beats (quarter notes).

## Intent is separate from DAW instructions
1. **Intent** (`CreativeIntent`): what was asked, plus `inferred_from` and `assumptions`.
2. **Plan** (`ProductionPlan`): musical decisions only: style, tempo, meter, key, progression and chord
   names, sections with energy and roles, tracks with sound requirements and clips, production
   notes, explanations, validation. No Live indices, no commands.
3. **Build spec** (`planner.to_build_spec`): a template spec with `notes` parts per section. The existing
   template engine and operation engine turn it into verified, approvable Live operations.

## Genre knowledge
Each profile holds tempo range and typical tempo, meter, rhythm conventions (kick rule, snare rule,
hat density, open-hat offbeats, swing, feel, euclidean percussion layers), roles (preferred native
sounds first, then the native device floor, plus the pattern style), harmony (grammar, scales,
extensions, bars per chord), arrangement form and section length, production techniques, and
subgenres that override only what differs.

Families: electronic, house (deep, tech, progressive, melodic), techno (minimal, melodic, dub, hard),
hip-hop (trap, lofi, drill), R&B (neo-soul), pop (synth-pop, ballad, dance-pop), rock (punk, indie),
reggae (steppers, dub, lovers rock, reggae fusion, ska, rocksteady), dancehall, afrobeat (afrobeats, classic), afro house,
latin (reggaeton, bossa nova, cumbia, salsa, bolero, bachata), jazz (modal, jazz-funk), funk, soul, ambient (ambient techno),
cinematic (dark, epic trailer), experimental (IDM, glitch).

**Hybrids** (`styles.blend`): the first style keeps its groove skeleton; the second colors it by a
weight (tempo interpolated within the overlap, swing interpolated, percussion layers combined, the
richer extensions kept; at weight ≥ 0.5 the second style's harmony grammar and sounds lead).

**User-defined styles**: drop a JSON file into `<data dir>/styles/`. `{"id": "jungle_dub", "name":
"Jungle dub", "base": "reggae", "tempo": {...}, "rhythm": {...}}` inherits everything else from the
base. Invalid files are reported by `list_styles` and never loaded.

**Written percussion and dropped roles**: a percussion layer is either euclidean (`hits`, `rotation`) or
written out (`steps`, any number of bars: the son clave is not euclidean). A subgenre can remove a family
role with `null` (salsa and bolero have no drum kit; the percussion is the groove).

## Harmony
Progressions are walks over a functional grammar (T → S → D), sampled several times per seed and
scored (predominant → dominant motion, variety, loop turnaround, few tonic returns, no stray
diminished chords). Modes are respected: the grammar adapts to the key's mode (dorian's IV is major,
lydian uses II), pentatonic and blues keys harmonize with their parent scale, and any chord whose
notes fall outside the mode is respelled to the mode's own chord on that degree. Allowed on purpose:
borrowed chords (`bVII`, `bII`, ...) and the minor key's major dominant. Sevenths and ninths are
stacked diatonically (Cmaj7 in C major, not C7). Latin and Caribbean popular forms use `three_chord`
(I, IV, V7, sometimes vi or ii) and `latin_minor` (i, iv, VI, V7), never a stray vii° or iii. Chord and key
names are spelled for the key (Bbmaj7 in F major, not A#maj7).

## Melody
Phrases follow question and answer: A ends open on a chord tone, A′ repeats A's rhythm and closes on
the tonic, B brings a new rhythm, A″ returns. Strong beats take chord tones, weak beats move by step,
the contour rises then falls, leaps over a fourth are followed by a step back, and each phrase
leaves a breath before the next.

## Performance: voicing, feel, phrases, ensemble (D27)
- **Voicing**: chords are voiced as a progression, not one by one: smallest total motion (loop included),
  smooth top voice, no minor-second neighbours, low-interval limits, rootless over a bass, third and seventh
  always kept. Pads spread (drop 2); comping stays close.
- **Feel**: the style's swing applies to every part, not only the drums (otherwise hats and keys flam). Jazz
  swings eighths, everything else sixteenths. Humanisation moves a chord as one hand, never moves a beat, and
  leans per bar. Styles can set a pocket per role (reggae's skank sits a little behind).
- **Phrases**: every 4-bar phrase ends the way players end one: the bass walks into the next root, the skank
  doubles its last stab, the bubble and double skank breathe, pulses push into the next chord, the drummer
  adds a soft pickup. Hats lean on the beat; each phrase has a small velocity arc.
- **Ensemble**: parts are chosen together. Comping styles that would land on the same off-beats are moved to a
  complement (the genre's own idiom asked for in words keeps its style: an organ in reggae plays the bubble);
  each harmony style has its register; calm sections thin busy comping; harmony steps back under a melody and
  the lead is moved above the chords when needed. Two instruments named for one role get a track each.

## Validation: necessary, not sufficient
`validation` catches mistakes and convention breaks: notes outside the clip, out-of-register parts,
notes outside key and chord, weak harmony on strong beats, leaps over an octave, repeated-note runs,
phrases without breath, four-on-the-floor kicks missing a beat, a one drop with a kick on beat 1,
swing that never shows on the hats, parts that do not share the piece's swing, clustered or muddy chord
voicings, lead below the chords, bass too close to them, flat energy, and
sections that never change. Every report carries `review_status: draft` and a disclaimer: passing
means the rules hold, not that the music is good. Material stays draft until a producer has listened
(D12, phase 2).

## Copyright and originality
References in an idea ("inspired by …", "like …") are kept as descriptive text and only steer
attributes through the words around them (mood, energy, groove). No melody, lyric, chord sequence,
sample or recording is looked up or reproduced; profiles describe genre conventions, never songs or
artists; generation is rule-based from the style's conventions and the seed. Every plan with
references says so in its explanations.

## Determinism
The same idea, overrides and seed always give the same plan, MIDI and build spec. Without a seed one
is derived from the text. `tests/fixtures/midi/` holds 17 auditionable `.mid` files (with plan
summaries) that the tests regenerate byte for byte; regenerate them on purpose with
`uv run python scripts/make_midi_fixtures.py` and review the diff by ear.

## MCP tools
`interpret_idea`, `list_styles`, `get_style`, `plan_from_idea`, `build_from_idea` (preview, then
`execute_production_plan`), `export_idea_midi`. See `docs/api/MCP_REFERENCE.md`.

## Known limits
- Rule checks cannot hear; nothing here is ear-reviewed yet (phase 2).
- Session View only: one scene per section; clips longer than 8 bars loop in their section.
- The bass/chord/lead idiom renderers are written for x/4 meters; other meters use generic
  meter-aware renderers that are plainer.
- Per-section character words ("atmospheric intro", "emotional breakdown") are parsed into section
  kinds but do not yet change the section's sound beyond energy and roles (phase 3).
- Not yet run against Live with `build_from_idea`; tested through the fake adapter.
