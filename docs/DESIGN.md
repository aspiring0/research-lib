# Design — research-lib

> Describe the system **as it exists today** (`v0.4.0`). Keep only sections that help explain a change.

## Architecture

- `src/researchlib/app.py` — Core stateless application facade (`ResearchLibApp`) shared by MCP and CLI (no MCP SDK dependency).
- `src/researchlib/mcp_server.py` — Thin MCP stdio server (`rlib-mcp`) registering the 8 public MCP tools over `app.py`.
- `src/researchlib/cli.py`, `interactive.py`, `i18n.py`, `formatting.py`, `progress.py` — Typer CLI (`rlib`: `text`, `markdown`, `bibtex`, `json`), bilingual `en`/`zh` localization (`rlib lang`, `--lang`, first-launch interactive language picker persisted to `RESEARCHLIB_LANG` in `.env`), TTY wizard (`questionary`), `rlib setup`/`doctor`, and live completion-order progress.
- `src/researchlib/mcp_clients.py` — MCP client auto-configuration (`rlib mcp install/uninstall/config/prompt/status/serve`) for `claude-code`, `codex`, `agy`, `cursor`, and `claude-desktop`.
- `src/researchlib/maintenance.py`, `scripts/install.py` — Cross-platform zero-sudo installer, `rlib --version`, `rlib update`, and `rlib uninstall` scoped to website-installer releases.
- `src/researchlib/service.py`, `query.py` — Multi-source search orchestration, provider-aware query compilation, date/author/venue/preprint filtering, and coverage reporting.
- `src/researchlib/providers/` — Live adapters (`openalex`, `europe_pmc`, `pubmed`, `crossref`, `arxiv`, `biorxiv`) and shared ID/date helpers (`utils.py`).
- `src/researchlib/merge.py`, `ranking.py`, `models.py` — Conservative cross-ID deduplication (`published_doi` preprint-to-journal linking, citation preservation), local ranking/sorting, and Pydantic models.
- `src/researchlib/details.py`, `related.py` — On-demand metadata/abstract lookup (`get_papers`) and OpenAlex citation neighborhoods (`get_related_papers`).
- `src/researchlib/tracking.py`, `venues.py`, `watchlists.py` — Live journal (OpenAlex multi-ISSN + Crossref supplement), preprint, and explicit watchlist date-window tracking.
- `src/researchlib/http.py`, `config.py` — Rate limits, retry/backoff, `Retry-After` fast-fail cooldown, gzip-safe double-checked in-process TTL cache, and layered YAML/`.env` loading.
- `config/` — Bundled defaults (`default.yaml`, `venues.yml`, `watchlists.yml`), resolved across CWD, `~/.config/researchlib/`, and package defaults (never a stored library).
- `tests/` — Offline unit, contract, 32-case ranking eval, perf benchmark, installer, and real MCP-SDK + stdio integration tests (`pytest -q`).

## Key contracts

### MCP Public Contract (8 Tools)

1. `search_papers(query=None, sources=None, scope="title_abstract", mode="quick", sort=None, limit=10, from_year=None, to_year=None, from_date=None, to_date=None, author=None, author_role="any", author_match="any", venue=None, include_preprints=True, preprint_policy="auto", output="compact")` — accepts `query`, `author` (names/ORCIDs/OpenAlex `A...` IDs, single or list), or both. `sort=None` selects `"balanced"` for topic queries and `"recent"` for author-only queries.
2. `get_papers(identifiers, output="full")` — 1–15 DOI/PMID/OpenAlex/arXiv identifiers; returns verified metadata, available abstracts, and per-ID `invalid`/`not_found`/`unresolved`/`failures`.
3. `get_related_papers(identifier, direction="both", sort="citations", limit=10, from_year=None, output="compact")` — outgoing references and/or incoming citations via OpenAlex, ordered by `citations` or `recent`, preserving independent branch failures and `total`/`has_more`/`complete`.
4. `track_venues(days=7, venues=None, query=None, scope="title_abstract", from_date=None, to_date=None, article_types="articles", limit=20, output="compact")` — resolves journal names via `venues.yml`, raw ISSNs, or OpenAlex `/sources`.
5. `track_preprints(days=7, query=None, scope="title_abstract", sources=None, categories=None, from_date=None, to_date=None, limit=20, output="compact")`
6. `track_watchlist(name, venues=None, scope=None, days=None, from_date=None, to_date=None, limit=None, output="compact")`
7. `manage_watchlist(action, slug, name=None, description=None, query=None, scope=None, venues=None, preprint_sources=None, categories=None, days=None, limit=None, overwrite=False)` — creates, updates, or deletes a user preset in `~/.config/researchlib/watchlists.yml` (seeds bundled defaults on first write; returns `status="conflict"` with `existing` when `overwrite=False`).
8. `list_config(section="all")` — configured `venues`, `watchlists`, and enabled `providers`.

