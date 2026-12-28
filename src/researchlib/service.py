"""Multi-source live search with provider isolation and explicit coverage status."""
from __future__ import annotations

import math
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass, field
from datetime import date
from typing import Any

import httpx

from .config import (
    DEFAULT_PROVIDERS,
    VALID_PREPRINT_POLICIES,
    VALID_SEARCH_SCOPES,
    VALID_SORT_ORDERS,
    ProviderSettings,
    Settings,
)
from .http import HTTPClient, RequestBudgetExceeded, SourceCoolingDown, sanitize_error_message
from .merge import MergedRecord, merge_records
from .models import PaperRecord, RealtimeSearchResult, SearchFilters
from .progress import ProgressCallback, emit_progress
from .providers import CrossrefProvider, EuropePMCProvider, OpenAlexProvider, ProviderRegistry, PubMedProvider
from .providers.arxiv import ArxivProvider
from .providers.utils import AuthorSpec, author_name_matches, normalize_orcid, parse_author_spec
from .query import matches_boolean_query, parse_query, plain_variants
from .ranking import rank_records
from .venues import Venue

SUPPORTED_SEARCH_SOURCES = set(DEFAULT_PROVIDERS)


def build_registry(
    settings: Settings,
    http: HTTPClient,
    *,
    sources: list[str] | None = None,
) -> ProviderRegistry:
    registry = ProviderRegistry()
    constructors = {
        "openalex": lambda cfg: OpenAlexProvider(
            http,
            cfg.per_page,
            cfg.deep_semantic,
            rerank=cfg.rerank,
            venue_metrics=cfg.venue_metrics,
        ),
        "europe_pmc": lambda cfg: EuropePMCProvider(http, cfg.per_page),
        "pubmed": lambda cfg: PubMedProvider(http, cfg.per_page),
        "crossref": lambda cfg: CrossrefProvider(http, cfg.per_page),
        "arxiv": lambda cfg: ArxivProvider(http, min(cfg.per_page, 100), settings.tracking.arxiv_min_interval),
    }
    if sources is not None:
        normalized = list(dict.fromkeys(s.strip().lower() for s in sources if s.strip()))
        invalid = set(normalized) - SUPPORTED_SEARCH_SOURCES
        if invalid:
            raise ValueError(
                f"unsupported search source(s): {', '.join(sorted(invalid))}; "
                f"available: {', '.join(DEFAULT_PROVIDERS)}"
            )
        selected = normalized
    else:
        selected = [
            name for name in DEFAULT_PROVIDERS
            if settings.providers.get(name, ProviderSettings(enabled=True)).enabled
        ]
    for name in selected:
        config = settings.providers.get(name, ProviderSettings(enabled=True))
        registry.register(constructors[name](config))
    return registry


@dataclass
class ProviderResult:
    records: list[PaperRecord] = field(default_factory=list)
    failures: dict[str, str] = field(default_factory=dict)
    notes: list[str] = field(default_factory=list)
    truncated: bool = False
    request_count: int = 0
    elapsed_seconds: float = 0.0


def _author_matches_record(record: PaperRecord, spec: AuthorSpec, *, role: str = "any") -> bool:
    if not record.authors:
        return True
    if role == "first":
        pool = record.authors[:1]
    elif role == "last":
        pool = record.authors[-1:]
    elif role == "corresponding":
        corresponding = [a for a in record.authors if a.is_corresponding]
        pool = corresponding or record.authors[-1:]
    else:
        pool = record.authors

    if spec.kind == "orcid":
        pool_orcids = [norm for a in pool if (norm := normalize_orcid(a.orcid))]
        if pool_orcids:
            return spec.value in pool_orcids
        # Some providers omit ORCIDs in returned author lists even when filtering by ORCID upstream.
        return role == "any"
    if spec.kind == "openalex":
        # OpenAlex filtered upstream by authorships.author.id.
        return True
    return any(author_name_matches(a.name, spec) for a in pool)


