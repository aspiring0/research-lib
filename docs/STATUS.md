# Status

> Keep only what the next session cannot easily recover from Git (≤ 50 lines).
> Replace outdated details. Leave unused sections empty.

## Current focus

`v0.4.0` documentation refresh: researcher-first `README.md` / `README_ZH.md` redesign and `shiftw` doc migration (`AGENTS.md`, `docs/DESIGN.md`, `docs/STATUS.md`, `docs/LESSONS.md`, `scripts/check`). All changes are uncommitted in the working tree.

## Verified

- `/tmp/rlib-check/bin/python scripts/check --strict` — PASS (181 passed, 0 skipped, 0 failed, including real MCP SDK stdio integration; doc budgets, links, and git safety passed).

## Unresolved

- System `/usr/bin/python3` lacks `pytest`; local strict checks require `/tmp/rlib-check/bin/python` (or an editable install with `.[test]`, as in `.github/workflows/ci.yml`).
- Live external scholarly APIs were not exercised during these doc-only edits.

## Next step

Review the unstaged doc changes, then commit and push.
