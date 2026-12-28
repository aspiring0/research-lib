"""Performance & request-count benchmarks with 5 real provider adapters and simulated clock."""
from __future__ import annotations

import threading
import time
from datetime import date

import httpx

from researchlib.config import HTTPSettings, Settings
from researchlib.http import HTTPClient
from researchlib.service import SearchService, build_registry


class VirtualClock:
    def __init__(self) -> None:
        self._now = 1000.0
        self._lock = threading.Lock()

    def monotonic(self) -> float:
        with self._lock:
            return self._now

    def sleep(self, seconds: float) -> None:
        with self._lock:
            self._now += max(0.0, seconds)


def _mock_five_source_transport(
    *,
    fail_source: str | None = None,
    slow_source: str | None = None,
    slow_delay: float = 0.0,
    total_per_source: int = 120,
):
    counts: dict[str, int] = {}
    lock = threading.Lock()

    def handler(request: httpx.Request) -> httpx.Response:
        host = request.url.host
        path = request.url.path
        if "openalex.org" in host:
            src = "openalex_sources" if path == "/sources" else "openalex"
        elif "ebi.ac.uk" in host:
            src = "europe_pmc"
        elif "ncbi.nlm.nih.gov" in host:
            src = "pubmed"
        elif "crossref.org" in host:
            src = "crossref"
        else:
            src = "arxiv"

        with lock:
            counts[src] = counts.get(src, 0) + 1

        if slow_source and src == slow_source and slow_delay > 0:
            time.sleep(slow_delay)
        if fail_source and src == fail_source:
            return httpx.Response(503, text="service unavailable")

        if src == "openalex_sources":
            return httpx.Response(200, json={
                "results": [
                    {"id": f"https://openalex.org/S{i}", "issn_l": f"1000-{i:04d}", "summary_stats": {"2yr_mean_citedness": 5.0 + i}}
                    for i in range(1, 20)
                ]
            })

        if src == "openalex":
            per_page = int(request.url.params.get("per-page", 60))
            page = int(request.url.params.get("page", 1))
            start = (page - 1) * per_page
            n = min(per_page, max(0, total_per_source - start))
            results = [{
                "id": f"https://openalex.org/W{start + i}",
                "doi": f"https://doi.org/10.1000/oa.{start + i}",
                "title": f"Star formation study OA {start + i}",
                "publication_year": 2025,
                "publication_date": "2025-05-01",
                "type": "article",
                "cited_by_count": 10 + i,
                "citation_normalized_percentile": {"value": 0.75},
                "primary_location": {"source": {"id": f"https://openalex.org/S{(i % 10) + 1}", "display_name": f"Journal {(i % 10) + 1}"}},
            } for i in range(n)]
            return httpx.Response(200, json={"meta": {"count": total_per_source, "reranked": True}, "results": results})

        if src == "europe_pmc":
            page_size = int(request.url.params.get("pageSize", 60))
            cursor = request.url.params.get("cursorMark", "*")
            start = 0 if cursor == "*" else int(cursor.removeprefix("c:"))
            n = min(page_size, max(0, total_per_source - start))
            results = [{
                "id": f"EPM{start + i}",
                "source": "MED",
                "doi": f"10.1000/epmc.{start + i}",
                "title": f"Star formation study EPMC {start + i}",
                "pubYear": "2025",
                "firstPublicationDate": "2025-04-01",
                "citedByCount": 5,
            } for i in range(n)]
            nxt = f"c:{start + n}" if start + n < total_per_source else cursor
            return httpx.Response(200, json={"nextCursorMark": nxt, "resultList": {"result": results}})

        if src == "pubmed":
            if path.endswith("esearch.fcgi"):
                retmax = int(request.url.params.get("retmax", 60))
                retstart = int(request.url.params.get("retstart", 0))
                n = min(retmax, max(0, total_per_source - retstart))
                ids = [str(100000 + retstart + i) for i in range(n)]
                return httpx.Response(200, json={"esearchresult": {"count": str(total_per_source), "idlist": ids}})
            id_list = (request.url.params.get("id") or "").split(",")
            articles = "".join(
                f"<PubmedArticle><MedlineCitation><PMID>{pid}</PMID>"
                f"<Article><Journal><Title>ApJ</Title><JournalIssue><PubDate><Year>2025</Year></PubDate></JournalIssue></Journal>"
                f"<ArticleTitle>Star formation study PM {pid}</ArticleTitle>"
                f"<PublicationTypeList><PublicationType>Journal Article</PublicationType></PublicationTypeList>"
                f"</Article></MedlineCitation>"
                f"<PubmedData><ArticleIdList><ArticleId IdType='doi'>10.1000/pm.{pid}</ArticleId></ArticleIdList></PubmedData>"
                f"</PubmedArticle>"
                for pid in id_list if pid
            )
            return httpx.Response(200, content=f"<PubmedArticleSet>{articles}</PubmedArticleSet>".encode())

        if src == "crossref":
            rows = int(request.url.params.get("rows", 60))
            cursor = request.url.params.get("cursor", "*")
            start = 0 if cursor == "*" else int(cursor.removeprefix("cr:"))
            n = min(rows, max(0, total_per_source - start))
            items = [{
                "DOI": f"10.1000/cr.{start + i}",
                "title": [f"Star formation study CR {start + i}"],
                "published": {"date-parts": [[2025, 3, 1]]},
                "container-title": ["MNRAS"],
                "type": "journal-article",
            } for i in range(n)]
            nxt = f"cr:{start + n}" if start + n < total_per_source else cursor
            return httpx.Response(200, json={"message": {"next-cursor": nxt, "items": items}})

        # arXiv Atom XML
        max_res = int(request.url.params.get("max_results", 60))
        start = int(request.url.params.get("start", 0))
        n = min(max_res, max(0, total_per_source - start))
        entries = "".join(
            f"<entry><id>http://arxiv.org/abs/2501.{start + i:05d}v1</id>"
            f"<title>Star formation study arXiv {start + i}</title>"
            f"<summary>Abstract for star formation {start + i}</summary>"
            f"<published>2025-01-15T00:00:00Z</published></entry>"
            for i in range(n)
        )
        xml = f'<feed xmlns="http://www.w3.org/2005/Atom">{entries}</feed>'.encode()
        return httpx.Response(200, content=xml)

    return httpx.MockTransport(handler), counts


