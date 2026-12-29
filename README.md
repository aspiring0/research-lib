# ResearchLib

**English** | [中文](README_ZH.md)

[![Python 3.11+](https://img.shields.io/badge/python-3.11+-blue.svg)](https://www.python.org/downloads/)
[![License: MIT](https://img.shields.io/badge/License-MIT-green.svg)](LICENSE)
[![MCP Compatible](https://img.shields.io/badge/MCP-stdio%20server-8A2BE2.svg)](https://modelcontextprotocol.io)
[![Zero Database](https://img.shields.io/badge/storage-stateless%20%2F%20zero--DB-lightgrey.svg)](docs/DESIGN.md)

**Stop letting AI guess or Google your papers.**
Give your AI assistant (and terminal) direct, real-time access to **5 real academic databases** — verified DOIs, zero hallucinations, 100% free, and no local database to maintain.

[Why ResearchLib?](#why-researchlib-vs-web-ai--competitors) · [What You Can Ask](#what-you-can-ask-your-ai) · [Quickstart](#quickstart-30-seconds) · [Connect AI (MCP)](#connect-to-ai-assistants-mcp) · [CLI](#cli-highlights) · [Under the Hood](#under-the-hood) · [Docs](#documentation)

---

## Why ResearchLib? (vs. Web AI & Competitors)

If you have ever asked web ChatGPT or Gemini to find papers, you have probably seen invented DOIs, wrong publication years, or missing landmark studies. That happens because of **how they search**:

- **How Web ChatGPT / Gemini search for papers:** They rely on **training-data memory** and **general web search (Google/Bing)**. They skim a handful of web snippets, blog posts, or random PDFs — so they miss indexed papers, mix up authors or DOIs, cannot run exact Boolean/author/journal filters, cannot link preprints to their published journal versions, and still sound confident even when they only saw 5 web links.
- **How ResearchLib works:** It queries **5 scholarly bibliographic APIs directly in parallel** (**OpenAlex, PubMed, Europe PMC, Crossref, and arXiv**). Every record is verified and deduplicated by real academic IDs (DOI / PMID / arXiv / OpenAlex), preprints are automatically linked to their published journal articles, and clean metadata, abstracts, and citation graphs are handed straight to your AI assistant or terminal.

```mermaid
flowchart LR
    subgraph WebAI["Web ChatGPT / Gemini"]
        direction TB
        W1["Your Question"] --> W2["General Web Search + Memory"]
        W2 --> W3["Web snippets and guesswork - missed papers, wrong DOIs"]
    end

    subgraph RLib["Your AI + ResearchLib (MCP / CLI)"]
        direction TB
        R1["Your Question / Exact Query"] --> R2["5 Scholarly APIs in Parallel (OpenAlex, PubMed, Europe PMC, Crossref, arXiv)"]
        R2 --> R3["Real-ID Deduplication and Deterministic Ranking"]
        R3 --> R4["Verified DOIs, Abstracts, Citation Graphs, and Honest Coverage"]
    end
```

| Capability | **ResearchLib** | Web ChatGPT / Gemini | AI Paper Web Apps (Elicit / Consensus / Perplexity) | Single-Source MCPs (arXiv / PubMed MCP) | Local Library Tools (Zotero / PDF RAG) |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **Database coverage** | **5 scholarly APIs in parallel + cross-ID dedup** | General web search + memory | Closed web index; higher tiers often paid | 1 source only; must juggle multiple MCPs | Only papers you already saved locally |
| **Journal, preprint & watchlist radar** | **Any journal (name/ISSN) + arXiv/bioRxiv/medRxiv + YAML watchlists** | None (manual re-prompting) | Mostly one-off Q&A; alerts often paid | Rarely supports cross-journal tracking | External RSS only; no structured filters |
| **Preprint → published linking** | **Auto-links & deduplicates** preprints to journal DOIs | Often lists duplicates or stale preprints | Varies by app | No cross-source linking | Manual metadata updates |
| **Citation graph & DOI verification** | **Live references/citations + zero-hallucination DOIs + BibTeX** | Often fabricates or mixes up DOIs | Partial (often credit-limited) | Usually no citation graph | Local citations only |
| **Native AI & terminal workflow** | **MCP + CLI in one; 1-command install for 5 AI clients** | Web chat only | Web app only; tab-switching & copy-paste | MCP only; often dumps raw JSON blobs | Local search only; not live discovery |
| **Query precision & transparency** | **Exact Boolean + token-saving 2-step flow + honest timeouts** | Opaque guesswork; sounds confident when partial | Opaque query rewriting & LLM rerank | Basic filters | Vector similarity over local PDFs |
| **Cost & local footprint** | **100% free & open-source · zero local DB** | Free / subscription | Limited free tier; paid subscriptions | Free | Must maintain local DB / vectors / PDFs |

### Three Standout Advantages

- **Built-in Journal, Preprint & Watchlist Radar:** No RSS glue or paid alert tools needed. Track *any* journal by name or ISSN (auto-resolved via OpenAlex + Crossref) alongside arXiv, bioRxiv, and medRxiv in a rolling date window (`--days 7`), or save your research topics in `~/.config/researchlib/watchlists.yml` for one-command weekly digests.
- **One Tool Replaces Five Single-Source MCPs:** Queries OpenAlex, PubMed, Europe PMC, Crossref, and arXiv in parallel, deduplicates across IDs, automatically upgrades preprints to their published journal versions, and uses a compact-first two-step flow (`search_papers` → `get_papers`) so it never blows up your AI's context window.
- **100% Free, Faithful, and Complementary to Zotero:** Zero monthly paywalls, zero hidden query rewriting, and zero local SQLite/PDF bloat. Use ResearchLib for real-time discovery and DOI verification, then pipe clean BibTeX straight into Zotero or LaTeX.

---

## What You Can Ask Your AI

Once connected to Claude Code, Cursor, Antigravity, Codex, or Claude Desktop, just ask in plain language:

1. **Literature search without hallucinations**
   > *"Find the 10 most impactful papers on bacterial small ORFs published since 2022, verify their DOIs, and summarize the top 3 abstracts."*
2. **Verify draft references & fix preprints to published BibTeX**
   > *"Check whether these 6 DOIs/arXiv IDs from my manuscript are real, replace any preprints with their published journal versions, and export clean BibTeX."*
3. **Trace citation lineages**
   > *"Show me the newest 2025–2026 papers citing AlphaFold 2 (`10.1038/s41586-021-03819-2`), and list the key foundational papers it cited."*
4. **Weekly journal & preprint radar**
   > *"What new papers on protein language models came out in Nature, Science, Bioinformatics, or bioRxiv in the last 7 days?"*

---

## Quickstart (30 seconds)

**100% free and works out of the box with zero API keys.**

### Option A — Let your AI assistant install it for you (easiest)

Paste this prompt into **Claude Code, Codex, Antigravity, or Cursor** (also printable anytime via `rlib mcp prompt`):

```text
Please install and connect ResearchLib (a stateless scholarly literature search MCP server & CLI) for me:
1. If `rlib` is not installed yet, run:
   curl -fsSL https://senmao.org/rlib.py | python3 -
   (On Windows PowerShell: curl.exe -fsSL https://senmao.org/rlib.py | py -)
   and ensure the install bin directory is on PATH.
2. Connect the ResearchLib MCP server to my AI client by running:
   rlib mcp install --all   # or specify: claude-code | codex | agy | cursor | claude-desktop
3. Run `rlib doctor` and `rlib mcp status` to verify the installation and report the result.
4. Remind me I can optionally run `rlib setup` later to add free OPENALEX_API_KEY, CONTACT_EMAIL, and NCBI_API_KEY for faster searches.
```

### Option B — 30-second terminal install

```sh
# 1. Install (Linux / macOS — uses uv or Python 3.11+, no sudo)
curl -fsSL https://senmao.org/rlib.py | python3 -

# Windows (PowerShell — uses uv or Python 3.11+, no admin needed)
curl.exe -fsSL https://senmao.org/rlib.py | py -

# 2. Connect your AI assistant (auto-detects installed clients)
rlib mcp install --all

# 3. Optional (recommended): add free API keys to speed up searches & avoid anonymous rate limits
rlib setup
```

Or launch the interactive terminal wizard anytime by running `rlib`.

> Prefer installing from source? See [Development & Maintenance](docs/CLI.md#installation-update--uninstall).

---

## Connect to AI Assistants (MCP)

`rlib mcp` configures your AI client automatically — no hand-editing JSON or TOML paths:

| AI Client | One-Command Setup | Config File Updated |
| :--- | :--- | :--- |
| **Claude Code** | `rlib mcp install claude-code` | `~/.claude.json` |
| **Codex** | `rlib mcp install codex` | `~/.codex/config.toml` |
| **Antigravity (`agy`)** | `rlib mcp install agy` | `~/.gemini/antigravity/mcp_config.json` |
| **Cursor** | `rlib mcp install cursor` | `~/.cursor/mcp.json` |
| **Claude Desktop** | `rlib mcp install claude-desktop` | `claude_desktop_config.json` |
| **All detected clients** | `rlib mcp install --all` | Auto-detects installed clients |

Useful helpers: `rlib mcp install --dry-run <client>` (preview) · `rlib mcp config [client]` (print snippet) · `rlib mcp status` (verify) · `rlib mcp uninstall <client>` (clean removal).

---

## CLI Highlights

All commands support `--format text|markdown|bibtex|json` and display a live per-source spinner in interactive terminals:

```bash
# Multi-source Boolean search (balanced topic-first ranking by default)
rlib search '("small ORF" OR smORF OR microprotein) AND bacteria' -n 10

# Author + keyword search (supports full name, surname, ORCID, or OpenAlex Author ID)
rlib search "microbial genes" -a "Luis Pedro Coelho" --author-role first

# Verify 1-15 mixed IDs (DOI / PMID / arXiv / OpenAlex) and export clean BibTeX
rlib get 10.1038/s41586-021-04233-4 arxiv:2401.12345 -f bibtex > refs.bib

# Follow the newest papers citing a foundational work
rlib related 10.1038/s41586-021-03819-2 -d citations --sort recent --from-year 2025 -n 15

# Track recent journal articles or preprints (any journal name or ISSN works)
rlib watch -v "Nature,Science,Bioinformatics" --days 7
rlib track preprints -q "protein language model" -s arxiv,biorxiv --days 7
```

See the full CLI cookbook (scopes, `--explain`, interactive mode, `update`/`uninstall`) in **[docs/CLI.md](docs/CLI.md)**.

---

## Under the Hood

### Seven MCP Tools

ResearchLib exposes 7 compact, token-efficient tools over stdio (`rlib-mcp` / `rlib mcp serve`):

| Tool | Purpose |
| :--- | :--- |
| `search_papers` | Parallel search across OpenAlex, Europe PMC, PubMed, Crossref, and arXiv (Boolean, author, venue, date) |
| `get_papers` | Batch metadata, verified abstracts, and cross-provider DOI checks for 1–15 DOI / PMID / OpenAlex / arXiv IDs |
| `get_related_papers` | Outgoing references and/or incoming citing works via OpenAlex (`sort="citations"\|"recent"`) |
| `track_venues` | Recent journal articles by any journal name, alias, slug, or ISSN (auto-resolved via OpenAlex) |
| `track_preprints` | Recent arXiv, bioRxiv, and medRxiv preprints by query and/or category |
| `track_watchlist` | One-click execution of a tracking preset in `watchlists.yml` |
| `list_config` | Inspect active venues, watchlists, and enabled providers |

**Token-saving AI workflow:** `search_papers(output="compact")` → pick promising IDs → `get_papers(identifiers=[...])` for full abstracts → `get_related_papers(...)` to walk citations.

### Design Principles

- **Stateless & zero-DB:** No SQLite, vector store, Zotero sync, or PDF downloads cluttering your disk (only a bounded in-process TTL cache).
- **Faithful queries:** Runs your exact Boolean query (`AND`/`OR`/`NOT`, phrases) with zero hidden query rewriting.
- **Deterministic ranking (no LLM dependency):** Balanced topic-first ranking and strict `sort="relevance"` work locally without paid model APIs.
- **Honest coverage:** Surfaces partial/failed sources and `has_more` explicitly instead of pretending a limited search was exhaustive.

---

## Free API Keys (Optional Speed Boost)

ResearchLib works immediately without keys, but adding free keys makes searches much faster and avoids shared anonymous rate limits:

| Variable | Why set it | Get it free |
| :--- | :--- | :--- |
| `OPENALEX_API_KEY` | Avoids anonymous 503/429 pauses & enables cursor paging | [openalex.org/settings/api](https://openalex.org/settings/api) |
| `CONTACT_EMAIL` | Enters Crossref's fast Polite Pool & identifies requests | Your email |
| `NCBI_API_KEY` | Raises PubMed limit from 3 to 10 req/s | [account.ncbi.nlm.nih.gov/settings](https://account.ncbi.nlm.nih.gov/settings/) |

Run `rlib setup` once to save them to `~/.config/researchlib/.env` (`0600` permissions) — loaded automatically by both `rlib` and `rlib-mcp`.

---

## Documentation

- **[docs/CLI.md](docs/CLI.md)** — Complete CLI reference, search syntax, export formats, and maintenance commands
- **[docs/MCP.md](docs/MCP.md)** — MCP tool schemas, accepted ID formats, and manual client config examples
- **[docs/CONFIGURATION.md](docs/CONFIGURATION.md)** — Config discovery, `default.yaml`, `venues.yml`, and `watchlists.yml`
- **[docs/DESIGN.md](docs/DESIGN.md)** — Architecture, ranking contract, and design invariants
- **[CONTRIBUTING.md](CONTRIBUTING.md)** · **[CHANGELOG.md](CHANGELOG.md)** · **[LICENSE](LICENSE)** (MIT)
