# Status

- DevRail is active (`.githooks/pre-commit`, `scripts/check`). Run `./scripts/check --strict` with test dependencies installed.
- Website installer (`https://senmao.org/rlib.py`) is published and verified identical to `scripts/install.py`.
- Local environment lacks `pytest` and runtime/test dependencies; `./scripts/check` currently reports `PARTIAL` (skips `pytest`).
- Real MCP SDK integration, live provider APIs, and an end-to-end online install (`rlib` / `rlib-mcp` / `rlib update` / `rlib uninstall`) remain unverified.
- Working tree has staged DevRail, installer, config, and docs changes pending commit.
- All four usability proposals in [docs/ROADMAP.md](ROADMAP.md) remain unimplemented.
