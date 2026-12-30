from __future__ import annotations

import os
import tempfile
from pathlib import Path
from typing import Any

import yaml
from pydantic import BaseModel, Field, field_validator, model_validator

DEFAULT_PROVIDERS = ("openalex", "europe_pmc", "pubmed", "crossref", "arxiv")
DEFAULT_PREPRINT_SOURCES = ("arxiv", "biorxiv", "medrxiv")
VALID_SEARCH_SCOPES = ("title_abstract", "title_abstract_keywords", "title", "all", "semantic")
DEFAULT_SEARCH_SCOPE = "title_abstract"
VALID_SORT_ORDERS = ("balanced", "relevance", "recent", "citations")
VALID_PREPRINT_POLICIES = ("auto", "unrestricted")


class HTTPSettings(BaseModel):
    timeout_seconds: float = 20
    max_retries: int = 3
    backoff_seconds: float = 0.5
    max_backoff_seconds: float = 30
    max_retry_wait_seconds: float = 10.0
    cooldown_seconds: float = 60
    consecutive_429_threshold: int = 3
    memory_cache_ttl_seconds: int = 300
    request_budget_per_source: int = 100
    request_budget_window_seconds: float = 60
    max_cache_entries: int = 2048


class ProviderSettings(BaseModel):
    enabled: bool = True
    per_page: int = 60
    semantic_search: bool = True
    rerank: bool = True
    deep_semantic: bool = True
    venue_metrics: bool = True

    @model_validator(mode="before")
    @classmethod
    def _sync_legacy_semantic_flag(cls, data: Any) -> Any:
        if isinstance(data, dict):
            updated = dict(data)
            if "deep_semantic" not in updated and "semantic_search" in updated:
                updated["deep_semantic"] = bool(updated["semantic_search"])
            elif "semantic_search" not in updated and "deep_semantic" in updated:
                updated["semantic_search"] = bool(updated["deep_semantic"])
            return updated
        return data

    @field_validator("per_page")
    @classmethod
    def _positive_per_page(cls, value: int) -> int:
        if value < 1:
            raise ValueError("per_page must be >= 1")
        return value


class RankingSettings(BaseModel):
    topic_weight: float = 0.45
    citation_weight: float = 0.20
    journal_weight: float = 0.15
    freshness_weight: float = 0.15
    consensus_weight: float = 0.05
    coverage_weight: float = 0.40
    bm25_weight: float = 0.30
    proximity_weight: float = 0.20
    semantic_weight: float = 0.10
    title_bm25_weight: float = 3.0
    abstract_bm25_weight: float = 1.0
    freshness_half_life_years: float = 3.0
    preprint_max_ratio: float = 0.10
    journal_preference_weight: float = 0.20
    citation_percentile_weight: float = 0.70
    venue_metrics_top_k: int = 100
    venue_metrics_timeout_seconds: float = 3.0

    @model_validator(mode="after")
    def _validate_weights(self) -> RankingSettings:
        balanced_weights = (
            self.topic_weight,
            self.citation_weight,
            self.journal_weight,
            self.freshness_weight,
            self.consensus_weight,
        )
        if any(w < 0 for w in balanced_weights):
            raise ValueError("ranking weights must be non-negative")
        if sum(balanced_weights) <= 0:
            raise ValueError("balanced ranking weights must not all be zero")

        topic_weights = (
            self.coverage_weight,
            self.bm25_weight,
            self.proximity_weight,
            self.semantic_weight,
        )
        if any(w < 0 for w in topic_weights):
            raise ValueError("topic sub-weights must be non-negative")
        if sum(topic_weights) <= 0:
            raise ValueError("topic sub-weights must not all be zero")

        if self.title_bm25_weight < 0 or self.abstract_bm25_weight < 0:
            raise ValueError("BM25 field weights must be non-negative")
        if self.title_bm25_weight + self.abstract_bm25_weight <= 0:
            raise ValueError("BM25 field weights must not all be zero")

        if self.freshness_half_life_years <= 0:
            raise ValueError("freshness_half_life_years must be positive")
        if not (0.0 <= self.preprint_max_ratio <= 1.0):
            raise ValueError("preprint_max_ratio must be between 0.0 and 1.0")
        if not (0.0 <= self.journal_preference_weight <= 1.0):
            raise ValueError("journal_preference_weight must be between 0.0 and 1.0")
        if not (0.0 <= self.citation_percentile_weight <= 1.0):
            raise ValueError("citation_percentile_weight must be between 0.0 and 1.0")
        if self.venue_metrics_top_k < 1:
            raise ValueError("venue_metrics_top_k must be >= 1")
        if self.venue_metrics_timeout_seconds <= 0:
            raise ValueError("venue_metrics_timeout_seconds must be positive")
        return self


