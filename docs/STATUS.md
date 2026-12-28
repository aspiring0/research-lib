# Status

- Default balanced topic ranking (`sort="balanced"`), query-aware Boolean AST relevance,
  `preprint_policy="auto"|"unrestricted"`, OpenAlex quick rerank / deep semantic+recent /
  batched `/sources` metrics, PubMed multi-type preprint detection, `per_page=60`, and
  double-checked HTTP cache locking are implemented.
- All four [roadmap items](ROADMAP.md) remain intact. Bundled `config/watchlists.yml` ships 3
  generic cross-disciplinary presets (`ai-agents`, `computational-biology`, `general-science`);
  personal presets live in `~/.config/researchlib/watchlists.yml`.
- Added `rlib mcp` command group (`install`, `uninstall`, `config`, `prompt`, `status`, `serve`)
  for Claude Code, Codex, Antigravity (`agy`), Cursor, and Claude Desktop, plus MIT `LICENSE`,
  GitHub Actions CI, `CHANGELOG.md`, `CONTRIBUTING.md`, and split docs (`CLI.md`, `MCP.md`,
  `CONFIGURATION.md`). Removed stray `output/` directory.
- Python 3.12 (`/tmp/rlib-check/bin/python`) with test extras and MCP 2.4.1 passed 175 tests
  (including 32-case offline ranking eval, 5-source perf benchmark, and real MCP SDK + stdio
  `rlib-mcp` calling all 7 tools) and `./scripts/check --strict`.
- Fixed single-token author matching (whole-token matching for short given names / compound
  surnames), PubMed unquoted single-token `[AU]` prefix expansion, and quick-mode pagination
  guards (`quick_max_pages_per_query=2`, `quick_source_page_budget_seconds=6.0`, low-yield
  early stop, Crossref `max_variants=1` in quick mode). Live 5-source `author="Luis Pedro Coelho"`
  dropped from >60s to 7.7s (#1 hit) and `author="Coelho"` rose from #13 to #2 with PubMed restored.
- Added `rlib setup` (atomic `0600` `~/.config/researchlib/.env` shared by CLI & MCP),
  missing-key guidance in `rlib doctor`, installer, interactive mode, and rate-limit errors.
- Fixed Crossref `400 sort-criteria-incompatible-with-cursor` (uses `offset` with `sort=published`),
  fast-fail cooldown on long `Retry-After` (429/503) without rerank double-retry, arXiv polite
  `User-Agent` & `min_interval`-aware 429 backoff, quick-mode Crossref variant cap (2), and
  `tracking.py` error sanitization.
- Live anonymous verification confirmed `rlib doctor` guidance, Crossref `sort=recent` (`status=ok`,
  252 candidates), `track_venues` (zero 400s), and 5-source Boolean search (`26.1s`, `status=ok`,
  181 candidates). Crossref remains slower without `CONTACT_EMAIL` in its polite pool.
- Installer (`scripts/install.py`) and `maintenance.py` support Linux, macOS, and Windows
  (POSIX symlinks; Windows `%LOCALAPPDATA%\researchlib` + atomic `.cmd` shims & `current.txt`,
  no admin/symlinks needed); `senmao_org/public/rlib.py` fetches GitHub `main`.
- Cross-platform CI (`.github/workflows/ci.yml`) runs `python scripts/check --strict` across
  `ubuntu-latest`, `macos-latest`, and `windows-latest` (Python 3.11/3.12 + Ubuntu 3.13);
  explicit UTF-8 reads, Windows `rlib-mcp.exe` / Claude Desktop path resolution, and
  cross-platform tests verified locally (180 passed, 0 skipped).
- Release `v0.4.0` prepared and verified.
