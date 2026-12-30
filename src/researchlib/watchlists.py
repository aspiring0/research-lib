from __future__ import annotations

import os
import re
import tempfile
from pathlib import Path
from typing import Any

import yaml
from pydantic import BaseModel, Field

from .config import DEFAULT_PREPRINT_SOURCES, VALID_SEARCH_SCOPES
from .venues import find_venue, load_venues

_SLUG_RE = re.compile(r"^[a-z0-9][a-z0-9_-]{0,63}$")
_SUPPORTED_PREPRINT_SOURCES = set(DEFAULT_PREPRINT_SOURCES)

_WATCHLISTS_HEADER = (
    "# ResearchLib tracking watchlists.\n"
    "# Manage via `rlib watchlists add/show/remove` (CLI) or `manage_watchlist` (MCP).\n"
    "# Run `rlib watch <slug>` or `track_watchlist(\"<slug>\")` to execute a preset.\n\n"
)


class Watchlist(BaseModel):
    slug: str
    name: str
    description: str | None = None
    query: str | None = None
    scope: str | None = None
    venues: list[str] = Field(default_factory=list)
    preprint_sources: list[str] = Field(default_factory=list)
    categories: list[str] = Field(default_factory=list)
    days: int = 7
    limit: int | None = None

    @property
    def tracks_venues(self) -> bool:
        return bool(self.venues)

    @property
    def tracks_preprints(self) -> bool:
        return bool(self.preprint_sources or self.categories)


def normalize_watchlist_slug(raw: str) -> str:
    slug = (raw or "").strip().lower()
    if not slug or not _SLUG_RE.match(slug):
        raise ValueError(
            f"invalid watchlist slug {raw!r}; use 1-64 lowercase letters, digits, '-' or '_' starting with a letter/digit"
        )
    return slug


def _dedupe_clean(items: list[str] | None, *, lower: bool = False) -> list[str]:
    out: list[str] = []
    seen: set[str] = set()
    for raw in items or []:
        val = raw.strip()
        if not val:
            continue
        norm = val.lower() if lower else val
        key = norm.casefold()
        if key not in seen:
            seen.add(key)
            out.append(norm)
    return out


def build_watchlist(
    slug: str,
    *,
    name: str | None = None,
    description: str | None = None,
    query: str | None = None,
    scope: str | None = None,
    venues: list[str] | None = None,
    preprint_sources: list[str] | None = None,
    categories: list[str] | None = None,
    days: int | None = None,
    limit: int | None = None,
) -> Watchlist:
    clean_slug = normalize_watchlist_slug(slug)
    clean_name = (name or "").strip() or clean_slug.replace("-", " ").replace("_", " ").title()
    clean_desc = description.strip() if isinstance(description, str) and description.strip() else None
    clean_query = query.strip() if isinstance(query, str) and query.strip() else None
    clean_scope = scope.strip() if isinstance(scope, str) and scope.strip() else None
    if clean_scope is not None and clean_scope not in VALID_SEARCH_SCOPES:
        raise ValueError(f"unsupported scope: {clean_scope}; available: {', '.join(VALID_SEARCH_SCOPES)}")

    if clean_query:
        if clean_query.count("(") != clean_query.count(")"):
            raise ValueError("unbalanced parentheses in query")
        if clean_query.count('"') % 2 != 0:
            raise ValueError("unclosed quote in query")

    clean_venues = _dedupe_clean(venues)
    clean_preprints = _dedupe_clean(preprint_sources, lower=True)
    bad_preprints = [src for src in clean_preprints if src not in _SUPPORTED_PREPRINT_SOURCES]
    if bad_preprints:
        raise ValueError(
            f"unsupported preprint sources: {', '.join(bad_preprints)}; available: {', '.join(DEFAULT_PREPRINT_SOURCES)}"
        )
    clean_categories = _dedupe_clean(categories)

    if not (clean_venues or clean_preprints or clean_categories or clean_query):
        raise ValueError("provide at least one of venues, preprint_sources, categories, or query")

    effective_days = 7 if days is None else int(days)
    if effective_days < 1:
        raise ValueError("days must be >= 1")

    effective_limit: int | None = None
    if limit is not None:
        effective_limit = int(limit)
        if not (1 <= effective_limit <= 100):
            raise ValueError("limit must be between 1 and 100")

    return Watchlist(
        slug=clean_slug,
        name=clean_name,
        description=clean_desc,
        query=clean_query,
        scope=clean_scope,
        venues=clean_venues,
        preprint_sources=clean_preprints,
        categories=clean_categories,
        days=effective_days,
        limit=effective_limit,
    )


def inspect_watchlist_venues(venues: list[str], venues_file: Path) -> dict[str, list[str]]:
    catalog = load_venues(venues_file)
    catalog_matched: list[str] = []
    dynamic_openalex: list[str] = []
    for raw in venues:
        try:
            find_venue(catalog, raw)
            catalog_matched.append(raw)
        except ValueError:
            dynamic_openalex.append(raw)
    return {
        "catalog_matched": catalog_matched,
        "dynamic_openalex": dynamic_openalex,
    }