### Outputs, Ranking & CLI

- `compact` omits abstracts, raw payloads, full author lists, and `None` fields while keeping identifiable metadata (`id`, `title`, `first_author`, `journal`, `year`, `published_date`, `citation_count`, IDs, URLs, `sources`, `score`, `abstract_available`). `full` retains nested records and abstracts.
- Displayed `limit` is clamped to `1–100`; `get_papers` accepts `1–15` identifiers. Default search providers: `openalex`, `europe_pmc`, `pubmed`, `crossref`, `arxiv`. Default preprint sources: `arxiv`, `biorxiv`, `medrxiv`.
- Scores are relative ranking signals, never calibrated probabilities. Explicit `sort="relevance"` uses only query-aware Boolean AST topic relevance (`T`) and multi-source rank consensus (`R`).
- `sort="balanced"` ranks within topic tiers using `0.45*T + 0.20*C + 0.15*J + 0.15*F + 0.05*R` (configurable in `config/default.yaml`), caps preprints at `ceil(limit * 0.10)` per tier under `preprint_policy="auto"` (relaxed for `preprint_policy="unrestricted"`, arXiv-only, or explicit `venue="arXiv"`), and may use OpenAlex `rerank=true` (quick), `search.semantic` + recent branches (deep), and one batched `/sources` `2yr_mean_citedness` lookup with local fallback.
- Unified responses report `status` (`ok`, `partial`, `error`, `not_found`, `invalid`), `has_more`, and sanitized per-source `failures`.
- CLI progress follows completion order; merge precedence follows provider registration order with identifiers breaking ties. `search --explain` is text-only; `watch NAME --preview` validates presets offline; `rlib watchlists add/show/remove/path` and `rlib watch --save` manage user presets with overwrite confirmation; `rlib lang [en|zh]` and `--lang` control human-facing CLI/interactive language without altering machine formats (`json`/`bibtex`/`markdown`) or MCP schemas.

## Constraints

- Python `>=3.11` (installer bootstrapper supports Python `>=3.8`), cross-platform (Linux, macOS, Windows), zero-sudo installation.
- Default provider page size `60` (`quick_candidate_limit=300`, `deep_candidate_limit=1500`); quick mode enforces pagination guards (`quick_max_pages_per_query=2`, `quick_source_page_budget_seconds=6.0`, low-yield early stop).
- Atomic writes for persistent state: `rlib setup` writes `~/.config/researchlib/.env` atomically (`0600`); `manage_watchlist` / `rlib watchlists add|remove` write `~/.config/researchlib/watchlists.yml` atomically without mutating bundled defaults; installer activates releases atomically (POSIX symlinks in `~/.local/bin`; Windows `.cmd` shims + `current.txt` in `%LOCALAPPDATA%\researchlib\bin`), aborts on unrelated existing commands, and leaves the previous release active on failure.
- Wheels ship only the three public YAML defaults under `researchlib/defaults/`; user overrides and secrets live outside release directories.

## Decisions and rationale

- **Stateless zero-DB design with bounded in-process TTL cache** — Avoids index/sync drift and keeps local footprint zero-config while preserving fresh live scholarly data.
- **Two-stage `compact` → `full` MCP contract** — Prevents LLM context bloat from bulk abstracts/raw payloads while enabling exact on-demand inspection via `get_papers`.
- **Fresh isolated environment per update** — Avoids partially upgrading an active CLI/MCP server and keeps stable command paths for MCP clients.
- **`senmao.org/rlib.py` as thin bootstrapper to GitHub `main`'s `scripts/install.py`** — Single source of truth for installer logic without manual website sync.
