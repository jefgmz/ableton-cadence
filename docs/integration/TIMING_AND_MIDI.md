# Time units and MIDI

## Internal unit: the Live beat
All times inside the assistant — note start and duration, clip length, locator positions, loop
points — are **Live beats = quarter notes**, as floats. This is the unit Live's API uses everywhere,
so no conversion happens at the adapter boundary.

| Musical term | In beats | Notes |
|---|---|---|
| quarter note | 1 | |
| eighth / sixteenth / thirty-second | 0.5 / 0.25 / 0.125 | |
| eighth-note triplet | 1/3 | |
| bar | `numerator × 4 / denominator` | 4/4 → 4, 3/4 → 3, **6/8 → 3**, 7/8 → 3.5 (`aca.theory.core.bar_length_beats`) |
| bar *n* (1-based) starts at | `(n − 1) × bar` | e.g. bar 5 in 4/4 = beat 16 |
| step in a 16-step grid | 0.25 | built-in pattern grids are written per 4/4 bar |

Built-in generated patterns are 4/4 only; other meters are accepted for setups without generated parts.

## Notes
| Field | Range | Support |
|---|---|---|
| `pitch` | 0–127 (60 = C3 in Live's naming, middle C) | all |
| `start_time`, `duration` | beats, ≥ 0 and > 0 | all |
| `velocity` | 1–127 | all (rounded to integers on the legacy API) |
| `mute` | bool | all |
| `probability`, `velocity_deviation`, `release_velocity` | 0–1, −127–127, 0–127 | only with Live 11's extended note API; otherwise ignored and reported (`expression_ignored`) |

Modifying notes = replacing a clip's whole note list (`notes.replace`, destructive, needs confirm).
