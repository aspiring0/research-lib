# ResearchLib

English · [中文](README_ZH.md) · [CLI](docs/CLI.md) · [MCP](docs/MCP.md)

**Search across scholarly databases, follow citations, and keep up with new papers from your terminal or AI assistant.**

ResearchLib is a CLI and MCP server that queries OpenAlex, PubMed, Europe PMC, Crossref, and arXiv directly. It merges matching records by identifier and shows which sources returned each paper. Search and ranking run without an LLM or a local database.

> **Try asking your assistant**
>
> Use ResearchLib to find papers on protein language models in *Nature Methods* and on bioRxiv from the last 7 days. Group preprints with their published versions where possible. Give me titles and links first. Only fetch abstracts for the papers I pick.

## Quickstart

Install the CLI and MCP server together. ResearchLib requires Python 3.11+.

**macOS / Linux**

```sh
curl -fsSL https://senmao.org/rlib.py | python3 -
```

**Windows PowerShell**

```powershell
curl.exe -fsSL https://senmao.org/rlib.py | py -
```

Open a new terminal after installation so `rlib` is picked up from your updated User `PATH`.

### Search from the terminal

```sh
rlib search "protein language model" -n 5
```

Run `rlib` for an interactive menu. Add `--explain` to a search to see why papers ranked where they did.

### Connect an AI assistant

```sh
rlib mcp install
rlib mcp status
```

Choose Claude Code, Codex, Antigravity, Cursor, or Claude Desktop in the installer. Restart the client and try the prompt above. For a specific client, use a command like `rlib mcp install codex`.

## Follow a paper

Start with a DOI, PMID, arXiv ID, or OpenAlex work ID. For example, look up the AlphaFold paper, see who cited it most recently, then export the original reference.

```sh
rlib get 10.1038/s41586-021-03819-2
rlib related 10.1038/s41586-021-03819-2 -d citations --sort recent -n 10
rlib get 10.1038/s41586-021-03819-2 -f bibtex > alphafold.bib
```

Use `-d references` to go back to the papers it cites. In an AI client, start with `search_papers` for a compact shortlist, then use `get_papers` for available abstracts and `get_related_papers` to explore citations.

## Keep up with a field

```sh
# Check a journal and a preprint server for the same topic
rlib watch -v "Nature Methods" -q "protein language model" --days 7
rlib track preprints -s biorxiv -q "protein language model" --days 7

# List, create, or run tracking watchlists
rlib watchlists
rlib watchlists add                        # guided wizard (or pass -v/-q/--preprints)
rlib watch computational-biology --days 7 -f markdown
```

Each run checks the requested date window. Create reusable watchlists with `rlib watchlists add`, save an ad-hoc watch with `rlib watch -v ... --save <slug>`, or ask your AI assistant via `manage_watchlist` (stored in `~/.config/researchlib/watchlists.yml`; see [example watchlists](config/watchlists.yml)).

## Coverage and configuration

- **Check coverage.** Results flag partial or failed sources and indicate when more records may be available. ResearchLib links preprints to journal articles when the metadata supplies a published DOI.
- **Configure API access.** Run `rlib setup` to add optional OpenAlex and NCBI keys or a contact email for Crossref. The CLI and MCP server share these settings.
- **Keep your library separate.** ResearchLib caches responses in memory. It saves no search history or PDFs. Export selected records as BibTeX, Markdown, or JSON.

[CLI reference](docs/CLI.md) · [MCP tools](docs/MCP.md) · [Configuration](docs/CONFIGURATION.md) · [Ranking and design](docs/DESIGN.md) · [Contributing](CONTRIBUTING.md) · [MIT license](LICENSE)