def _load_watchlists_strict(path: Path) -> dict[str, Watchlist]:
    """Load an existing watchlists.yml strictly so corrupt files are never silently clobbered."""
    try:
        data = yaml.safe_load(path.read_text(encoding="utf-8"))
    except (OSError, yaml.YAMLError) as exc:
        raise ValueError(f"cannot read {path}: {exc}") from exc
    if data is None:
        return {}
    if not isinstance(data, dict) or not isinstance(data.get("watchlists", {}), dict):
        raise ValueError(f"invalid watchlists file {path}: expected a top-level 'watchlists' mapping")
    out: dict[str, Watchlist] = {}
    for slug, values in (data.get("watchlists") or {}).items():
        if not isinstance(values, dict):
            raise ValueError(f"invalid watchlists file {path}: entry {slug!r} must be a mapping")
        out[str(slug)] = Watchlist(slug=str(slug), **values)
    return out


def _serialize_watchlist(wl: Watchlist) -> dict[str, Any]:
    item: dict[str, Any] = {"name": wl.name}
    if wl.description:
        item["description"] = wl.description
    if wl.query:
        item["query"] = wl.query
    if wl.scope:
        item["scope"] = wl.scope
    if wl.venues:
        item["venues"] = list(wl.venues)
    if wl.preprint_sources:
        item["preprint_sources"] = list(wl.preprint_sources)
    elif wl.venues and not wl.categories:
        item["preprint_sources"] = []
    if wl.categories:
        item["categories"] = list(wl.categories)
    item["days"] = wl.days
    if wl.limit is not None:
        item["limit"] = wl.limit
    return item


def _write_watchlists_atomic(path: Path, watchlists: dict[str, Watchlist]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    doc = {"watchlists": {slug: _serialize_watchlist(wl) for slug, wl in watchlists.items()}}
    body = yaml.safe_dump(doc, sort_keys=False, allow_unicode=True, width=100)
    content = _WATCHLISTS_HEADER + body
    fd, tmp_name = tempfile.mkstemp(prefix=".watchlists.", suffix=".tmp", dir=str(path.parent))
    tmp_path = Path(tmp_name)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(content)
        os.replace(tmp_path, path)
    except BaseException:
        tmp_path.unlink(missing_ok=True)
        raise


def save_watchlist_entry(
    target_path: Path,
    seed_path: Path | None,
    entry: Watchlist,
    *,
    overwrite: bool = False,
) -> dict[str, Any]:
    if target_path.exists():
        existing = _load_watchlists_strict(target_path)
    elif seed_path is not None and seed_path.exists():
        existing = load_watchlists(seed_path)
    else:
        existing = {}

    already_exists = entry.slug in existing
    if already_exists and not overwrite:
        return {
            "status": "conflict",
            "exists": True,
            "slug": entry.slug,
            "path": str(target_path),
            "existing": existing[entry.slug].model_dump(mode="json", exclude_none=True),
            "error": f"watchlist '{entry.slug}' already exists in {target_path}; confirm with user and pass overwrite=True to replace",
        }

    existing[entry.slug] = entry
    _write_watchlists_atomic(target_path, existing)
    return {
        "status": "ok",
        "action": "updated" if already_exists else "created",
        "slug": entry.slug,
        "path": str(target_path),
        "watchlist": entry.model_dump(mode="json", exclude_none=True),
    }


def delete_watchlist_entry(
    target_path: Path,
    seed_path: Path | None,
    slug: str,
) -> dict[str, Any]:
    clean_slug = normalize_watchlist_slug(slug)
    if target_path.exists():
        existing = _load_watchlists_strict(target_path)
    elif seed_path is not None and seed_path.exists():
        existing = load_watchlists(seed_path)
    else:
        existing = {}

    if clean_slug not in existing:
        available = sorted(existing)
        return {
            "status": "not_found",
            "slug": clean_slug,
            "path": str(target_path),
            "available": available,
            "error": f"unknown watchlist '{clean_slug}'; available: {', '.join(available) or '(none)'}",
        }

    removed = existing.pop(clean_slug)
    _write_watchlists_atomic(target_path, existing)
    return {
        "status": "ok",
        "action": "deleted",
        "slug": clean_slug,
        "path": str(target_path),
        "watchlist": removed.model_dump(mode="json", exclude_none=True),
    }


def load_watchlists(path: str | Path) -> dict[str, Watchlist]:
    target = Path(path)
    if not target.exists():
        return {}
    data = yaml.safe_load(target.read_text(encoding="utf-8")) or {}
    return {
        slug: Watchlist(slug=slug, **values)
        for slug, values in (data.get("watchlists") or {}).items()
    }


def load_preview_preset(path: Path, slug: str) -> Watchlist:
    """Check the selected preset strictly without changing live config compatibility."""
    try:
        data = yaml.safe_load(path.read_text(encoding="utf-8"))
        if not isinstance(data, dict) or set(data) != {"watchlists"} or not isinstance(data["watchlists"], dict):
            raise ValueError("expected a single watchlists mapping")
        presets = data["watchlists"]
        if slug not in presets:
            raise ValueError(f"unknown watchlist {slug}. Choose from {', '.join(map(str, presets))}")
        values = presets[slug]
        if not isinstance(values, dict):
            raise ValueError("expected a mapping of watchlist fields")
        fields = set(Watchlist.model_fields) - {"slug"}
        unknown = set(values) - fields
        if unknown:
            raise ValueError(f"unknown fields {', '.join(map(str, unknown))}. Use {', '.join(sorted(fields))}")
        return Watchlist(slug=slug, **values)
    except (OSError, yaml.YAMLError) as exc:
        raise ValueError(f"check YAML syntax and file access: {exc}") from exc
