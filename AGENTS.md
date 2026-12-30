# AGENTS.md — research-lib

## Project

- Goal — Maintain **ResearchLib**, a local, stateless, real-time scientific literature discovery and tracking MCP server (`rlib-mcp`) and researcher CLI (`rlib`, Python `>=3.11`) over scholarly APIs (`OpenAlex`, `Europe PMC`, `PubMed`, `Crossref`, `arXiv`, `bioRxiv`/`medRxiv`).
- Non-goals — No persistence (no SQLite, Zotero sync, database, vector store, stored paper library, saved search history, or downloaded PDFs/full texts — only a bounded in-process TTL HTTP cache). No LLM API dependency for search, merging, ranking, or tracking. No implicit query hijacking or hardcoded translation/expansion dictionaries (explicit tracking presets live in `config/watchlists.yml` and run only when requested).

## Shift left

- Before coding, identify what must stay true. Prefer a design that rules out invalid states.
- When fixing a bug, ask why existing checks missed it. Choose the earliest reliable check worth maintaining.
- Show the new check failing for the right reason, then passing after the fix. Never weaken existing checks.
- Remove reminders the check fully covers. Keep the rationale and any uncovered exceptions.

## Domain guardrails

- Evidence integrity — Never invent paper titles, DOIs, IDs, abstracts, citations, source provenance, or API results, and never imply that a limited or failed search was exhaustive.
- Public contracts — Check [docs/DESIGN.md](docs/DESIGN.md) before changing the 8 MCP tools, provider selection, ranking, output formats, installer, or config discovery. Keep `README.md`, `README_ZH.md`, `docs/`, and tests synchronized with API changes.
- Ranking contract — Topic queries default to `sort="balanced"` (`preprint_policy="auto"`), author-only defaults to `sort="recent"`, and explicit `sort="relevance"` remains strictly topic+rank-only (no citations, journal metrics, age, or preprint cap).
- API and secret hygiene — Respect provider syntax, pagination, rate limits, and retries. Keep credentials in env vars or `~/.config/researchlib/.env` (`0600`); never log or return secrets. Prefer mocked responses in tests; avoid broad live API sweeps without direction.
- Verification honesty — If the official `mcp` SDK is unavailable and the real SDK stdio test skips, report it as unverified rather than passed.

## Workflow

- Inspect local changes. Search first and read only what the task needs.
- Make the smallest correct change. Follow local conventions and preserve unrelated work.
- Clarify ambiguity that affects correctness. Confirm breaking changes, heavy dependencies, or data loss.
- Run focused checks as you go. Summarize long output and keep actionable errors.
- Require a PASS from `./scripts/check` before claiming completion. Report failures and skips. PARTIAL leaves work unverified.
- Use concise English in the repository and commits. Match the user's language in chat.

## Shared context

- [docs/STATUS.md](docs/STATUS.md) — Read when resuming work. Update only when the handoff changes. Omit Git history.
- [docs/DESIGN.md](docs/DESIGN.md) — Consult for contracts and design decisions. Keep the current rationale.
- [docs/LESSONS.md](docs/LESSONS.md) — Check for relevant unresolved pitfalls. Retire entries once covered.
