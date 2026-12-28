# Changelog

All notable changes to ResearchLib are documented in this file.

## [0.4.0] - 2026-12-28

### Added
- `rlib mcp` command group (`install`, `uninstall`, `config`, `prompt`, `status`, `serve`) for one-command MCP setup across Claude Code, Claude Desktop, Codex, Antigravity (`agy`), and Cursor.
- `rlib setup` interactive/scriptable API key wizard saving `OPENALEX_API_KEY`, `CONTACT_EMAIL`, and `NCBI_API_KEY` atomically (`0600`) to `~/.config/researchlib/.env` for both CLI and MCP.
- MIT `LICENSE`, GitHub Actions CI, `CONTRIBUTING.md`, and split reference documentation (`docs/CLI.md`, `docs/MCP.md`, `docs/CONFIGURATION.md`).
- Generic cross-disciplinary example presets in `config/watchlists.yml`.

### Fixed
- Single-token author matching for short given names and compound surnames (e.g., `luis`, `li`, `Rodriguez`).
- PubMed single-token `[AU]` queries now stay unquoted so standard `LastName Initials` records match.
- Crossref `sort="recent"` and `track_venues` now use `offset` pagination instead of cursor+sort (`400` fix).
- Fast-fail cooldown on long upstream `Retry-After` (429/503), `min_interval`-aware arXiv 429 backoff, and quick-mode pagination/time-budget early stops.

## [0.3.0]

- Seven stateless MCP tools (`search_papers`, `get_papers`, `get_related_papers`, `track_venues`, `track_preprints`, `track_watchlist`, `list_config`) plus matching CLI and interactive terminal wizard (`rlib`).
- Five live scholarly sources in parallel: OpenAlex, Europe PMC, PubMed, Crossref, and arXiv.
- Query-aware Boolean AST ranking (`sort="balanced"` default, `sort="relevance"`, `sort="recent"`, `sort="citations"`) with multi-source deduplication and transparent failure/coverage reporting.
