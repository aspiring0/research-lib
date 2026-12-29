# Status

> Keep only what the next session cannot easily recover from Git (≤ 50 lines).

- **Focus**: `v0.4.0` documentation refresh — `README.md` / `README_ZH.md` researcher-first redesign and `shiftw` Shift-Left doc migration (`AGENTS.md`, `docs/DESIGN.md`, `docs/STATUS.md`, `docs/LESSONS.md`) are in the working tree (uncommitted).
- **Local verification env**: System `python3` lacks `pytest`; run `/tmp/rlib-check/bin/python scripts/check --strict` (Python 3.12 + test extras + MCP SDK 2.4.1, 181 tests including real MCP stdio SDK integration).
- **Unverified / open**:
  - `.github/workflows/ci.yml` is currently deleted in the working tree (removed during `shiftw` update) — decide whether to restore cross-platform GitHub Actions CI before committing.
  - Live external scholarly APIs were not exercised during these doc-only edits (offline test suite only).
- **Next step**: Review the unstaged doc changes and `.github/workflows/ci.yml` deletion, then commit and push.
