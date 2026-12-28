# Contributing to ResearchLib

Thank you for your interest in contributing to ResearchLib!

## Core Design Boundaries

Please keep these principles intact in any change:

1. **Stateless by design**: no SQLite, vector store, Zotero sync, saved paper library, or PDF downloads. Only a bounded, in-process TTL HTTP cache is allowed.
2. **No LLM dependency**: search, merging, ranking, tracking, and formatting must remain deterministic without paid model APIs.
3. **Faithful queries**: run caller-supplied queries directly; never add hidden translation dictionaries or automatic substring-triggered topic expansion.
4. **Evidence integrity**: never invent paper titles, DOIs, IDs, abstracts, or citations; surface partial/failed upstream responses honestly.
5. **No secrets in repo or logs**: credentials live in environment variables or `~/.config/researchlib/.env` (`0600`) and are never logged.

## Development Setup

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -e '.[test]'
./scripts/check --strict
```

## Pull Request Checklist

- Keep changes focused and maintain Python >=3.11 compatibility.
- Add offline regression tests (using mocked HTTP responses) for every bug fix or new behavior.
- Run `python -m pytest -q` and `./scripts/check --strict` before opening a PR.
- Keep `README.md`, `docs/`, and CLI/MCP help text in sync with any user-facing change.
