# ResearchLib design

## Architecture

- `src/researchlib/app.py`: core stateless application facade shared by MCP and CLI (no MCP SDK dependency).
- `src/researchlib/mcp_server.py`: thin MCP stdio server registering the 7 public MCP tools over `app.py`.
- `src/researchlib/cli.py`, `interactive.py`, & `formatting.py`: researcher-first Typer CLI (`text`, `markdown`, `bibtex`, `json`) and TTY interactive wizard (`questionary`) over `app.py`.
- `src/researchlib/maintenance.py`: protected `rlib --version`, `rlib update`, and `rlib uninstall` management strictly scoped to website-installer releases.
- `src/researchlib/service.py`: multi-source search orchestration, source selection, date/author/venue/preprint filtering, and coverage reporting.
- `src/researchlib/query.py`: provider-aware query compilation (`plain_query`, `plain_variants`, `arxiv_query`, `europe_pmc_query`).
- `src/researchlib/providers/`: live provider adapters (OpenAlex, Europe PMC, PubMed, Crossref, arXiv, bioRxiv/medRxiv) and shared identifier/date utilities (`utils.py`).
- `src/researchlib/merge.py`, `ranking.py`: conservative cross-ID deduplication (including `published_doi` preprint-to-journal linking and `citation_count` preservation) and local relevance ranking / explicit sorting.
- `src/researchlib/details.py`: on-demand metadata/abstract lookup (OpenAlex + Europe PMC + Crossref for DOIs; PubMed for PMIDs; arXiv for arXiv IDs) with per-ID failure attribution and `compact_paper`.
- `src/researchlib/related.py`: citation neighborhoods via OpenAlex for any supported identifier, with selectable `direction` and `sort` (`citations` or `recent`).
- `src/researchlib/tracking.py`, `venues.py`, `watchlists.py`: live journal (OpenAlex batched multi-ISSN + Crossref supplement), preprint (arXiv + Europe PMC/bioRxiv/medRxiv), and explicit watchlist date-window tracking.
- `src/researchlib/http.py`: request limits, retries, backoff, gzip-safe in-process TTL cache.
- `config/`: local configuration (`default.yaml`), curated journal catalog (`venues.yml`), and explicit tracking presets (`watchlists.yml`); resolved across CWD, `~/.config/researchlib/`, and package defaults. Never confuse these with stored paper libraries.
- `tests/`: offline unit/contract tests and real MCP-SDK + stdio integration tests.

## MCP public contract (v0.3.0)

Preserve these 7 orthogonal tools and argument behaviors unless an explicit request requires a change:

1. `search_papers(query=None, sources=None, scope="title_abstract", mode="quick", sort=None, limit=10, from_year=None, to_year=None, from_date=None, to_date=None, author=None, author_role="any", author_match="any", venue=None, include_preprints=True, preprint_policy="auto", output="compact")` — accepts `query`, `author` (names/ORCIDs/OpenAlex `A...` IDs, single or list), or both. `sort=None` selects `"balanced"` for topic queries and `"recent"` for author-only queries.
2. `get_papers(identifiers, output="full")` — 1–15 DOI/PMID/OpenAlex/arXiv identifiers; returns verified metadata, available abstracts, and per-ID `invalid`/`not_found`/`unresolved`/`failures`.
3. `get_related_papers(identifier, direction="both", sort="citations", limit=10, from_year=None, output="compact")` — outgoing references and/or incoming citations via OpenAlex for any supported identifier, ordered by `citations` or `recent`, preserving independent branch failures and `total`/`has_more`/`complete`.
4. `track_venues(days=7, venues=None, query=None, scope="title_abstract", from_date=None, to_date=None, article_types="articles", limit=20, output="compact")` — resolves journal names via `venues.yml`, raw ISSNs, or OpenAlex `/sources`.
5. `track_preprints(days=7, query=None, scope="title_abstract", sources=None, categories=None, from_date=None, to_date=None, limit=20, output="compact")`
6. `track_watchlist(name, venues=None, scope=None, days=None, from_date=None, to_date=None, limit=None, output="compact")`
7. `list_config(section="all")` — configured `venues` (shortcuts & ISSNs), `watchlists` (with explicit `venues` lists), and enabled `providers`.

