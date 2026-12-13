# Contributing to Cadence

Thanks for helping. Cadence is a music production assistant for Ableton Live; its value is the musical layer
(styles, theory, patterns, voicing, feel), built on a reliable, verified bridge to Live.

## Ways to help

- **Test on a setup we haven't verified**: Live 12, Windows, Intro or Standard editions. Run
  `cadence --check`, build a template, and open an issue with what happened.
- **Listen.** Generated material is a draft until someone reviews it by ear. Tell us which pattern or style
  sounds wrong, and why (feel, voicing, register, idiom).
- **Add knowledge**: a style (`src/aca/data/styles/*.json`), a pattern (`src/aca/data/patterns/*.json`), a
  template (`src/aca/data/template_library/`), or a kit's pad layout read from Live
  (`src/aca/data/devices/kits.json`, via the Remote Script's `get_drum_pads`).
- **Fix bugs** and improve the docs (English and Spanish guides live in `docs/guide/`).

## Development setup

```bash
git clone https://github.com/jefgmz/ableton-cadence.git
cd ableton-cadence
uv sync
./scripts/check.sh          # tests, pyright strict, layer rules: must pass before a pull request
```

No Live is needed for the test suite: the Remote Script is tested against fake Live objects and the server
against a fake adapter that mimics behaviour verified in real Live.

## Ground rules

Read [CLAUDE.md](CLAUDE.md) (it is the contributor guide for people and for coding assistants alike) and
[docs/DECISIONS.md](docs/DECISIONS.md). The short version:

1. **Never invent Live capabilities.** If Live's API can't do it, say so; record verified behaviour in
   `docs/LIVE_API_NOTES.md` with the Live version and OS it was verified on.
2. **Never report success without reading Live back**, and never overwrite or delete the producer's work
   without explicit confirmation.
3. **Native devices first.** Every style must work with the devices Live itself ships; packs and plugins are
   optional upgrades, and a substitution is always shown before building.
4. **Deterministic, seeded generation.** No model calls inside the server.
5. **Musical quality.** Valid MIDI is not good MIDI: automated checks are necessary, never sufficient.
6. **The Remote Script stays Python 3.7-compatible** (Live 11 embeds 3.7). After editing it, copy it to the
   bundled copy (a test enforces they match) and bump `SCRIPT_VERSION` with `EXPECTED_REMOTE_SCRIPT_VERSION`
   when the command surface changes.
7. Changing generation changes `tests/fixtures/midi/`: regenerate with `scripts/make_midi_fixtures.py` and
   listen to the difference before committing.

## Pull requests

`main` is protected: a pull request merges only when CI passes on Linux and Windows (Python 3.10 and 3.13) and
macOS (Python 3.13): tests, pyright strict, layer rules and the Remote Script's Python 3.7 check. Dependabot
opens weekly update PRs and CodeQL scans every change for security issues. Keep pull requests focused, explain
*why* in the description, add tests for behaviour, and update the docs a change touches. By contributing you
agree your work is released under the [MIT License](LICENSE).

## Releasing (maintainers)

1. Update the version in `pyproject.toml` and in both places in `server.json`, and add the release to
   `CHANGELOG.md`.
2. Run `./scripts/check.sh`, commit, then tag and push: `git tag v0.1.1 && git push origin v0.1.1`.
3. The Release workflow tests and builds the package and the Claude Desktop bundle
   (`scripts/build_mcpb.py`), publishes the package to PyPI (Trusted Publishing, no stored token), creates the
   GitHub release with the bundle attached, and publishes `server.json` (PyPI package and bundle) to the official
   MCP Registry with GitHub OIDC. A published version
   cannot be changed: fix mistakes with a new version.

## Conduct

Be kind and constructive. Harassment or discrimination of any kind is not welcome; maintainers may remove
comments or contributors that break this.