class SearchSettings(BaseModel):
    quick_candidate_limit: int = 300
    deep_candidate_limit: int = 1500
    max_pages_per_query: int = 5
    quick_max_pages_per_query: int = 2
    quick_source_page_budget_seconds: float = 6.0
    default_limit: int = 10
    default_scope: str = DEFAULT_SEARCH_SCOPE
    ranking: RankingSettings = Field(default_factory=RankingSettings)


class TrackingSettings(BaseModel):
    watchlists_file: Path = Path("config/watchlists.yml")
    venues_file: Path = Path("config/venues.yml")
    default_preprint_sources: list[str] = Field(default_factory=lambda: list(DEFAULT_PREPRINT_SOURCES))
    arxiv_page_size: int = 50
    arxiv_min_interval: float = 3.0
    preprint_page_size: int = 100
    max_pages_per_source: int = 3


class Settings(BaseModel):
    http: HTTPSettings = Field(default_factory=HTTPSettings)
    providers: dict[str, ProviderSettings] = Field(
        default_factory=lambda: {name: ProviderSettings(enabled=True) for name in DEFAULT_PROVIDERS}
    )
    search: SearchSettings = Field(default_factory=SearchSettings)
    tracking: TrackingSettings = Field(default_factory=TrackingSettings)
    config_path: Path | None = Field(default=None, exclude=True)

    def enabled_providers(self) -> list[str]:
        return [
            name for name in DEFAULT_PROVIDERS
            if self.providers.get(name, ProviderSettings(enabled=True)).enabled
        ]


ENV_KEY_SPECS: tuple[dict[str, str], ...] = (
    {
        "key": "OPENALEX_API_KEY",
        "label": "OpenAlex API key",
        "url": "https://openalex.org/settings/api",
        "benefit": "free; avoids anonymous 503/429 pauses, enables cursor paging & higher limits",
    },
    {
        "key": "CONTACT_EMAIL",
        "label": "Contact email",
        "url": "",
        "benefit": "enters Crossref Polite Pool (much faster) and identifies requests to OpenAlex/PubMed/arXiv",
    },
    {
        "key": "NCBI_API_KEY",
        "label": "NCBI (PubMed) API key",
        "url": "https://account.ncbi.nlm.nih.gov/settings/",
        "benefit": "free; raises PubMed rate limit from 3 to 10 req/s",
    },
)


def user_config_dir() -> Path:
    return Path(os.getenv("RESEARCHLIB_CONFIG_DIR", "~/.config/researchlib")).expanduser()


def user_env_path() -> Path:
    return user_config_dir() / ".env"


def user_watchlists_path() -> Path:
    return user_config_dir() / "watchlists.yml"


def writable_watchlists_path(settings: Settings) -> Path:
    """Return the safe writable watchlists.yml path without mutating bundled defaults."""
    current = settings.tracking.watchlists_file
    repo_dir = repo_config_dir().resolve()
    try:
        current_parent = current.resolve().parent
    except OSError:
        current_parent = current.parent
    if current_parent == repo_dir:
        return user_watchlists_path()
    return current


def read_env_file(path: Path | None = None) -> dict[str, str]:
    target = path if path is not None else user_env_path()
    values: dict[str, str] = {}
    if not target.exists():
        return values
    for raw_line in target.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        if key and key.replace("_", "").isalnum():
            values[key] = value.strip().strip("\"'")
    return values


def _format_env_value(value: str) -> str:
    cleaned = value.strip()
    if any(ch in cleaned for ch in (" ", "#", '"', "'", "\t")):
        escaped = cleaned.replace("\\", "\\\\").replace('"', '\\"')
        return f'"{escaped}"'
    return cleaned


