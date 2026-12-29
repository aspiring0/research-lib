# Design — research-lib

> Describe the system **as it exists today** (`v0.4.0`). Replace obsolete sections rather than appending history.

## Scope & Non-Goals

- **In Scope**: Real-time multi-source scholarly search, conservative cross-ID deduplication (including preprint-to-published linking), deterministic ranking/sorting, on-demand metadata & abstract lookup, OpenAlex citation neighborhood exploration, live journal/preprint/watchlist tracking, MCP stdio server (`rlib-mcp`), researcher CLI (`rlib`), MCP client auto-configuration (`rlib mcp`), and cross-platform zero-sudo installation.
- **Non-Goals**: Persistent paper libraries, SQLite/vector databases, Zotero sync, saved search history, PDF/full-text downloading, LLM-backed search/ranking, or implicit query translation/hijacking.

## Module Map

| Path | Responsibility | Key Interfaces |
| --- | --- | --- |
| `src/researchlib/app.py` | Core stateless application facade shared by MCP and CLI (no MCP SDK dependency) | `ResearchLibApp` |
| `src/researchlib/mcp_server.py` | Thin MCP stdio server registering the 7 public MCP tools over `app.py` | `rlib-mcp` (`main`) |
| `src/researchlib/cli.py`, `interactive.py`, `formatting.py`, `progress.py` | Typer CLI (`text`, `markdown`, `bibtex`, `json`), TTY wizard (`questionary`), `rlib setup`/`doctor`, live progress | `rlib` (`app`) |
| `src/researchlib/mcp_clients.py` | MCP client config management (`claude-code`, `codex`, `agy`, `cursor`, `claude-desktop`) | `rlib mcp install/uninstall/config/prompt/status/serve` |
| `src/researchlib/maintenance.py`, `scripts/install.py` | Cross-platform user-owned release installer, `rlib --version`, `rlib update`, `rlib uninstall` | `scripts/install.py` (`senmao.org/rlib.py` bootstrapper) |
| `src/researchlib/service.py`, `query.py` | Multi-source search orchestration, provider-aware query compilation, date/author/venue/preprint filtering | `SearchService`, `compile_query` |
| `src/researchlib/providers/` | Live adapters (`openalex`, `europe_pmc`, `pubmed`, `crossref`, `arxiv`, `biorxiv`) and shared ID/date helpers | `BaseProvider`, `utils.py` |
| `src/researchlib/merge.py`, `ranking.py`, `models.py` | Conservative cross-ID deduplication (`published_doi` linking, citation preservation), local ranking & sorting, Pydantic models | `merge_papers`, `rank_papers` |
| `src/researchlib/details.py`, `related.py` | On-demand metadata/abstract lookup (`get_papers`) and OpenAlex citation graph (`get_related_papers`) | `DetailsService`, `RelatedService` |
| `src/researchlib/tracking.py`, `venues.py`, `watchlists.py` | Live journal (OpenAlex multi-ISSN + Crossref supplement), preprint, and watchlist date-window tracking | `TrackingService`, `VenueCatalog`, `WatchlistCatalog` |
| `src/researchlib/http.py`, `config.py` | Rate limits, retry/backoff, `Retry-After` fast-fail cooldown, gzip-safe double-checked TTL memory cache, layered YAML/`.env` loading | `HTTPClient`, `load_config` |
| `config/` | Bundled defaults (`default.yaml`, `venues.yml`, `watchlists.yml`); resolved across CWD, `~/.config/researchlib/`, and package defaults | YAML defaults (never a stored library) |
| `tests/` | Offline unit, contract, ranking eval (32 cases), perf benchmark, installer, and real MCP-SDK + stdio integration tests | `pytest -q` |

## Contracts & Failure Semantics

### MCP Public Contract (7 Tools)

1. `search_papers(query=None, sources=None, scope="title_abstract", mode="quick", sort=None, limit=10, from_year=None, to_year=None, from_date=None, to_date=None, author=None, author_role="any", author_match="any", venue=None, include_preprints=True, preprint_policy="auto", output="compact")` — accepts `query`, `author` (names/ORCIDs/OpenAlex `A...` IDs, single or list), or both. `sort=None` selects `"balanced"` for topic queries and `"recent"` for author-only queries.
2. `get_papers(identifiers, output="full")` — 1–15 DOI/PMID/OpenAlex/arXiv identifiers; returns verified metadata, available abstracts, and per-ID `invalid`/`not_found`/`unresolved`/`failures`.
3. `get_related_papers(identifier, direction="both", sort="citations", limit=10, from_year=None, output="compact")` — outgoing references and/or incoming citations via OpenAlex, ordered by `citations` or `recent`, preserving independent branch failures and `total`/`has_more`/`complete`.
4. `track_venues(days=7, venues=None, query=None, scope="title_abstract", from_date=None, to_date=None, article_types="articles", limit=20, output="compact")` — resolves journal names via `venues.yml`, raw ISSNs, or OpenAlex `/sources`.
5. `track_preprints(days=7, query=None, scope="title_abstract", sources=None, categories=None, from_date=None, to_date=None, limit=20, output="compact")`
6. `track_watchlist(name, venues=None, scope=None, days=None, from_date=None, to_date=None, limit=None, output="compact")`
7. `list_config(section="all")` — configured `venues`, `watchlists`, and enabled `providers`.

