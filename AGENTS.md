# ResearchLib Agent Instructions

## Mission and boundaries

Maintain **ResearchLib**, a local, stateless, real-time scientific literature discovery and tracking MCP server and CLI.
The application searches scholarly APIs, normalizes/merges bibliographic records, ranks/sorts results, tracks journals/preprints/watchlists, explores citation neighborhoods, and retrieves abstracts on demand.

- **No persistence:** no SQLite, Zotero integration, database, vector store, stored paper library, saved search history, or downloaded PDFs/full texts. A bounded TTL HTTP cache **in process memory only** is permitted.
- **No LLM dependency:** search, merging, ranking, tracking, and metadata processing must work deterministically without paid model APIs.
- **No implicit query hijacking:** run caller-supplied queries faithfully; do not add hardcoded translation dictionaries or automatic substring-triggered topic expansion. Explicit user tracking presets live in `config/watchlists.yml` and are only used when explicitly invoked.
- **Evidence integrity:** never invent paper titles, DOIs, IDs, abstracts, citations, source provenance, or API results. Never imply that a limited or failed search was exhaustive.
- **API etiquette:** use each provider's documented query syntax, pagination, date filters, rate limits, retry policy, and contact/API-key requirements. Prefer mocked responses in tests; keep opt-in live smoke tests small.
- **Ranking contract:** topic queries default to `sort="balanced"` (with `preprint_policy="auto"`), author-only defaults to `sort="recent"`, and explicit `sort="relevance"` must remain strictly topic+rank-only (no citations, journal metrics, age, or preprint cap).
- **Safety:** keep credentials in environment variables or an untracked `.env`; never log/return secrets. Never edit `.venv/`, `.git/`, or unrelated user files.

See [design and public contracts](docs/DESIGN.md) before changing the seven MCP tools,
provider selection, ranking, output, installation or configuration discovery.

## Workflow

1. Inspect existing changes and read `docs/STATUS.md`. Check `docs/LESSONS.md` before non-trivial edits.
2. Define observable acceptance criteria. For bugs, reproduce the failure first when feasible.
3. Make the smallest correct change. Reuse local conventions and preserve unrelated work.
4. Run focused checks as you go. Fix root causes and add regression tests for reproducible bugs.
5. Run `./scripts/check` before claiming completion. Report observed results, skips and remaining uncertainty.

## Judgment

- Challenge assumptions with evidence. Separate observations from inferences.
- Avoid speculative abstractions and dependencies. Plan when risk or uncertainty warrants it.
- Proceed independently on reversible, in-scope decisions. Clarify ambiguity that affects correctness or scope.
- Confirm before breaking public contracts, changing mathematical definitions, adding heavy dependencies or deleting user data, fixtures or test coverage.
- Fail with actionable context. Write persistent files atomically where partial writes would corrupt state.
- Never weaken tests to pass. Prefer tests and automated checks over new written rules.
- Use concise English in the repository and commits. Match the user's language in chat.

## Shared context

- `docs/STATUS.md` — Replace only when handoff details change. Omit history recoverable from Git (≤ 50 lines).
- `docs/DESIGN.md` — Keep current contracts, architecture and lasting decisions here. Keep temporary plans separate.
- `docs/LESSONS.md` — Record recurring pitfalls as symptom → cause → rule. Remove once automated (≤ 80 lines).

## Engineering workflow

1. Inspect the relevant modules and tests before changing public behavior. Keep changes targeted and dependencies minimal; maintain Python >=3.11 support.
2. Add regression tests for every bug, especially mixed identifiers, source-specific filters, partial failures, deduplication, compact-output token savings, and config discovery.
3. Run `python -m pytest -q`. If the MCP SDK is missing, the real SDK test may **skip**; report it as unverified, not as passed. Offline contract tests must still pass.
4. When possible, separately verify `rlib-mcp` launches and all 7 tools can be called with the official MCP SDK; do not claim a fake registry is a full client integration test.
5. Never run broad paid/live API sweeps without explicit direction; do not overwrite secrets while debugging.
6. Keep `README.md`, `AGENTS.md`, and tool tests synchronized with API changes.

## Reporting after changes

Report briefly: files modified, test commands and pass/skip/fail counts, whether real MCP SDK and external APIs were exercised, and remaining limitations. Show a small example instead of printing full search result JSON or large sets of abstracts.
