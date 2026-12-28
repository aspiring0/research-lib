# ResearchLib

[![Python 3.11+](https://img.shields.io/badge/python-3.11+-blue.svg)](https://www.python.org/downloads/)
[![License: MIT](https://img.shields.io/badge/License-MIT-green.svg)](LICENSE)
[![MCP Compatible](https://img.shields.io/badge/MCP-stdio%20server-8A2BE2.svg)](https://modelcontextprotocol.io)
[![Zero Database](https://img.shields.io/badge/storage-stateless%20%2F%20zero--DB-lightgrey.svg)](docs/DESIGN.md)

**Real-time scientific literature search, citation exploration, and journal/preprint tracking — as both an MCP server for AI assistants and a fast terminal CLI.**

Search **OpenAlex, Europe PMC, PubMed, Crossref, and arXiv** in parallel, deduplicate records conservatively across DOI/PMID/PMCID/OpenAlex/arXiv IDs, rank deterministically without any LLM dependency, and fetch verified abstracts or citation graphs on demand.

- **Stateless by design** — no SQLite, vector store, Zotero sync, or PDF downloads (only a bounded in-process TTL cache).
- **Evidence-first** — never fabricates titles, DOIs, abstracts, or citations; surfaces partial/failed sources honestly.
- **Faithful queries** — runs your exact Boolean query (`AND`/`OR`/`NOT`, phrases) with zero hidden query rewriting.
- **One setup for CLI & MCP** — install once, configure free API keys once (`rlib setup`), connect any AI client in one command (`rlib mcp install`).

---

## Quickstart (30 seconds)

```sh
# 1. Install (Linux / macOS — uses uv or Python 3.11+, no sudo)
curl -fsSL https://senmao.org/rlib.py | python3 -

# Windows (PowerShell — uses uv or Python 3.11+, no admin needed)
curl.exe -fsSL https://senmao.org/rlib.py | py -

# 2. Configure free API keys & contact email (avoids anonymous rate limits & slow pools)
rlib setup

# 3. Connect your AI assistant (Claude Code, Codex, Antigravity, Cursor, Claude Desktop)
rlib mcp install
```

Or launch the interactive terminal wizard directly:

```sh
rlib
```

> Prefer installing from source? See [Development & Maintenance](docs/CLI.md#installation-update--uninstall).

---

## Connect to AI Assistants (MCP)

ResearchLib ships with `rlib mcp` so you never have to hand-edit JSON or TOML paths:

| AI Client | One-Command Setup | Config File Updated |
| :--- | :--- | :--- |
| **Claude Code** | `rlib mcp install claude-code` | `~/.claude.json` |
| **Codex** | `rlib mcp install codex` | `~/.codex/config.toml` |
| **Antigravity (`agy`)** | `rlib mcp install agy` | `~/.gemini/antigravity/mcp_config.json` |
| **Cursor** | `rlib mcp install cursor` | `~/.cursor/mcp.json` |
| **Claude Desktop** | `rlib mcp install claude-desktop` | `claude_desktop_config.json` |
| **All detected clients** | `rlib mcp install --all` | Auto-detects installed clients |

Useful helpers:
- `rlib mcp install --dry-run claude-code` — preview exact changes without writing.
- `rlib mcp config [client]` — print copy-pasteable JSON/TOML snippets.
- `rlib mcp status` — check which clients are connected and verify binary paths.
- `rlib mcp uninstall <client>` — cleanly remove only the `researchlib` entry.

<details>
<summary><strong>Or paste this one-shot prompt into Claude Code, Codex, Antigravity, or Cursor</strong></summary>

You can also print this anytime with `rlib mcp prompt`:

```text
Please install and connect ResearchLib (a stateless scholarly literature search MCP server & CLI) for me:
1. If `rlib` is not installed yet, run:
   curl -fsSL https://senmao.org/rlib.py | python3 -
   and ensure `$HOME/.local/bin` is on PATH.
2. Connect the ResearchLib MCP server to my AI client by running:
   rlib mcp install --all   # or specify: claude-code | codex | antigravity | cursor | claude-desktop
3. Run `rlib doctor` and `rlib mcp status` to verify the installation and report the result.
4. Remind me to run `rlib setup` in my terminal to add free OPENALEX_API_KEY, CONTACT_EMAIL, and NCBI_API_KEY so searches stay fast and avoid anonymous rate limits.
```

</details>

---

## CLI Highlights

All commands support `--format text|markdown|bibtex|json` and show a live per-source spinner in interactive terminals.

```bash
# Multi-source Boolean search (default: balanced topic-first ranking)
rlib search '("small ORF" OR smORF OR microprotein) AND bacteria' -n 10

# Author + keyword search (supports full name, surname, ORCID, or OpenAlex Author ID)
rlib search "microbial genes" -a "Luis Pedro Coelho" --author-role first

# Fetch verified metadata & abstracts for 1-15 mixed IDs (DOI / PMID / arXiv / OpenAlex)
rlib get 10.1038/s41586-021-04233-4 arxiv:2401.12345 -f bibtex > refs.bib

# Follow newest papers citing a foundational work
rlib related 10.1038/s41586-021-03819-2 -d citations --sort recent --from-year 2025 -n 15

# Track recent journal articles or preprints (any journal name or ISSN works)
rlib watch -v "Nature,Science,Bioinformatics" --days 7
rlib track preprints -q "protein language model" -s arxiv,biorxiv --days 7
```

See the full CLI cookbook (filters, scopes, `--explain`, BibTeX/Markdown/JSON export, interactive mode, and `update`/`uninstall`) in **[docs/CLI.md](docs/CLI.md)**.

---

## Seven MCP Tools

ResearchLib exposes 7 compact, token-efficient tools over stdio (`rlib-mcp` / `rlib mcp serve`):

| Tool | Purpose |
| :--- | :--- |
| `search_papers` | Live multi-source search across OpenAlex, Europe PMC, PubMed, Crossref, and arXiv (keyword, author, venue, date, Boolean) |
| `get_papers` | Batch metadata, abstracts, and cross-provider DOI verification for 1–15 DOI / PMID / OpenAlex / arXiv IDs |
| `get_related_papers` | Outgoing references and/or incoming citing works via OpenAlex (`sort="citations"\|"recent"`) |
| `track_venues` | Recent journal articles by any journal name, alias, slug, or ISSN (auto-resolved via OpenAlex) |
| `track_preprints` | Recent arXiv, bioRxiv, and medRxiv preprints by query and/or category |
| `track_watchlist` | One-click execution of a tracking preset in `watchlists.yml` |
| `list_config` | Inspect active venues, watchlists, and enabled providers |

**Recommended low-token LLM workflow:** `search_papers(output="compact")` → pick promising IDs → `get_papers(identifiers=[...])` for full abstracts → `get_related_papers(...)` to trace citations.

See full schemas and manual MCP config examples in **[docs/MCP.md](docs/MCP.md)**.

---

## Free API Keys & Configuration

ResearchLib works out of the box with zero keys, but free keys make searches dramatically faster and avoid shared anonymous rate limits:

| Variable | Why set it | Get it free |
| :--- | :--- | :--- |
| `OPENALEX_API_KEY` | Avoids anonymous 503/429 pauses & enables cursor paging | [openalex.org/settings/api](https://openalex.org/settings/api) |
| `CONTACT_EMAIL` | Enters Crossref's fast Polite Pool & identifies requests | Your email |
| `NCBI_API_KEY` | Raises PubMed limit from 3 to 10 req/s | [account.ncbi.nlm.nih.gov/settings](https://account.ncbi.nlm.nih.gov/settings/) |

Run `rlib setup` once to save them to `~/.config/researchlib/.env` (`0600` permissions) — loaded automatically by both `rlib` and `rlib-mcp`.

Custom journals and watchlists live in `~/.config/researchlib/` (overriding the bundled examples in `config/`). See **[docs/CONFIGURATION.md](docs/CONFIGURATION.md)** for full details.

---

## Documentation

- **[docs/CLI.md](docs/CLI.md)** — Complete CLI reference, search syntax, export formats, and maintenance commands
- **[docs/MCP.md](docs/MCP.md)** — MCP tool reference, accepted ID formats, and client configuration guide
- **[docs/CONFIGURATION.md](docs/CONFIGURATION.md)** — Config discovery, `default.yaml`, `venues.yml`, and `watchlists.yml`
- **[docs/DESIGN.md](docs/DESIGN.md)** — Architecture, ranking contract, and design invariants
- **[CONTRIBUTING.md](CONTRIBUTING.md)** — Development setup and PR checklist
- **[CHANGELOG.md](CHANGELOG.md)** — Release history

## License

MIT License — see [LICENSE](LICENSE).
