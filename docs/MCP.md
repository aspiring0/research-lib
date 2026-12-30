# ResearchLib MCP Server Guide

English · [中文](MCP_ZH.md) · [CLI](CLI.md) · [Configuration](CONFIGURATION.md)

ResearchLib runs as a local **stdio MCP server** (`rlib-mcp` or `rlib mcp serve`). It shares `~/.config/researchlib/.env` and `~/.config/researchlib/` configuration automatically with the `rlib` CLI.

## Automatic Client Setup (Recommended)

```bash
rlib mcp install                 # interactive checklist of detected clients
rlib mcp install claude-code     # ~/.claude.json
rlib mcp install codex           # ~/.codex/config.toml
rlib mcp install agy             # ~/.gemini/antigravity/mcp_config.json
rlib mcp install cursor          # ~/.cursor/mcp.json
rlib mcp install claude-desktop  # claude_desktop_config.json
rlib mcp install --all           # configure all detected clients
```

Add `--dry-run` to preview changes before writing, or run `rlib mcp status` to verify.

## Manual Configuration Snippets

Run `rlib mcp config` to print exact snippets with your resolved `rlib-mcp` path.

### JSON clients (Claude Code, Antigravity, Cursor, Claude Desktop)

```json
{
  "mcpServers": {
    "researchlib": {
      "command": "/absolute/path/to/.local/bin/rlib-mcp"
    }
  }
}
```

### Codex (`~/.codex/config.toml`)

```toml
[mcp_servers.researchlib]
command = "/absolute/path/to/.local/bin/rlib-mcp"
```

> API keys configured via `rlib setup` (`~/.config/researchlib/.env`) are loaded automatically—you do not need to duplicate secrets into client config files.

---

## Eight MCP Tools (v0.4.0)

| Tool | Key Arguments | Purpose |
| :--- | :--- | :--- |
| `search_papers` | `query` (optional if `author` set), `sources`, `scope="title_abstract"\|"title_abstract_keywords"\|"title"\|"all"\|"semantic"`, `mode="quick"\|"deep"`, `sort="balanced"\|"relevance"\|"recent"\|"citations"` (`None` auto-selects `balanced` with query, `recent` for author-only), `limit=10`, `from_year`, `to_year`, `from_date`, `to_date`, `author` (name/ORCID/OpenAlex `A...`, single or list), `author_role="any"\|"first"\|"last"\|"corresponding"`, `author_match="any"\|"all"`, `venue`, `include_preprints=True`, `preprint_policy="auto"\|"unrestricted"`, `output="compact"\|"full"` | Faithful multi-source literature search by query, author, or both |
| `get_papers` | `identifiers: list[str]` (1–15), `output="full"\|"compact"` | Verified metadata and available abstracts for DOI, PMID, OpenAlex, or arXiv IDs |
| `get_related_papers` | `identifier`, `direction="both"\|"references"\|"citations"`, `sort="citations"\|"recent"`, `limit=10`, `from_year`, `output="compact"\|"full"` | Outgoing references and/or incoming citing works via OpenAlex |
| `track_venues` | `days=7`, `venues`, `query`, `scope="title_abstract"`, `from_date`, `to_date`, `article_types="articles"\|"all"`, `limit=20`, `output="compact"\|"full"` | Recent journal articles by any journal name, alias, slug, or ISSN |
| `track_preprints` | `days=7`, `query`, `scope="title_abstract"`, `sources`, `categories`, `from_date`, `to_date`, `limit=20`, `output="compact"\|"full"` | Recent arXiv, bioRxiv, and medRxiv preprints by query and/or category |
| `track_watchlist` | `name`, `venues`, `scope`, `days`, `from_date`, `to_date`, `limit`, `output="compact"\|"full"` | One-click execution of a configured preset in `watchlists.yml` |
| `manage_watchlist` | `action="save"\|"delete"`, `slug`, `name`, `description`, `query`, `scope`, `venues`, `preprint_sources`, `categories`, `days`, `limit`, `overwrite=False` | Create, update, or delete a reusable preset in `~/.config/researchlib/watchlists.yml` (returns `conflict` if slug exists and `overwrite=False`) |
| `list_config` | `section="all"\|"venues"\|"watchlists"\|"providers"` | Inspect configured venue shortcuts (ISSNs), watchlists, and enabled providers |

### Accepted Identifier Formats (`get_papers` & `get_related_papers`)

- **DOI**: `10.1038/s41586-021-04233-4`, `doi:...`, or `https://doi.org/...`
- **PMID**: `pmid:31696235` or bare numeric `31696235`
- **OpenAlex**: `openalex:W2984894304`, `W2984894304`, or `https://openalex.org/W2984894304`
- **arXiv**: `arxiv:2401.12345`, bare `2401.12345`, or `https://arxiv.org/abs/2401.12345`

### Recommended Low-Token LLM Workflow

1. Call `search_papers(query=..., output="compact", limit=10..20)`. Formulate precise English queries directly; narrow by `sources`, `sort`, `from_year`/`from_date`, `author`, or `venue` as needed.
2. Inspect `status`, `failures`, `has_more`, and compact cards (`id`, `title`, `first_author`, `journal`, `published_date`, `citation_count`, `url`, `abstract_available`, `sources`).
3. Call `get_papers(identifiers=[...])` on 5–15 selected IDs to retrieve full abstracts and verify DOIs across OpenAlex, Europe PMC, and Crossref.
4. Use `get_related_papers(identifier, direction="citations", sort="recent", from_year=2025)` to follow recent papers citing a key work, or `direction="references", sort="citations"` for foundational prior work.
5. For routine monitoring, call `list_config("watchlists")` and `track_watchlist(...)`, create/update presets with `manage_watchlist(...)` (asking the user before overwriting on `conflict` or deleting), or call `track_venues` / `track_preprints` directly.