- `compact` **must not** include abstracts, raw provider payloads, or complete author lists, and omits `None` fields to conserve tokens. It preserves identifiable metadata (`id`, `title`, `first_author`, `journal`, `year`, `published_date`, `citation_count`, DOI/PMID/arXiv/OpenAlex IDs, URLs, `sources`, `score` where applicable, and `abstract_available`).
- `full` retains detailed nested records and available abstracts.
- Displayed `limit` is clamped to 1–100; `get_papers` accepts 1–15 identifiers.
- Default search providers: `openalex`, `europe_pmc`, `pubmed`, `crossref`, `arxiv`. Default preprint sources: `arxiv`, `biorxiv`, `medrxiv`.
- Scores are **relative ranking signals**, never calibrated probabilities of relevance. Explicit `sort="relevance"` uses only query-aware topic relevance (`T`) and multi-source rank consensus (`R`); citations, journal metrics, publication age, and preprint caps never affect `sort="relevance"`.
- `sort="balanced"` ranks within topic tiers using `0.45*T + 0.20*C + 0.15*J + 0.15*F + 0.05*R` (configurable in `config/default.yaml` under `search.ranking`), caps preprints at `ceil(limit * 0.10)` within the same topic tier under `preprint_policy="auto"` (overridden by `include_preprints=False`, relaxed for `preprint_policy="unrestricted"`, arXiv-only, or explicit `venue="arXiv"`), and may use OpenAlex `rerank=true` (quick), `search.semantic` + recent branches (deep), and one batched `/sources` `2yr_mean_citedness` lookup (configurable switches; graceful fallback to local ranking).
- Default provider page size is `60` (`quick_candidate_limit=300`, `deep_candidate_limit=1500`); `HTTPClient` uses double-checked locking around the bounded in-process TTL cache.
- Unified status reporting uses `status` (`ok`, `partial`, `error`, `not_found`, `invalid`), `has_more`, and `failures`.

## Installation contract

On macOS, Linux, and Windows, the Python 3.8+-compatible installer runs without `sudo`/admin,
checks Git, and uses `uv` when available or discovers Python 3.11+ (falling back to
`venv --without-pip` + PyPA `get-pip.py` or `virtualenv` when `ensurepip` is absent) to
install GitHub main into a fresh user-owned release. The installer checks the CLI and imports
the MCP server before activating the release (via symlinks on POSIX under `~/.local/bin` and
atomic `.cmd` shims + `current.txt` under `%LOCALAPPDATA%\researchlib\bin` on Windows). Both
commands must resolve to the same release. Existing unrelated commands abort installation.
Failed builds leave the previous release active. Running clients may still need old
environments, so cleanup is manual.

`senmao.org/rlib.py` is a permanent thin bootstrapper that fetches and executes
`scripts/install.py` from GitHub `main` (single source of truth; no manual file sync
needed when updating the installer). Editable installs use the checkout's config directory.
Wheels include only the three public YAML defaults under the package. User overrides and
secrets belong outside release directories.

## CLI behavior

- Search progress follows completion order. Merge precedence follows provider registration
  order, with identifiers breaking remaining ranking ties. Live timestamps may differ.
- Text-only `search --explain` reads existing full ranking fields in one call. Retry and
  display hints are local. MCP payloads and default compact output are unchanged.
- Named watchlists support `--preview` in text and JSON. Local validation shares the
  tracking window and overrides with live execution and never resolves names online.

## Decisions

- 2026-12-28 — Use a fresh environment per update to avoid partially upgrading the active CLI
  and server. Keep the public command paths stable for MCP clients.