def _matches_filters(record: PaperRecord, filters: SearchFilters) -> bool:
    if filters.from_year or filters.to_year:
        if record.year is None:
            return False
        if filters.from_year and record.year < filters.from_year:
            return False
        if filters.to_year and record.year > filters.to_year:
            return False
    if filters.start_date or filters.end_date:
        rec_date = record.published_date or (f"{record.year:04d}-01-01" if record.year else None)
        if not rec_date:
            return False
        if filters.start_date and len(rec_date) >= 10 and rec_date[:10] < filters.start_date:
            return False
        if filters.end_date and len(rec_date) >= 10 and rec_date[:10] > filters.end_date:
            return False
        if filters.start_date and len(rec_date) < 10 and rec_date[:4] < filters.start_date[:4]:
            return False
        if filters.end_date and len(rec_date) < 10 and rec_date[:4] > filters.end_date[:4]:
            return False
    if not filters.include_preprints:
        if record.publication_status == "preprint" or record.document_type == "preprint":
            return False
    if filters.effective_authors:
        specs = [parse_author_spec(a) for a in filters.effective_authors]
        checks = [_author_matches_record(record, spec, role=filters.author_role) for spec in specs]
        if filters.author_match == "all":
            if not all(checks):
                return False
        elif not any(checks):
            return False
    if filters.effective_venues and not filters.venue_issns and record.source in {"openalex", "crossref"}:
        if not record.journal:
            return False
        journal_cf = record.journal.casefold()
        wanted = [v.strip().casefold() for v in filters.effective_venues if v.strip().casefold() != "arxiv"]
        if wanted and not any(journal_cf == w or journal_cf.startswith(w + " (") or w in journal_cf for w in wanted):
            return False
    return True


def _semantic_branch_skip_reason(query: str, filters: SearchFilters) -> str | None:
    """Return a reason to skip OpenAlex semantic supplement if filters cannot be reliably verified."""
    if filters.effective_authors:
        specs = [parse_author_spec(a) for a in filters.effective_authors]
        if any(s.kind in {"openalex", "orcid"} for s in specs):
            return "OpenAlex deep semantic skipped: author ID/ORCID filter not supported on search.semantic"
    if filters.effective_venues and not filters.venue_issns:
        return "OpenAlex deep semantic skipped: unverified venue name cannot be filtered on search.semantic"
    return None


