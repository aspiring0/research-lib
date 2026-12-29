# AGENTS.md — research-lib

## Snapshot

- **Goal**: Maintain **ResearchLib**, a local, stateless, real-time scientific literature discovery and tracking MCP server (`rlib-mcp`) and researcher CLI (`rlib`, Python `>=3.11`) over scholarly APIs (`OpenAlex`, `Europe PMC`, `PubMed`, `Crossref`, `arXiv`, `bioRxiv`/`medRxiv`).
- **Non-goals**: No persistence (no SQLite, Zotero sync, database, vector store, stored paper library, saved search history, or downloaded PDFs/full texts — only a bounded in-process TTL HTTP cache). No LLM API dependency for search, merging, ranking, or tracking. No implicit query hijacking or hardcoded translation/expansion dictionaries (explicit presets live in `config/watchlists.yml` and run only when requested).

## Workflow

1. Inspect existing changes and read [docs/STATUS.md](docs/STATUS.md). Check [docs/LESSONS.md](docs/LESSONS.md) before non-trivial edits.
2. Define observable acceptance criteria. For bugs or new checks, observe the failure first when feasible.
3. Make the smallest correct change. Reuse local conventions and preserve unrelated work.
4. Run focused checks as you go. Fix root causes, then shift left: add the earliest check (type, lint, or test) that catches the class of bug and verify it fails without the fix when feasible.
5. Run `./scripts/check` before claiming completion. Report observed results, skips and remaining uncertainty.

## Domain Guardrails

- **Evidence integrity**: Never invent paper titles, DOIs, IDs, abstracts, citations, source provenance, or API results, and never imply that a limited or failed search was exhaustive.
- **Public contracts**: Check [docs/DESIGN.md](docs/DESIGN.md) before changing the 7 MCP tools, provider selection, ranking, output formats, installer, or config discovery. Keep `README.md`, `README_ZH.md`, `docs/`, and tests synchronized with API changes.
- **Ranking contract**: Topic queries default to `sort="balanced"` (`preprint_policy="auto"`), author-only defaults to `sort="recent"`, and explicit `sort="relevance"` remains strictly topic+rank-only (no citations, journal metrics, age, or preprint cap).
- **API & secret hygiene**: Respect provider query syntax, pagination, rate limits, and retry policies. Keep credentials in environment variables or untracked `.env` (`~/.config/researchlib/.env`, `0600`); never log or return secrets. Prefer mocked responses in tests; do not run broad live API sweeps without explicit direction.
- **Verification honesty**: If the official `mcp` SDK is unavailable and the real SDK stdio test skips, report it as unverified rather than passed.

## Judgment

- Challenge assumptions with evidence. Separate observations from inferences.
- Avoid speculative abstractions and dependencies. Plan when risk or uncertainty warrants it.
- Proceed independently on reversible, in-scope decisions. Clarify ambiguity that affects correctness or scope.
- Confirm before breaking public contracts, changing mathematical definitions, adding heavy dependencies or deleting user data, fixtures or test coverage.
- Fail with actionable context. Write persistent files atomically where partial writes would corrupt state.
- Never weaken tests to pass. A written rule is a request, not a check: prefer types, linters, and tests over prose, and delete rules once automated.
- Use concise English in the repository and commits. Match the user's language in chat.

## Shared context

- [docs/STATUS.md](docs/STATUS.md) — Replace only when handoff details change. Omit history recoverable from Git (≤ 50 lines).
- [docs/DESIGN.md](docs/DESIGN.md) — Keep current contracts, architecture and lasting decisions here. Keep temporary plans separate.
- [docs/LESSONS.md](docs/LESSONS.md) — Record only pitfalls that cannot be automated yet (symptom → cause → interim rule / target check). Delete once automated (≤ 80 lines).
