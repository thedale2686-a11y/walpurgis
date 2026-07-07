# Forge

A request -> discover -> propose -> approve -> execute -> report pipeline for
installing or building software on this box. Every request is a JSON record;
nothing runs without a human approving it (unless trust mode is `full_auto`).

## Commands

```
forge request "TEXT" [--channel cli|termly|gdrive]
    Create a request, parse intent, discover install options, build a
    proposal, save it as "proposed", and print the id + proposal text.
    If trust mode is full_auto, executes immediately and prints the report.

forge approve <id>
    Approve a "proposed" request and execute it synchronously. Prints report.

forge deny <id> [reason]
    Mark a request "denied". Exit code 1.

forge show <id>
    Pretty-print the full JSON record for a request.

forge list [--status STATUS] [-n N]
    Table of id, status, first 60 chars of the request text.

forge trust
    Print the current trust mode and how to change it.
```

`<id>` accepts the full id or any unambiguous substring (prefix or suffix).

## Request JSON schema

```
{
  "id": "REQ-20260705-143012-ab12",
  "created": "iso timestamp",
  "channel": "cli",
  "request_text": "...",
  "intent": {"summary": "...", "candidates": ["..."]},
  "discovery": [
    {"source": "installed|apt|pip|npm", "name": "...", "found": true, "detail": "..."}
  ],
  "proposal": {
    "action": "already_installed|install_apt|install_pip|install_npm|build_python",
    "command": ["argv", "..."] | null,
    "build_spec": "..." | null,
    "text": "human-readable summary + approve/deny instructions"
  },
  "status": "proposed|approved|denied|executing|done|failed",
  "history": [{"ts": "...", "event": "...", "detail": "..."}],
  "result": {"ok": true, "report": "...", "artifacts": ["paths"]} | null
}
```

Records live at `/home/dale/.agy/data/forge/requests/<id>.json`.
Successful `build_python` outputs land at
`/home/dale/.agy/data/forge/built/<slug>/`.

## Trust mode

Controlled by `FORGE_TRUST_MODE` in `/home/dale/.agy/core/.env`.

- `ask` (default): every request needs an explicit `forge approve <id>`.
- `full_auto`: `forge request` executes immediately after proposing.

Any other value, or the variable being unset, is treated as `ask`.

## Security model

- **No direct execution of LLM-generated code.** The only place generated
  scripts run is `run_sandboxed_code()` from `~/.agy/core/agyd.py`, which
  wipes environment secrets, applies CPU/memory/fd/process ulimits, and
  enforces a wall-clock timeout in a throwaway cwd.
- **No auto-deploy.** Forge never sets `auto_deploy=True` and never
  copies generated code into system paths or `~/.agy/sandbox_pending`.
  Validated builds only ever land in `BUILT_DIR` above, for Dale to review.
- **No shell strings.** Every package-manager invocation (`apt-get`, `pip`,
  `npm`) is built as an argv list and run with `shell=False`.
- **Package names are validated** against `^[A-Za-z0-9][A-Za-z0-9._+-]*$`
  before they are ever discovered or placed into a command.
- **apt installs need real sudo.** `install_apt` first probes `sudo -n true`;
  if that fails (password required), it does not prompt or hang — it reports
  the exact manual command for Dale to run himself.
- **Circuit breaker on builds.** The `build_python` generation loop retries
  up to 3 times; if the same normalized error signature repeats, it stops
  immediately instead of burning further LLM calls on a stuck approach.

## Files

- `config.py` — env loading, trust mode, path/regex constants.
- `store.py` — request record persistence (JSON files).
- `discovery.py` — intent parsing (via `call_llm`), apt/pip/npm/installed
  checks, proposal builder.
- `executor.py` — install execution and the sandboxed build-and-validate loop.
- `cli.py` — argparse entry point (`python -m forge.cli`).
- `__main__.py` — lets `python -m forge` work too.
- `/home/dale/bin/forge` — bash wrapper exposing `forge` on PATH.