class SearchService:
    def __init__(self, registry: ProviderRegistry, settings: Settings):
        self.registry, self.settings = registry, settings
        self.last_timings: dict[str, Any] = {}

    def search(
        self,
        query: str | list[str] | None,
        *,
        mode: str = "quick",
        sort: str | None = None,
        result_limit: int = 10,
        candidate_limit: int | None = None,
        filters: SearchFilters | None = None,
        on_progress: ProgressCallback | None = None,
        reference_date: date | None = None,
        venue_catalog: dict[str, Venue] | None = None,
    ) -> RealtimeSearchResult:
        t_start = time.perf_counter()
        if mode not in {"quick", "deep"}:
            raise ValueError("mode must be quick or deep")
        raw_queries = [] if query is None else ([query] if isinstance(query, str) else list(query))
        queries = list(dict.fromkeys(q.strip() for q in raw_queries if q.strip()))
        effective_sort = sort if sort is not None else ("balanced" if queries else "recent")
        if effective_sort not in VALID_SORT_ORDERS:
            raise ValueError(f"sort must be one of: {', '.join(VALID_SORT_ORDERS)}")
        filters = (filters or SearchFilters()).model_copy(update={"sort": effective_sort})
        if filters.preprint_policy not in VALID_PREPRINT_POLICIES:
            raise ValueError(f"preprint_policy must be one of: {', '.join(VALID_PREPRINT_POLICIES)}")
        if not queries and not filters.effective_authors:
            raise ValueError("a non-empty query or author filter is required")
        if filters.scope not in VALID_SEARCH_SCOPES:
            raise ValueError(f"unsupported scope: {filters.scope}; available: {', '.join(VALID_SEARCH_SCOPES)}")
        if filters.author_role not in {"any", "first", "last", "corresponding"}:
            raise ValueError("author_role must be any, first, last, or corresponding")
        if filters.author_match not in {"any", "all"}:
            raise ValueError("author_match must be any or all")
        if filters.from_year and filters.to_year and filters.from_year > filters.to_year:
            raise ValueError("from_year must be <= to_year")
        if filters.start_date and filters.end_date and filters.start_date > filters.end_date:
            raise ValueError("from_date must be <= to_date")
        target = candidate_limit if candidate_limit is not None else (
            self.settings.search.quick_candidate_limit if mode == "quick"
            else self.settings.search.deep_candidate_limit
        )
        if target < 1:
            raise ValueError("candidate_limit must be positive")
        limit = min(max(result_limit, 1), 100)
        providers = self.registry.enabled()
        if not filters.include_preprints:
            providers = [p for p in providers if p.name != "arxiv"]
        if filters.effective_venues and not any(v.strip().casefold() == "arxiv" for v in filters.effective_venues):
            providers = [p for p in providers if p.name != "arxiv"]
        if filters.effective_authors:
            author_specs = [parse_author_spec(a) for a in filters.effective_authors]
            if all(s.kind == "openalex" for s in author_specs):
                providers = [p for p in providers if p.name == "openalex"]
            elif all(s.kind in {"orcid", "openalex"} for s in author_specs):
                providers = [p for p in providers if p.name != "arxiv"]
        quota = max(1, math.ceil(target / max(len(providers), 1)))
        batches: dict[str, ProviderResult] = {}
        failures: dict[str, str] = {}
        ranking_notes: list[str] = []
        if not providers:
            failures["configuration"] = "no enabled search providers for the requested filters"
        candidate_truncated = False
        total_providers = len(providers)
        if providers:
            emit_progress(
                on_progress,
                f"Searching {total_providers} source(s) ({', '.join(p.name for p in providers)})...",
            )
        completed = 0
        effective_queries = queries or [""]
        with ThreadPoolExecutor(max_workers=min(len(providers), 8) or 1) as executor:
            futures = {
                executor.submit(self._fetch_provider, provider, effective_queries, quota, filters, mode): provider.name
                for provider in providers
            }
            for future in as_completed(futures):
                name = futures[future]
                completed += 1
                try:
                    found = future.result()
                    batches[name] = found
                    note = f"{name} ({len(found.records)})" if not found.failures else f"{name} (partial)"
                except Exception as exc:
                    batches[name] = ProviderResult(
                        failures={name: sanitize_error_message(f"{type(exc).__name__}: {exc}")}
                    )
                    note = f"{name} (failed)"
                emit_progress(on_progress, f"Searching ({completed}/{total_providers}): {note}")
        # Completion order drives progress only. Merge precedence follows the registry.
        collected: list[PaperRecord] = []
        succeeded_providers = 0
        per_source_timings: dict[str, dict[str, Any]] = {}
        for provider in providers:
            batch = batches[provider.name]
            collected.extend(batch.records)
            failures.update(batch.failures)
            ranking_notes.extend(batch.notes)
            candidate_truncated |= batch.truncated
            if not batch.failures or batch.records:
                succeeded_providers += 1
            per_source_timings[provider.name] = {
                "elapsed_seconds": round(batch.elapsed_seconds, 4),
                "requests": batch.request_count,
                "records": len(batch.records),
            }

        emit_progress(on_progress, f"Merging & ranking {len(collected)} candidate(s)...")
        t_merge = time.perf_counter()
        merged = merge_records(collected)
        merge_elapsed = time.perf_counter() - t_merge

        # Optional batched OpenAlex journal metrics lookup for balanced sort (top-K unique journals)
        t_venue = time.perf_counter()
        venue_requests = 0
        if effective_sort == "balanced" and merged:
            openalex_provider = next((p for p in providers if p.name == "openalex"), None)
            if (
                openalex_provider is not None
                and getattr(openalex_provider, "venue_metrics", False)
                and hasattr(openalex_provider, "fetch_source_metrics")
            ):
                venue_requests = self._enrich_venue_metrics(
                    openalex_provider,
                    merged,
                    queries,
                    ranking_notes,
                    active_source_count=max(succeeded_providers, 1),
                )
        venue_elapsed = time.perf_counter() - t_venue

        relax_preprint_cap = (
            filters.preprint_policy == "unrestricted"
            or ([p.name for p in providers] == ["arxiv"])
            or any(v.strip().casefold() == "arxiv" for v in filters.effective_venues)
        )

        t_rank = time.perf_counter()
        ranked = rank_records(
            merged,
            queries,
            sort=effective_sort,
            ranking_settings=self.settings.search.ranking,
            active_source_count=max(succeeded_providers, 1),
            reference_date=reference_date,
            venue_catalog=venue_catalog,
            preprint_policy=filters.preprint_policy,
            limit=limit,
            relax_preprint_cap=relax_preprint_cap,
        )
        rank_elapsed = time.perf_counter() - t_rank

        display_truncated = len(ranked) > limit
        shown = ranked[:limit]
        if failures and not shown:
            status = "error"
        elif failures:
            status = "partial"
        else:
            status = "ok"

        self.last_timings = {
            "total_seconds": round(time.perf_counter() - t_start, 4),
            "merge_seconds": round(merge_elapsed, 4),
            "venue_metrics_seconds": round(venue_elapsed, 4),
            "venue_metrics_requests": venue_requests,
            "rank_seconds": round(rank_elapsed, 4),
            "sources": per_source_timings,
        }

        return RealtimeSearchResult(
            status=status,
            query=queries[0] if len(queries) == 1 else (" | ".join(queries) if queries else ""),
            sources=[p.name for p in providers],
            scope=filters.scope,
            sort=effective_sort,
            preprint_policy=filters.preprint_policy,
            returned=len(shown),
            raw_candidates=len(collected),
            unique_candidates=len(merged),
            has_more=candidate_truncated or display_truncated,
            candidates_truncated=candidate_truncated,
            display_truncated=display_truncated,
            failures=failures,
            ranking_notes=list(dict.fromkeys(ranking_notes)),
            results=shown,
        )

    def _enrich_venue_metrics(
        self,
        openalex_provider: Any,
        merged: list[MergedRecord],
        queries: list[str],
        ranking_notes: list[str],
        *,
        active_source_count: int,
    ) -> int:
        cfg = self.settings.search.ranking
        # Initial topic-only ranking to pick top-K unique journals for at most ONE batch query
        prelim = rank_records(
            merged,
            queries,
            sort="relevance",
            ranking_settings=cfg,
            active_source_count=active_source_count,
        )
        top_papers = [hit.paper for hit in prelim[: cfg.venue_metrics_top_k]]
        source_ids: list[str] = []
        issns: list[str] = []
        for paper in top_papers:
            if paper.journal_2yr_mean_citedness is not None:
                continue
            if paper.journal_openalex_id:
                source_ids.append(paper.journal_openalex_id)
            elif paper.journal_issns:
                issns.extend(paper.journal_issns)
        source_ids = list(dict.fromkeys(source_ids))
        issns = list(dict.fromkeys(issns))
        if not source_ids and not issns:
            return 0
        try:
            by_id, by_issn = openalex_provider.fetch_source_metrics(
                source_ids=source_ids,
                issns=issns if not source_ids else [],
                timeout=cfg.venue_metrics_timeout_seconds,
            )
        except Exception as exc:
            ranking_notes.append(
                f"OpenAlex journal metrics skipped: {sanitize_error_message(f'{type(exc).__name__}: {exc}')}"
            )
            return 1
        for item in merged:
            paper = item.paper
            if paper.journal_2yr_mean_citedness is not None:
                continue
            if paper.journal_openalex_id and paper.journal_openalex_id in by_id:
                paper.journal_2yr_mean_citedness = by_id[paper.journal_openalex_id]
                continue
            for issn in paper.journal_issns:
                if issn in by_issn:
                    paper.journal_2yr_mean_citedness = by_issn[issn]
                    break
        return 1

    def _fetch_provider(
        self, provider, queries: list[str], quota: int, filters: SearchFilters, mode: str = "quick",
    ) -> ProviderResult:
        t0 = time.perf_counter()
        result = ProviderResult()
        has_query = bool(queries and queries[0])
        is_openalex = provider.name == "openalex"

        # Deep mode OpenAlex budget allocation:
        # 1/4 (max 50) semantic, 1/4 recent (for balanced), remainder normal keyword search.
        semantic_enabled = False
        if (
            has_query
            and mode == "deep"
            and is_openalex
            and getattr(provider, "semantic_search", False)
            and filters.scope != "semantic"
        ):
            skip_reason = _semantic_branch_skip_reason(queries[0], filters)
            if skip_reason:
                result.notes.append(skip_reason)
            else:
                semantic_enabled = True

        recent_enabled = (
            has_query
            and mode == "deep"
            and is_openalex
            and filters.sort == "balanced"
            and filters.scope != "semantic"
        )

        semantic_quota = min(50, max(1, quota // 4)) if semantic_enabled else 0
        recent_quota = max(1, quota // 4) if recent_enabled else 0
        normal_quota = max(1, quota - semantic_quota - recent_quota)

        # Quick balanced mode: add rerank=true directly on eligible OpenAlex keyword request
        use_rerank = (
            has_query
            and mode == "quick"
            and is_openalex
            and filters.sort == "balanced"
            and filters.scope != "semantic"
            and getattr(provider, "rerank", False)
        )
        normal_filters = filters.model_copy(update={"rerank": use_rerank})

        provider_queries: list[tuple[str, str]] = []
        for query_index, query in enumerate(queries):
            if provider.name == "crossref" and query:
                variants = plain_variants(query, max_variants=1 if mode == "quick" else 6)
                provider_queries.extend((f"q{query_index + 1}v{i + 1}", variant) for i, variant in enumerate(variants))
            else:
                provider_queries.append((f"q{query_index + 1}", query))
        query_quota = max(1, math.ceil(normal_quota / max(len(provider_queries), 1)))
        for idx_q, (query_key, query) in enumerate(provider_queries):
            if (
                idx_q > 0
                and mode == "quick"
                and self.settings.search.quick_source_page_budget_seconds > 0
                and (time.perf_counter() - t0) >= self.settings.search.quick_source_page_budget_seconds
            ):
                result.truncated = True
                break
            self._fetch_query(
                provider,
                query,
                query_key,
                query_quota,
                normal_filters,
                result,
                mode=mode,
                provider_started_at=t0,
                is_enhancement=False,
            )

        if recent_enabled:
            recent_filters = filters.model_copy(update={"sort": "recent", "rerank": False})
            self._fetch_query(
                provider,
                queries[0],
                "recent:q1",
                recent_quota,
                recent_filters,
                result,
                mode=mode,
                provider_started_at=t0,
                is_enhancement=True,
            )

        if semantic_enabled:
            semantic_filters = filters.model_copy(update={"semantic": True, "rerank": False})
            parsed_q = parse_query(queries[0])
            self._fetch_query(
                provider,
                queries[0],
                "semantic:q1",
                semantic_quota,
                semantic_filters,
                result,
                mode=mode,
                provider_started_at=t0,
                is_enhancement=True,
                verify_boolean=queries[0] if parsed_q.has_boolean else None,
            )

        result.elapsed_seconds = time.perf_counter() - t0
        return result

    def _fetch_query(
        self,
        provider,
        query: str,
        query_key: str,
        quota: int,
        filters: SearchFilters,
        result: ProviderResult,
        *,
        mode: str = "quick",
        provider_started_at: float | None = None,
        is_enhancement: bool = False,
        verify_boolean: str | None = None,
    ) -> None:
        cursor = None
        examined = 0
        accepted = 0
        base_page_size = getattr(provider, "per_page", getattr(provider, "page_size", 60))
        page_size = min(base_page_size, quota)
        active_filters = filters
        max_pages = (
            min(self.settings.search.max_pages_per_query, self.settings.search.quick_max_pages_per_query)
            if mode == "quick"
            else self.settings.search.max_pages_per_query
        )
        max_pages = max(1, max_pages)
        started_at = provider_started_at if provider_started_at is not None else time.perf_counter()
        try:
            for page_idx in range(max_pages):
                try:
                    try:
                        page = provider.discover(query, active_filters, cursor, per_page=page_size)
                    except TypeError:
                        page = provider.discover(query, active_filters, cursor)
                    result.request_count += page.request_count
                    if page_idx == 0 and active_filters.rerank and not page.reranked:
                        result.notes.append("OpenAlex rerank unavailable (meta.reranked=false); used local ranking")
                except Exception as exc:
                    # Graceful fallback when rerank=true fails on OpenAlex: retry once without rerank,
                    # except when the source is already cooling down, out of budget, or unreachable.
                    non_retryable_fallback = isinstance(
                        exc,
                        (SourceCoolingDown, RequestBudgetExceeded, httpx.TimeoutException, httpx.ConnectError),
                    )
                    if page_idx == 0 and active_filters.rerank and not is_enhancement and not non_retryable_fallback:
                        result.notes.append(
                            f"OpenAlex rerank failed ({sanitize_error_message(f'{type(exc).__name__}: {exc}')}); "
                            "fell back to standard search"
                        )
                        active_filters = active_filters.model_copy(update={"rerank": False})
                        try:
                            page = provider.discover(query, active_filters, cursor, per_page=page_size)
                        except TypeError:
                            page = provider.discover(query, active_filters, cursor)
                        result.request_count += page.request_count
                    else:
                        raise
                examined_before_page = examined
                page_accepted = 0
                for record in page.records:
                    examined += 1
                    if not _matches_filters(record, active_filters):
                        continue
                    if verify_boolean:
                        haystack = f"{record.title} {record.abstract or ''}"
                        if not matches_boolean_query(haystack, verify_boolean):
                            continue
                    accepted += 1
                    page_accepted += 1
                    record.source_rank = examined
                    record.query_ranks[f"{provider.name}:{query_key}"] = examined
                    result.records.append(record)
                    if accepted >= quota:
                        break
                if accepted >= quota:
                    if page.next_cursor or len(page.records) > examined - examined_before_page:
                        result.truncated = True
                    if not page.done:
                        result.truncated = True
                    break
                if page.done or not page.next_cursor:
                    break
                # Early-stop pagination when a soft-filtering upstream (e.g. Crossref query.author)
                # returns a large page with almost no locally matching records.
                if len(page.records) >= 20 and (
                    page_accepted == 0 or (mode == "quick" and page_accepted / len(page.records) < 0.15)
                ):
                    result.truncated = True
                    break
                # In quick mode, avoid chaining extra pages on a slow provider once the per-source
                # time budget has already been spent.
                if (
                    mode == "quick"
                    and self.settings.search.quick_source_page_budget_seconds > 0
                    and (time.perf_counter() - started_at) >= self.settings.search.quick_source_page_budget_seconds
                ):
                    result.truncated = True
                    break
                cursor = page.next_cursor
            else:
                if cursor:
                    result.truncated = True
        except Exception as exc:
            safe_err = sanitize_error_message(f"{type(exc).__name__}: {exc}")
            if is_enhancement:
                result.notes.append(f"{provider.name}:{query_key} enhancement degraded: {safe_err}")
            else:
                result.failures[f"{provider.name}:{query_key}"] = safe_err
