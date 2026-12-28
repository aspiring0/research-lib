# Status

- Default balanced topic ranking (`sort="balanced"`), query-aware Boolean AST relevance,
  `preprint_policy="auto"|"unrestricted"`, OpenAlex quick rerank / deep semantic+recent /
  batched `/sources` metrics, PubMed multi-type preprint detection, `per_page=60`, and
  double-checked HTTP cache locking are implemented.
- All four [roadmap items](ROADMAP.md) remain intact. The 8 bundled presets resolve offline.
- Python 3.12 (`/tmp/rlib-check/bin/python`) with test extras and MCP 2.4.1 passed 155 tests
  (including 32-case offline ranking eval, 5-source perf benchmark, and real MCP SDK + stdio
  `rlib-mcp` calling all 7 tools) and `./scripts/check --strict`.
- One small anonymous live OpenAlex smoke search (`star formation`, `n=3`, `--explain`)
  verified `meta.reranked=true`, `citation_normalized_percentile`, and batched `/sources`
  `2yr_mean_citedness` end-to-end. Other live providers remain unverified this round.
- Installer (`scripts/install.py`) now supports `uv`, Python 3.11+ auto-discovery,
  Debian/Ubuntu `venv --without-pip` + PyPA `get-pip.py` fallback, and sudo-root guard;
  sync `senmao_org/public/rlib.py` before publishing.
- Local changes have not been committed, pushed, or published.
