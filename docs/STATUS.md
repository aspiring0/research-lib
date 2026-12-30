# Status

> Keep only what the next session cannot easily recover from Git (≤ 50 lines).
> Replace outdated details. Leave unused sections empty.

## Current focus

Ergonomic watchlist creation and management across MCP (`manage_watchlist`, 8th MCP tool), CLI (`rlib watchlists add/show/remove/path`, `rlib watch --save`), and interactive TTY wizard, with atomic `~/.config/researchlib/watchlists.yml` writes and overwrite protection. All changes are uncommitted in the working tree.

## Verified

- `/tmp/rlib-check/bin/python scripts/check --strict` — PASS (187 passed, 0 skipped, 0 failed, including real MCP SDK stdio integration for all 8 tools; doc budgets, links, and git safety passed).

## Unresolved

- System `/usr/bin/python3` lacks `pytest`; local strict checks require `/tmp/rlib-check/bin/python` (or an editable install with `.[test]`, as in `.github/workflows/ci.yml`).
- Live external scholarly APIs were not exercised during these offline/config-management changes.

## Next step

Review the working tree changes, then commit and push.
