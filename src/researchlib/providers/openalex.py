from __future__ import annotations

import os
from typing import Any, Literal
from urllib.parse import quote

import httpx

from ..http import HTTPClient
from ..models import DiscoveryPage, PaperRecord, SearchFilters
from ..query import openalex_query, plain_query
from ..venues import Venue, normalize_issn, normalize_venue_name
from .base import Provider
from .utils import (
    author_names,
    clean_text,
    extract_arxiv_id,
    normalize_doi,
    normalize_openalex_id,
    normalize_pmcid,
    normalize_pmid,
    parse_author_spec,
    provenance,
)


def restore_abstract(index: dict[str, list[int]] | None) -> str | None:
    if not index:
        return None
    positions = [(position, word) for word, indexes in index.items() for position in indexes]
    if not positions:
        return None
    positions.sort()
    return " ".join(word for _, word in positions)


OPENALEX_SELECT = (
    "id,doi,title,display_name,authorships,publication_year,primary_location,"
    "type,abstract_inverted_index,cited_by_count,citation_normalized_percentile,"
    "open_access,ids,publication_date"
)


OPENALEX_SCOPE_PARAMS = {
    "title_abstract": "search.title_and_abstract",
    "title_abstract_keywords": "search.title_abstract_keywords",
    "title": "search.title",
    "all": "search",
    "semantic": "search.semantic",
}


def _normalize_source_id(value: str | None) -> str | None:
    if not value:
        return None
    suffix = str(value).strip().rsplit("/", 1)[-1].upper()
    if suffix.startswith("S") and suffix[1:].isdigit():
        return suffix
    return None