def save_env_values(updates: dict[str, str | None], path: Path | None = None) -> Path:
    """Atomically update keys in ~/.config/researchlib/.env with 0600 permissions."""
    target = path if path is not None else user_env_path()
    target.parent.mkdir(parents=True, exist_ok=True)
    existing_lines = target.read_text(encoding="utf-8").splitlines() if target.exists() else []
    normalized: dict[str, str | None] = {}
    for raw_key, raw_val in updates.items():
        key = raw_key.strip()
        if not key or not key.replace("_", "").isalnum():
            raise ValueError(f"invalid environment variable name: {raw_key!r}")
        if raw_val is None or not str(raw_val).strip():
            normalized[key] = None
        else:
            val = str(raw_val).strip()
            if "\n" in val or "\r" in val:
                raise ValueError(f"newline not allowed in value for {key}")
            normalized[key] = val

    out_lines: list[str] = []
    seen: set[str] = set()
    for raw_line in existing_lines:
        stripped = raw_line.strip()
        if stripped and not stripped.startswith("#") and "=" in stripped:
            key = stripped.split("=", 1)[0].strip()
            if key in normalized:
                seen.add(key)
                val = normalized[key]
                if val is not None:
                    out_lines.append(f"{key}={_format_env_value(val)}")
                continue
        out_lines.append(raw_line)
    for key, val in normalized.items():
        if key not in seen and val is not None:
            out_lines.append(f"{key}={_format_env_value(val)}")

    content = ("\n".join(out_lines) + "\n") if out_lines else ""
    fd, tmp_name = tempfile.mkstemp(prefix=".env.", suffix=".tmp", dir=str(target.parent))
    tmp_path = Path(tmp_name)
    try:
        try:
            os.fchmod(fd, 0o600)
        except (AttributeError, OSError):
            pass
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(content)
        os.replace(tmp_path, target)
        try:
            os.chmod(target, 0o600)
        except OSError:
            pass
    except BaseException:
        tmp_path.unlink(missing_ok=True)
        raise

    for key, val in normalized.items():
        if val is None:
            os.environ.pop(key, None)
        else:
            os.environ[key] = val
    return target


def repo_config_dir() -> Path:
    package = Path(__file__).resolve().parent
    bundled = package / "defaults"
    return bundled if bundled.is_dir() else package.parents[1] / "config"


def load_dotenv(path: Path | None = None) -> None:
    candidates = [path] if path is not None else [Path(".env"), user_config_dir() / ".env"]
    for candidate in candidates:
        if not candidate.exists():
            continue
        for raw_line in candidate.read_text(encoding="utf-8").splitlines():
            line = raw_line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, value = line.split("=", 1)
            key = key.strip()
            if key and key.replace("_", "").isalnum():
                os.environ.setdefault(key, value.strip().strip("\"'"))


def resolve_config_file(path: str | Path, *, base_dir: Path | None = None) -> Path:
    target = Path(path).expanduser()
    repo_dir = repo_config_dir().resolve()
    if target.is_absolute():
        return target
    if target.exists() and target.resolve().parent != repo_dir:
        return target
    candidates: list[Path] = []
    if base_dir is not None and base_dir.resolve() != repo_dir:
        candidates.extend([base_dir / target, base_dir / target.name])
    user_dir = user_config_dir()
    candidates.extend([user_dir / target.name, repo_dir / target.name])
    for candidate in candidates:
        if candidate.exists():
            return candidate
    return target


def _discover_main_config(path: Path | None = None) -> Path | None:
    if path is not None:
        return Path(path).expanduser()
    env_path = os.getenv("RESEARCHLIB_CONFIG")
    if env_path:
        return Path(env_path).expanduser()
    user_dir = user_config_dir()
    candidates = [
        Path("config/default.yaml"),
        user_dir / "config.yaml",
        user_dir / "default.yaml",
        repo_config_dir() / "default.yaml",
    ]
    for candidate in candidates:
        if candidate.exists():
            return candidate
    return None


def load_settings(path: Path | None = None) -> Settings:
    load_dotenv()
    config_path = _discover_main_config(path)
    data: dict[str, Any] = yaml.safe_load(config_path.read_text(encoding="utf-8")) if config_path and config_path.exists() else {}
    raw = data or {}
    # Ensure all known providers have explicit defaults when a partial providers dict is supplied.
    providers_data = dict(raw.get("providers") or {})
    for name in DEFAULT_PROVIDERS:
        providers_data.setdefault(name, {"enabled": True})
    raw = {**raw, "providers": providers_data}
    settings = Settings.model_validate(raw)
    base_dir = config_path.parent if config_path else None
    settings.tracking.venues_file = resolve_config_file(settings.tracking.venues_file, base_dir=base_dir)
    settings.tracking.watchlists_file = resolve_config_file(settings.tracking.watchlists_file, base_dir=base_dir)
    settings.config_path = config_path
    return settings