def test_five_source_quick_search_uses_6_base_requests_and_at_most_1_venue_request():
    clock = VirtualClock()
    transport, counts = _mock_five_source_transport()
    http = HTTPClient(
        HTTPSettings(max_retries=0),
        transport=transport,
        sleep=clock.sleep,
        monotonic=clock.monotonic,
    )
    settings = Settings()  # default per_page=60, quick_candidate_limit=300
    registry = build_registry(settings, http)
    service = SearchService(registry, settings)
    res = service.search("star formation", mode="quick", sort="balanced", reference_date=date(2026, 12, 28))

    base_requests = sum(v for k, v in counts.items() if k != "openalex_sources")
    venue_requests = counts.get("openalex_sources", 0)
    assert res.status == "ok"
    assert res.raw_candidates == 300
    assert base_requests == 6
    assert venue_requests <= 1

    # Warm cache repeat triggers 0 additional upstream requests!
    res_warm = service.search("star formation", mode="quick", sort="balanced", reference_date=date(2026, 12, 28))
    assert res_warm.raw_candidates == 300
    assert sum(v for k, v in counts.items() if k != "openalex_sources") == 6
    assert counts.get("openalex_sources", 0) == venue_requests
    http.close()


def test_five_source_partial_failure_still_returns_other_four_sources():
    clock = VirtualClock()
    transport, counts = _mock_five_source_transport(fail_source="crossref")
    http = HTTPClient(
        HTTPSettings(max_retries=0),
        transport=transport,
        sleep=clock.sleep,
        monotonic=clock.monotonic,
    )
    settings = Settings()
    registry = build_registry(settings, http)
    service = SearchService(registry, settings)
    res = service.search("star formation", mode="quick", sort="balanced", reference_date=date(2026, 12, 28))
    http.close()

    assert res.status == "partial"
    assert res.raw_candidates == 240
    assert any(k.startswith("crossref") for k in res.failures)
    assert len(res.results) == 10