### Outputs, Ranking & Pagination

- `compact` omits abstracts, raw provider payloads, full author lists, and `None` fields to conserve tokens while preserving identifiable metadata (`id`, `title`, `first_author`, `journal`, `year`, `published_date`, `citation_count`, IDs, URLs, `sources`, `score`, `abstract_available`). `full` retains nested records and available abstracts.
- Displayed `limit` is clamped to `1–100`; `get_papers` accepts `1–15` identifiers.
- Default search providers: `openalex`, `europe_pmc`, `pubmed`, `crossref`, `arxiv`. Default preprint sources: `arxiv`, `biorxiv`, `medrxiv`.
- Scores are **relative ranking signals**, never calibrated probabilities. Explicit `sort="relevance"` uses only query-aware Boolean AST topic relevance (`T`) and multi-source rank consensus (`R`) — never citations, journal metrics, age, or preprint caps.
- `sort="balanced"` ranks within topic tiers using `0.45*T + 0.20*C + 0.15*J + 0.15*F + 0.05*R` (configurable in `config/default.yaml` under `search.ranking`), caps preprints at `ceil(limit * 0.10)` within the same topic tier under `preprint_policy="auto"` (relaxed for `preprint_policy="unrestricted"`, arXiv-only, or explicit `venue="arXiv"`), and optionally uses OpenAlex `rerank=true` (quick), `search.semantic` + recent branches (deep), and one batched `/sources` `2yr_mean_citedness` lookup with graceful local fallback.
- Default provider page size is `60` (`quick_candidate_limit=300`, `deep_candidate_limit=1500`); quick mode guards pagination (`quick_max_pages_per_query=2`, `quick_source_page_budget_seconds=6.0`, low-yield early stop).

### CLI, Failure Semantics & Installation

- Unified responses report `status` (`ok`, `partial`, `error`, `not_found`, `invalid`), `has_more`, and per-source `failures` (sanitized, never leaking secrets). Partial provider failures degrade gracefully instead of aborting unaffected sources.
- CLI search progress follows completion order; merge precedence follows provider registration order with identifiers breaking ranking ties. `search --explain` is text-only and reads existing full ranking fields in one call; `watch NAME --preview` validates presets offline.
- Persistent config/secret writes are atomic: `rlib setup` writes `~/.config/researchlib/.env` atomically with `0600` permissions (shared by CLI and MCP).
- Cross-platform installer (`scripts/install.py`, Python 3.8+ bootstrap) runs without `sudo`/admin, installs GitHub `main` into a fresh user-owned Python `>=3.11` release (`uv` or `venv`), smoke-tests both `rlib` and `rlib-mcp` before atomic activation (POSIX symlinks in `~/.local/bin`; Windows atomic `.cmd` shims + `current.txt` in `%LOCALAPPDATA%\researchlib\bin`), aborts on unrelated existing commands, and leaves the previous release active on failure. Wheels ship only the three public YAML defaults under `researchlib/defaults/`.

## Decision Log (ADR)

| ID | Date | Decision | Rationale | Rejected Alternatives |
| --- | --- | --- | --- | --- |
| ADR-001 | 2026-12-28 | Stateless, zero-DB architecture with bounded in-process TTL cache | Eliminates sync/index drift and keeps local footprint zero-config while preserving fresh live scholarly data | Local SQLite/vector index, Zotero DB coupling |
| ADR-002 | 2026-12-28 | Two-stage `compact` (search/track) → `full` (`get_papers`) MCP contract | Prevents LLM context overflow from bulk abstracts/raw payloads while enabling exact on-demand inspection | Returning full abstracts on every search call |
| ADR-003 | 2026-12-28 | Fresh isolated environment per update with atomic symlink/shim activation | Prevents partial upgrades of active CLI/MCP server and keeps stable command paths for MCP clients | In-place `pip install -U` over active environment |
| ADR-004 | 2026-12-28 | `senmao.org/rlib.py` as a permanent thin bootstrapper to GitHub `main`'s `scripts/install.py` | Single source of truth for installer logic without manual website sync on updates | Maintaining duplicated installer copies on website and repo |
