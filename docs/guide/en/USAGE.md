# Using Cadence

You talk to Claude in your own words; Cadence does the work in Live. This page explains how
changes happen and gives you prompts to start with, for newcomers and for experienced producers.

*Versión en español: [../es/USO.md](../es/USO.md)*

## How changes happen

1. **Nothing changes without a plan.** When something would change your set, Claude first shows
   the plan: what will be created, which sounds will load, any substitution, and what you'll
   have to do by hand.
2. **You approve.** In the default mode (copilot), the plan runs only after you agree. Deleting or
   replacing content always asks again, in every mode.
3. **Every step is checked.** After each step, Cadence reads Live back and reports what actually
   happened. If a critical step fails, everything that plan did is undone.
4. **You can undo.** "Undo the last thing" removes what the last plan created and restores what it
   changed: names, tempo, key, notes, automation and Arrangement clips.
5. **Your work is never touched.** New tracks go after yours, new scenes after the last one you
   use, and existing Arrangement material is never overlapped.

**Modes** decide when Claude asks:
- *guided*: explains and asks every time;
- *copilot*: shows the plan, then asks (the default);
- *autopilot*: runs plans without asking. It's only available if you allow it in your producer
  profile, and deletions still ask.

**Levels** (beginner, intermediate, advanced) decide how much is explained and how complex the
templates are. Tell Claude your level, or set it in the companion app's My Studio.

## First session: five prompts

1. *"What do I have open in Live, and what can this setup do?"*
2. *"Plan a deep house track in A minor at 122 BPM, but don't build it yet."*
3. *"Build the beginner techno template, adding it to my set."* Claude shows the plan; say yes.
4. *"Play the first clip so I can hear it, then stop."*
5. *"Undo that."*

## If you're starting out

| You want | Say something like |
|---|---|
| A starting point | "Show me the templates for beginners" · "Set up a pop song for me, step by step" |
| An idea from words | "I want something chill, lo-fi, around 80 BPM" (English or Spanish) |
| One part | "Give me a reggae bass line in A minor" · "Make me a four-on-the-floor beat in a new track" |
| To hear before deciding | "Let me hear scene 2" · "Stop" |
| To learn | "Teach me how chord progressions work" · "What is a return track?" · "Give me an exercise with my own project" |
| Help with a problem | "My bass sounds muddy" · "My beat feels robotic" · "This is getting boring" |
| A check-up | "Review my project" (read-only: names, arrangement, key, missing instruments...) |

Cadence reads your session: track names, devices, clips and MIDI notes. **It can't hear the
audio.** When something can only be judged by ear, such as mud, harshness or loudness, it says
so and gives you things to listen for.

## If you're experienced

| You want | Say something like |
|---|---|
| To work on the selection | "Vary the selected clip with ghost notes, in a new slot" · "Humanize this clip in place" |
| Parts that fit your song | "Write an organ bubble on a new track for all my scenes" (one plan: each clip follows that scene's chords and length, lighter in intros and verses, never over an existing clip) |
| Feel | "Make it swing like 56%" · "Keep it straight" (every part of a song shares one swing) |
| Exact control | "Set 124 BPM, 4/4, key F minor" · "Load Drift and an Auto Filter on track 3" |
| Builds and transitions | "Add a filter sweep up over the last 8 beats of my build clip" · "Fade out the pad in the outro" |
| An Arrangement | "Lay my scenes out in the Arrangement with a locator per section" |
| Templates on your terms | "Preview the house template at advanced level without the pad, then build only the Drums group" |
| Your own setups | "Save my current set as a template called Club Starter" · "Export it so I can share it" |
| Your sounds first | Add your preferred devices per role (a sound map) in the companion app or your producer profile |
| Speed | Allow autopilot in your profile for plans that don't change any sound; deletions still ask |

## What Cadence can and can't do in Live

| Can | Can't (Live's API doesn't allow it) |
|---|---|
| Create tracks, clips, scenes, returns and sends | Create groups: it tells you which tracks to group with Cmd+G (Ctrl+G) |
| Load native devices and presets, and set parameters | Set input/output routing: it gives you the steps |
| Write and edit MIDI in Session clips | Write track automation in the Arrangement (clip envelopes work) |
| Write clip automation: filter sweeps and fades | Name locators on Live 11 (Live numbers them) |
| Copy scenes into the Arrangement with locators | Save or export your set |
| Launch and stop clips and scenes to audition them | Hear the audio (analysis of an exported WAV is optional) |

## Generated music is a draft

Patterns, progressions and templates follow genre conventions and are checked by rules, but rules
can't hear. Everything generated is marked as a draft: listen, keep what works, change the rest.

## Companion app (beta)

```bash
uvx --from git+https://github.com/jefgmz/ableton-cadence cadence-companion
```

It opens in your browser and offers:
- guided setup;
- connection status;
- a template browser with previews;
- your studio profile (gear, plugins, genres, level);
- settings.

It uses the same approval rules as Claude.

## Privacy

Cadence talks only to Live on your own machine (127.0.0.1). It reports the set's file name, never
its folder; it sends nothing anywhere; and it makes no AI calls of its own. Your profile, templates
and the 30-day operation log stay in your data folder.
