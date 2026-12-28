# Status

- Default balanced topic ranking (`sort="balanced"`), query-aware Boolean AST relevance,
  `preprint_policy="auto"|"unrestricted"`, OpenAlex quick rerank / deep semantic+recent /
  batched `/sources` metrics, PubMed multi-type preprint detection, `per_page=60`, and
  double-checked HTTP cache locking are implemented.
- All four [roadmap items](ROADMAP.md) remain intact. The 8 bundled presets resolve offline.
- Python 3.12 (`/tmp/rlib-check/bin/python`) with test extras and MCP 2.4.1 passed 171 tests
  (including 32-case offline ranking eval, 5-source perf benchmark, and real MCP SDK + stdio
  `rlib-mcp` calling all 7 tools) and `./scripts/check --strict`.
- Added `rlib setup` (atomic `0600` `~/.config/researchlib/.env` shared by CLI & MCP),
  missing-key guidance in `rlib doctor`, installer, interactive mode, and rate-limit errors.
- Fixed Crossref `400 sort-criteria-incompatible-with-cursor` (uses `offset` with `sort=published`),
  fast-fail cooldown on long `Retry-After` (429/503) without rerank double-retry, arXiv polite
  `User-Agent` & `min_interval`-aware 429 backoff, quick-mode Crossref variant cap (2), and
  `tracking.py` error sanitization.
- Live anonymous verification confirmed `rlib doctor` guidance, Crossref `sort=recent` (`status=ok`,
  252 candidates), `track_venues` (zero 400s), and 5-source Boolean search (`26.1s`, `status=ok`,
  181 candidates). Crossref remains slower without `CONTACT_EMAIL` in its polite pool.
- Installer (`scripts/install.py`) supports `uv`, Python 3.11+ auto-discovery,
  Debian/Ubuntu `venv --without-pip` + PyPA `get-pip.py` fallback, and sudo-root guard;
  `senmao_org/public/rlib.py` is now a permanent thin bootstrapper fetching GitHub `main`.
- Local changes have not been committed, pushed, or published.