class OpenAlexProvider(Provider):
    name = "openalex"
    url = "https://api.openalex.org/works"
    sources_url = "https://api.openalex.org/sources"

    def __init__(
        self,
        http: HTTPClient,
        per_page: int = 60,
        semantic_search: bool = True,
        *,
        rerank: bool = True,
        venue_metrics: bool = True,
    ):
        self.http = http
        self.per_page = min(per_page, 100)
        self.semantic_search = semantic_search
        self.rerank = rerank
        self.venue_metrics = venue_metrics

    @staticmethod
    def _request_params() -> dict[str, str]:
        return {
            key: value
            for key, env in (("api_key", "OPENALEX_API_KEY"), ("mailto", "CONTACT_EMAIL"))
            if (value := os.getenv(env))
        }

    def discover(
        self,
        query: str,
        filters: SearchFilters,
        cursor: str | None = None,
        *,
        per_page: int | None = None,
    ) -> DiscoveryPage:
        has_query = bool(query and query.strip())
        semantic = has_query and (filters.semantic or filters.scope == "semantic")
        search_param = "search.semantic" if semantic else OPENALEX_SCOPE_PARAMS.get(filters.scope, "search.title_and_abstract")
        requested_page_size = min(per_page or self.per_page, 100)
        effective_page_size = min(requested_page_size, 50) if semantic else requested_page_size
        compiled = (plain_query(query) if semantic else openalex_query(query)) if has_query else ""
        params: dict[str, Any] = {
            "per-page": effective_page_size,
            "select": OPENALEX_SELECT,
            **self._request_params(),
        }
        if has_query:
            params[search_param] = compiled
        key = params.get("api_key")
        if not semantic:
            if key:
                params["cursor"] = cursor or "*"
            else:
                params["page"] = int(cursor.removeprefix("p:")) if cursor else 1
            if filters.sort == "recent" or (not has_query and filters.sort in {"relevance", "balanced"}):
                params["sort"] = "publication_date:desc"
            elif filters.sort == "citations":
                params["sort"] = "cited_by_count:desc"
            # Never pass invalid sort=balanced upstream; leave sort unset for OpenAlex relevance.
            if (
                filters.rerank
                and has_query
                and "sort" not in params
                and cursor is None
            ):
                params["rerank"] = "true"
        clauses = []
        if semantic:
            from_y = filters.from_year or (int(filters.start_date[:4]) if filters.start_date else None)
            to_y = filters.to_year or (int(filters.end_date[:4]) if filters.end_date else None)
            if from_y:
                clauses.append(f"publication_year:>{from_y - 1}")
            if to_y:
                clauses.append(f"publication_year:<{to_y + 1}")
            if filters.venue_issns:
                clauses.append(f"primary_location.source.issn:{'|'.join(filters.venue_issns)}")
        else:
            start_date = filters.start_date or (f"{filters.from_year}-01-01" if filters.from_year else None)
            end_date = filters.end_date or (f"{filters.to_year}-12-31" if filters.to_year else None)
            if start_date:
                clauses.append(f"from_publication_date:{start_date}")
            if end_date:
                clauses.append(f"to_publication_date:{end_date}")
            if filters.venue_issns:
                clauses.append(f"primary_location.source.issn:{'|'.join(filters.venue_issns)}")
            author_specs = [parse_author_spec(a) for a in filters.effective_authors]
            if author_specs:
                orcids = [s.value for s in author_specs if s.kind == "orcid"]
                oa_ids = [s.value for s in author_specs if s.kind == "openalex"]
                names = [s.value for s in author_specs if s.kind == "name"]
                if filters.author_match == "all":
                    clauses.extend(f"authorships.author.orcid:{v}" for v in orcids)
                    clauses.extend(f"authorships.author.id:{v}" for v in oa_ids)
                    clauses.extend(f"raw_author_name.search:{v}" for v in names)
                else:
                    if orcids:
                        clauses.append(f"authorships.author.orcid:{'|'.join(orcids)}")
                    if oa_ids:
                        clauses.append(f"authorships.author.id:{'|'.join(oa_ids)}")
                    if names:
                        clauses.append(f"raw_author_name.search:{'|'.join(names)}")
            if not filters.include_preprints:
                clauses.append("type:!preprint")
        if clauses:
            params["filter"] = ",".join(clauses)
        data = self.http.get(self.name, self.url, params=params, min_interval=1.0 if semantic else 0).json()
        meta = data.get("meta") or {}
        reranked = bool(meta.get("reranked") is True)
        records = [
            self._parse(item, i + 1, reranked=reranked, semantic=semantic)
            for i, item in enumerate(data.get("results", []))
        ]
        if semantic:
            next_cursor = None  # semantic API has at most one 50-result page
        elif key:
            next_cursor = meta.get("next_cursor") if records else None
        else:
            page_no = int(params["page"])
            total = int(meta.get("count", 0) or 0)
            next_cursor = (
                f"p:{page_no + 1}" if records and page_no * effective_page_size < min(total, 10000)
                else meta.get("next_cursor") if "count" not in meta else None
            )
        return DiscoveryPage(
            records=records,
            next_cursor=next_cursor,
            done=not next_cursor,
            actual_query=compiled,
            reranked=reranked,
        )

    def fetch_source_metrics(
        self,
        *,
        source_ids: list[str] | None = None,
        issns: list[str] | None = None,
        timeout: float = 3.0,
    ) -> tuple[dict[str, float], dict[str, float]]:
        """Batch-fetch `summary_stats.2yr_mean_citedness` from OpenAlex `/sources` in at most one request."""
        norm_ids = list(dict.fromkeys(
            sid for raw in (source_ids or []) if (sid := _normalize_source_id(raw)) is not None
        ))[:100]
        norm_issns = list(dict.fromkeys(
            issn for raw in (issns or []) if (issn := normalize_issn(raw)) is not None
        ))[:100]
        if norm_ids:
            filter_expr = f"ids.openalex:{'|'.join(norm_ids)}"
        elif norm_issns:
            filter_expr = f"issn:{'|'.join(norm_issns)}"
        else:
            return {}, {}
        params: dict[str, Any] = {
            **self._request_params(),
            "filter": filter_expr,
            "per-page": 100,
            "select": "id,issn,issn_l,summary_stats",
        }
        data = self.http.get(
            self.name,
            self.sources_url,
            params=params,
            min_interval=0,
            cache=True,
            timeout=timeout,
        ).json()
        by_id: dict[str, float] = {}
        by_issn: dict[str, float] = {}
        for item in data.get("results") or []:
            stats = item.get("summary_stats") or {}
            citedness = stats.get("2yr_mean_citedness")
            if citedness is None:
                continue
            try:
                val = float(citedness)
            except (TypeError, ValueError):
                continue
            sid = _normalize_source_id(item.get("id"))
            if sid:
                by_id[sid] = val
            raw_issns = [*(item.get("issn") or []), *([item["issn_l"]] if item.get("issn_l") else [])]
            for raw_issn in raw_issns:
                norm = normalize_issn(str(raw_issn))
                if norm:
                    by_issn[norm] = val
        return by_id, by_issn

    def resolve_venue(self, name: str) -> Venue | None:
        """Resolve an arbitrary journal name via OpenAlex /sources to its verified ISSNs."""
        target = normalize_venue_name(name)
        if not target:
            return None
        params: dict[str, Any] = {
            **self._request_params(),
            "search": name.strip(),
            "per-page": 10,
            "select": "id,display_name,abbreviated_title,alternate_titles,issn,issn_l,type",
        }
        data = self.http.get(self.name, self.sources_url, params=params, min_interval=0.1).json()
        for item in data.get("results") or []:
            candidates = [
                item.get("display_name") or "",
                item.get("abbreviated_title") or "",
                *(item.get("alternate_titles") or []),
            ]
            if not any(normalize_venue_name(c) == target for c in candidates if c):
                continue
            raw_issns = [*(item.get("issn") or []), *([item["issn_l"]] if item.get("issn_l") else [])]
            valid_issns = list(dict.fromkeys(
                norm for raw in raw_issns if (norm := normalize_issn(str(raw))) is not None
            ))
            if not valid_issns:
                continue
            display = item.get("display_name") or name.strip()
            slug = normalize_venue_name(display).replace(" ", "-")
            return Venue(
                slug=slug,
                name=display,
                issn_online=valid_issns[0],
                issn_print=valid_issns[1] if len(valid_issns) > 1 else None,
                extra_issns=valid_issns[2:],
                verified_by="OpenAlex sources API",
            )
        return None

    def track_venues(
        self,
        issns: list[str],
        start_date: str,
        end_date: str,
        *,
        query: str | None = None,
        scope: str = "title_abstract",
        article_types: str = "articles",
        limit: int = 50,
    ) -> tuple[list[PaperRecord], int]:
        """Fetch recent works across multiple ISSNs in a single sorted request."""
        semantic = bool(query and query.strip() and scope == "semantic")
        clauses = [f"primary_location.source.issn:{'|'.join(issns)}"]
        if semantic:
            clauses.append(f"publication_year:>{int(start_date[:4]) - 1}")
            clauses.append(f"publication_year:<{int(end_date[:4]) + 1}")
        else:
            clauses.append(f"from_publication_date:{start_date}")
            clauses.append(f"to_publication_date:{end_date}")
        if article_types == "articles":
            clauses.append("type:article")
        params: dict[str, Any] = {
            **self._request_params(),
            "filter": ",".join(clauses),
            "per-page": min(max(limit, 1), 50 if semantic else 100),
            "select": OPENALEX_SELECT,
        }
        if not semantic:
            params["sort"] = "publication_date:desc"
            params["page"] = 1
        if query and query.strip():
            search_param = OPENALEX_SCOPE_PARAMS.get(scope, "search.title_and_abstract")
            params[search_param] = plain_query(query) if semantic else openalex_query(query)
        data = self.http.get(
            self.name, self.url, params=params, min_interval=1.0 if semantic else 0.1
        ).json()
        meta = data.get("meta") or {}
        total = int(meta.get("count", len(data.get("results", []))) or 0)
        records = [self._parse(item, i + 1) for i, item in enumerate(data.get("results", []))]
        if semantic:
            # Semantic API only supports year-level filters; enforce exact window locally.
            records = [
                r for r in records
                if r.published_date and start_date <= r.published_date[:10] <= end_date
            ]
        return records, total

    def enrich(self, identifiers: list[dict[str, str]]) -> list[PaperRecord]:
        records = []
        for ids in identifiers:
            if ids.get("doi"):
                found = self.resolve_doi(ids["doi"])
                if found:
                    records.append(found)
                continue
            if ids.get("openalex"):
                found = self.resolve_openalex_id(ids["openalex"])
                if found:
                    records.append(found)
                continue
            if ids.get("pmid"):
                found = self.resolve_pmid(ids["pmid"])
                if found:
                    records.append(found)
        return records

    def resolve_doi(self, doi: str) -> PaperRecord | None:
        """Resolve a complete DOI, preserving its prefix and any nested slashes."""
        return self._fetch_single(f"{self.url}/https://doi.org/{quote(doi, safe='')}")

    def resolve_openalex_id(self, work_id: str) -> PaperRecord | None:
        suffix = work_id.rsplit("/", 1)[-1].upper()
        return self._fetch_single(f"{self.url}/{quote(suffix, safe='')}")

    def resolve_pmid(self, pmid: str) -> PaperRecord | None:
        return self._fetch_single(f"{self.url}/pmid:{quote(pmid, safe='')}")

    def resolve_identifier(self, scheme: str, value: str) -> PaperRecord | None:
        if scheme == "doi":
            return self.resolve_doi(value)
        if scheme == "openalex":
            return self.resolve_openalex_id(value)
        if scheme == "pmid":
            return self.resolve_pmid(value)
        if scheme == "arxiv":
            return self.resolve_doi(f"10.48550/arxiv.{value.lower()}")
        return None

    def _fetch_single(self, endpoint: str) -> PaperRecord | None:
        try:
            item = self.http.get(
                self.name, endpoint, params=self._request_params(), min_interval=0.1,
            ).json()
        except httpx.HTTPStatusError as exc:
            if exc.response.status_code == 404:
                return None
            raise
        return self._parse(item, None)

    def related_works(
        self,
        work_id: str,
        relation: Literal["references", "citations"],
        limit: int,
        *,
        sort: Literal["citations", "recent"] = "citations",
        from_year: int | None = None,
    ) -> tuple[list[PaperRecord], int]:
        """Fetch global top N, sorted upstream, without crawling the whole graph.

        cited_by means outgoing references; cites means incoming citations.
        A single page suffices because the public limit is at most 100.
        """
        field = {"references": "cited_by", "citations": "cites"}[relation]
        clauses = [f"{field}:{work_id}"]
        if from_year is not None:
            clauses.append(f"from_publication_date:{from_year}-01-01")
        sort_param = "publication_date:desc" if sort == "recent" else "cited_by_count:desc"
        params = {
            **self._request_params(),
            "filter": ",".join(clauses),
            "sort": sort_param,
            "per_page": min(max(limit, 1), 100),
            "page": 1,
        }
        data = self.http.get(self.name, self.url, params=params, min_interval=0.1).json()
        total = data["meta"]["count"]
        if not isinstance(total, int) or total < 0:
            raise ValueError("invalid OpenAlex result count")
        return [self._parse(item, i + 1) for i, item in enumerate(data["results"])], total

    def _parse(
        self,
        item: dict[str, Any],
        rank: int | None,
        *,
        reranked: bool = False,
        semantic: bool = False,
    ) -> PaperRecord:
        location = item.get("primary_location") or {}
        source = location.get("source") or {}
        oa = item.get("open_access") or {}
        ids = item.get("ids") or {}
        authors = [
            {
                "display_name": (a.get("author") or {}).get("display_name"),
                "orcid": (a.get("author") or {}).get("orcid"),
                "is_corresponding": bool(a.get("is_corresponding", False)),
            }
            for a in item.get("authorships") or []
        ]
        abstract = restore_abstract(item.get("abstract_inverted_index"))
        doi = normalize_doi(item.get("doi"))
        pmid = normalize_pmid(ids.get("pmid"))
        pmcid = normalize_pmcid(ids.get("pmcid"))
        openalex_id = normalize_openalex_id(item.get("id"))
        landing_url = location.get("landing_page_url") or item.get("id")
        arxiv_id = extract_arxiv_id(doi=doi, url=landing_url)
        doc_type = item.get("type")
        pub_status = "preprint" if doc_type == "preprint" else ("published" if item.get("publication_date") else None)
        journal_oa_id = _normalize_source_id(source.get("id"))
        raw_issns = [*(source.get("issn") or []), *([source["issn_l"]] if source.get("issn_l") else [])]
        journal_issns = list(dict.fromkeys(
            norm for raw in raw_issns if (norm := normalize_issn(str(raw))) is not None
        ))
        cnp_obj = item.get("citation_normalized_percentile") or {}
        cnp_val: float | None = None
        if isinstance(cnp_obj, dict) and cnp_obj.get("value") is not None:
            try:
                cnp_val = min(max(float(cnp_obj["value"]), 0.0), 1.0)
            except (TypeError, ValueError):
                cnp_val = None
        rerank_score: float | None = None
        reranked_by: str | None = None
        if reranked and item.get("rerank_score") is not None:
            try:
                rerank_score = float(item["rerank_score"])
                reranked_by = self.name
            except (TypeError, ValueError):
                pass
        elif reranked and rank is not None:
            rerank_score = round(1.0 / (1.0 + (rank - 1) / 20.0), 6)
            reranked_by = self.name
        semantic_score: float | None = None
        semantic_source: str | None = None
        if semantic:
            if item.get("relevance_score") is not None:
                try:
                    semantic_score = float(item["relevance_score"])
                except (TypeError, ValueError):
                    semantic_score = None
            if semantic_score is None and rank is not None:
                semantic_score = round(1.0 / (1.0 + (rank - 1) / 10.0), 6)
            semantic_source = self.name
        title = clean_text(item.get("title") or item.get("display_name"))
        return PaperRecord(
            title=title or "[untitled]",
            authors=author_names(authors),
            year=item.get("publication_year"),
            published_date=item.get("publication_date"),
            journal=source.get("display_name"),
            journal_openalex_id=journal_oa_id,
            journal_issns=journal_issns,
            document_type=doc_type,
            doi=doi,
            pmid=pmid,
            pmcid=pmcid,
            arxiv_id=arxiv_id,
            openalex_id=openalex_id,
            abstract=abstract,
            abstract_source=self.name if abstract else None,
            url=landing_url,
            oa_url=oa.get("oa_url"),
            publication_status=pub_status,
            source=self.name,
            source_rank=rank,
            citation_count=item.get("cited_by_count"),
            citation_normalized_percentile=cnp_val,
            citation_percentile_source=self.name if cnp_val is not None else None,
            rerank_score=rerank_score,
            reranked_by=reranked_by,
            semantic_score=semantic_score,
            semantic_source=semantic_source,
            field_sources=provenance(
                self.name,
                title=title,
                authors=authors,
                year=item.get("publication_year"),
                journal=source.get("display_name"),
                journal_openalex_id=journal_oa_id,
                doi=item.get("doi"),
                pmid=pmid,
                abstract=abstract,
                oa_url=oa.get("oa_url"),
                citation_count=item.get("cited_by_count"),
                citation_normalized_percentile=cnp_val,
            ),
            raw=item,
        )
