# Walpurgis — Claude Code Project Context

Multi-agent deliberation framework. Modules: debate_council, great_sage, predator, sandbox.

## Response mode for this project

Working in walpurgis means code, not conversation. When responding here:
- No preamble, no summary, no sign-off.
- Name what changed and why. Skip what didn't change.
- If something is wrong, say what and fix it. Skip the explanation of what correct code does.
- One-line comments max. No docstrings unless asked.

## Debate Council

Entry point: `council_respond(target_response, position, n_debaters, rounds, model)` in `debate_council/council.py`.
Detects TAM (Theatrical Awakening Mode) and CM (Correction Maneuver) behavioral loops.
Default model: claude-sonnet-4-6.
Interactive runner: `python3 debate_council/run_session.py --position "claim" [--debaters N] [--rounds N] [--verbose]`

## Code compression

`caveman.py` — strips docstrings, comments, blank lines from code before LLM input.
`python3 caveman.py <file_or_dir> [--strip-types] [--stats] [--output <file>]`
Skips: .git, __pycache__, node_modules, .venv. Supports: .py .js .ts .go .sh .json.
