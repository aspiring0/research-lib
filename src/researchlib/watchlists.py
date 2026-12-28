from __future__ import annotations

from pathlib import Path

import yaml
from pydantic import BaseModel, Field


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
