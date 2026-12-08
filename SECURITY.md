# Security

## Reporting a vulnerability

Please report security problems privately through GitHub: **Security → Report a vulnerability** on this
repository (a private security advisory). Do not open a public issue for them. Include what you found, how
to reproduce it, and the versions involved (`cadence --check` prints them). You will get
an answer within a few days; fixes are released as soon as they are verified.

## How Cadence is built to be safe

- **Local only.** The Remote Script inside Live listens on `127.0.0.1:9877`. Binding another interface needs
  `ACA_LIVE_HOST` set on purpose; don't, unless both machines are on a network you trust.
- **Authenticated socket.** The installer writes a random bridge token next to the Remote Script and in the
  user data folder (owner-only permissions on macOS and Linux; per-user folders on Windows). The script refuses every request
  without it, compared in constant time. `cadence-install --rotate-token` replaces it (then restart
  Live).
- **Companion app.** Binds to `127.0.0.1`, accepts only `127.0.0.1`/`localhost` as Host (no DNS rebinding),
  and every API call needs the per-launch key passed in the URL fragment (never sent to a server).
- **No code from models.** The server never evaluates or executes model output. Musical generation is
  deterministic Python; tools take structured arguments and are validated before anything reaches Live.
- **Approval and undo.** Changes to Live are plans that wait for approval (per the producer's mode);
  deletions always need `confirm=true`. Every step is read back from Live, and undo restores what a plan
  changed.
- **Files.** Template import reads only `.json` files of at most 2 MB; exports go to the app's own data
  folder; the set's folder is never reported (only its file name).
- **No telemetry.** No analytics, no network calls of its own. Your MCP client may send tool results to its
  model provider; that is between you and the client.

## Supported versions

Only the latest release on `main` gets security fixes during the beta.
