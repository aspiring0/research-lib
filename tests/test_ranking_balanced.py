"""Comprehensive regression tests for query-aware relevance ranking, balanced scoring,
preprint policy, OpenAlex enhancements, PubMed preprint detection, config validation,
and HTTP cache concurrency.
"""
from __future__ import annotations

import threading
import time
from datetime import date

import httpx
import pytest
from typer.testing import CliRunner

from researchlib import app as facade
from researchlib.cli import app as cli_app
from researchlib.config import HTTPSettings, ProviderSettings, RankingSettings, Settings, load_settings
from researchlib.http import HTTPClient, sanitize_error_message
from researchlib.interactive import build_search_command, show_search_guidance
from researchlib.merge import MergedRecord, merge_records
from researchlib.models import Author, DiscoveryPage, PaperRecord, SearchFilters
from researchlib.providers import OpenAlexProvider, ProviderRegistry, PubMedProvider
from researchlib.ranking import rank_records
from researchlib.service import SearchService
from researchlib.venues import Venue


def _merged(
    title: str,
    *,
    abstract: str | None = None,
    doi: str | None = None,
    source: str = "openalex",
    source_rank: int = 1,
    source_ranks: dict[str, int] | None = None,
    year: int | None = 2025,
    published_date: str | None = "2025-06-01",
    citation_count: int | None = None,
    citation_normalized_percentile: float | None = None,
    publication_status: str | None = "published",
    document_type: str | None = "article",
    journal: str | None = "Journal A",
    journal_openalex_id: str | None = None,
    journal_issns: list[str] | None = None,
    journal_2yr_mean_citedness: float | None = None,
    rerank_score: float | None = None,
    reranked_by: str | None = None,
    semantic_score: float | None = None,
    semantic_source: str | None = None,
) -> MergedRecord:
    paper = PaperRecord(
        title=title,
        abstract=abstract,
        doi=doi,
        source=source,
        source_rank=source_rank,
        year=year,
        published_date=published_date,
        citation_count=citation_count,
        citation_normalized_percentile=citation_normalized_percentile,
        citation_percentile_source="openalex" if citation_normalized_percentile is not None else None,
        publication_status=publication_status,
        document_type=document_type,
        journal=journal,
        journal_openalex_id=journal_openalex_id,
        journal_issns=journal_issns or [],
        journal_2yr_mean_citedness=journal_2yr_mean_citedness,
        rerank_score=rerank_score,
        reranked_by=reranked_by,
        semantic_score=semantic_score,
        semantic_source=semantic_source,
    )
    ranks = source_ranks or {source: source_rank}
    return MergedRecord(
        paper=paper,
        sources=sorted(ranks.keys()),
        source_ranks=ranks,
    )


# ---------------------------------------------------------------------------
# Section 3: Query-aware topic relevance & Boolean AST
# ---------------------------------------------------------------------------

def test_exact_phrase_outranks_scrambled_words():
    query = '"protein language model"'
    exact = _merged("A protein language model for enzyme design", doi="10.1000/exact", source_rank=2)
    scrambled = _merged("Model of language in protein folding", doi="10.1000/scrambled", source_rank=1)
    hits = rank_records([scrambled, exact], [query], sort="relevance")
    assert hits[0].paper.doi == "10.1000/exact"
    assert hits[0].score > hits[1].score


def test_and_required_concepts_outrank_or_branch_flooding():
    query = '(smORF OR microprotein OR "small ORF") AND bacteria'
    both = _merged("smORF discovery in bacteria", doi="10.1000/both", source_rank=2)
    or_flood = _merged(
        "smORF microprotein and small ORF catalog in human brain",
        doi="10.1000/flood",
        source_rank=1,
    )
    hits = rank_records([or_flood, both], [query], sort="relevance")
    assert hits[0].paper.doi == "10.1000/both"
    assert hits[0].score_breakdown["topic_tier"] > hits[1].score_breakdown["topic_tier"]


def test_nested_not_does_not_contribute_positive_score():
    query = "microprotein AND NOT (cancer AND (lung OR breast))"
    clean = _merged("Microprotein characterization in marine microbes", doi="10.1000/clean", source_rank=2)
    excluded = _merged(
        "Microprotein expression in breast cancer and lung cancer",
        doi="10.1000/excluded",
        source_rank=1,
    )
    hits = rank_records([excluded, clean], [query], sort="relevance")
    assert hits[0].paper.doi == "10.1000/clean"
    assert hits[1].score_breakdown["excluded_match"] is True
    assert hits[1].score_breakdown["topic_tier"] == 0


def test_unicode_hyphens_and_scientific_identifiers_preserved():
    # Unicode en-dash matches ASCII hyphen; IL-6 must not match IL-16
    rec_match = _merged("CRISPR\u2013Cas9 editing of IL-6 signaling in p53 mutants", doi="10.1000/match")
    rec_wrong_id = _merged("CRISPR-Cas9 editing of IL-16 signaling in p53 mutants", doi="10.1000/wrong")
    hits = rank_records([rec_wrong_id, rec_match], ["CRISPR-Cas9 AND IL-6 AND p53"], sort="relevance")
    assert hits[0].paper.doi == "10.1000/match"
    assert hits[0].score_breakdown["topic_tier"] == 3
    assert hits[1].score_breakdown["topic_tier"] < 3


def test_explicit_relevance_invariant_to_citations_year_journal_and_venue_preference():
    records_a = [
        _merged(
            "Microprotein translation in bacteria",
            doi="10.1000/a",
            year=2012,
            published_date="2012-03-01",
            citation_count=0,
            journal="Small Journal",
            journal_openalex_id="S1",
            journal_2yr_mean_citedness=1.0,
            source_rank=1,
        ),
        _merged(
            "Microprotein study in human cells",
            doi="10.1000/b",
            year=2026,
            published_date="2026-06-01",
            citation_count=5000,
            citation_normalized_percentile=0.99,
            journal="Nature",
            journal_openalex_id="S2",
            journal_2yr_mean_citedness=50.0,
            source_rank=1,
        ),
    ]
    records_b = [
        _merged(
            "Microprotein translation in bacteria",
            doi="10.1000/a",
            year=2026,
            published_date="2026-11-01",
            citation_count=9999,
            citation_normalized_percentile=0.99,
            journal="Nature",
            journal_openalex_id="S2",
            journal_2yr_mean_citedness=50.0,
            source_rank=1,
        ),
        _merged(
            "Microprotein study in human cells",
            doi="10.1000/b",
            year=2000,
            published_date="2000-01-01",
            citation_count=0,
            journal="Small Journal",
            journal_openalex_id="S1",
            journal_2yr_mean_citedness=0.5,
            source_rank=1,
        ),
    ]
    catalog = {"nature": Venue(slug="nature", name="Nature", issn_online="1476-4687", preference=1.0)}
    hits_a = rank_records(records_a, ["microprotein bacteria"], sort="relevance", venue_catalog=catalog)
    hits_b = rank_records(records_b, ["microprotein bacteria"], sort="relevance", venue_catalog=catalog)
    assert [h.paper.doi for h in hits_a] == [h.paper.doi for h in hits_b] == ["10.1000/a", "10.1000/b"]
    assert [h.score for h in hits_a] == [h.score for h in hits_b]


def test_consensus_rrf_uses_best_rank_per_independent_source_without_overcounting():
    # Single source with 3 query variants should NOT beat 2 independent sources
    single_src_multi_var = _merged("Star formation in galaxies", doi="10.1000/one", source_ranks={"crossref": 1})
    single_src_multi_var.query_ranks = {"crossref:q1v1": 1, "crossref:q1v2": 1, "crossref:q1v3": 1}
    two_sources = _merged(
        "Star formation in galaxies",
        doi="10.1000/two",
        source_ranks={"openalex": 2, "pubmed": 2},
    )
    hits = rank_records([single_src_multi_var, two_sources], ["star formation"], sort="relevance", active_source_count=5)
    assert hits[0].paper.doi == "10.1000/two"
    assert hits[0].score_breakdown["consensus_score"] > hits[1].score_breakdown["consensus_score"]


# ---------------------------------------------------------------------------
# Section 4 & 5: Balanced scoring (C, J, F) & Preprint policy
# ---------------------------------------------------------------------------

def test_balanced_new_paper_protection_and_unknown_vs_zero_citations():
    ref = date(2026, 12, 28)
    brand_new = _merged(
        "Star formation rates in dwarf galaxies",
        doi="10.1000/new",
        year=2026,
        published_date="2026-12-01",
        citation_count=0,
    )
    old_zero = _merged(
        "Star formation rates in dwarf galaxies",
        doi="10.1000/oldzero",
        year=2018,
        published_date="2018-01-01",
        citation_count=0,
    )
    unknown_cit = _merged(
        "Star formation rates in dwarf galaxies",
        doi="10.1000/unknown",
        year=2018,
        published_date="2018-01-01",
        citation_count=None,
    )
    hits = rank_records([old_zero, unknown_cit, brand_new], ["star formation"], sort="balanced", reference_date=ref)
    by_doi = {h.paper.doi: h for h in hits}
    assert by_doi["10.1000/new"].score_breakdown["new_paper_shrunk"] is True
    assert by_doi["10.1000/new"].score_breakdown["citation_score"] > by_doi["10.1000/oldzero"].score_breakdown["citation_score"]
    assert by_doi["10.1000/unknown"].score_breakdown["citation_basis"] == "unknown_neutral"
    assert by_doi["10.1000/unknown"].score_breakdown["citation_score"] == 0.5
    assert by_doi["10.1000/oldzero"].score_breakdown["citation_basis"] == "candidate_age_adjusted_rank"


def test_balanced_topic_tier_blocks_famous_journal_off_topic_paper():
    ref = date(2026, 12, 28)
    on_topic = _merged(
        "Antimicrobial peptide discovery in soil microbiomes",
        doi="10.1000/ontopic",
        year=2024,
        published_date="2024-05-01",
        citation_count=3,
        journal="PeerJ",
        journal_openalex_id="S1",
        journal_2yr_mean_citedness=2.5,
    )
    off_topic_nature = _merged(
        "Antimicrobial stewardship policy in urban hospitals",
        doi="10.1000/nature",
        year=2026,
        published_date="2026-11-01",
        citation_count=500,
        citation_normalized_percentile=0.99,
        journal="Nature",
        journal_openalex_id="S2",
        journal_2yr_mean_citedness=60.0,
    )
    hits = rank_records(
        [off_topic_nature, on_topic],
        ["antimicrobial peptide microbiome"],
        sort="balanced",
        reference_date=ref,
    )
    assert hits[0].paper.doi == "10.1000/ontopic"


def test_balanced_journal_midrank_and_optional_venue_preference():
    ref = date(2026, 12, 28)
    j1 = _merged("Protein design model", doi="10.1000/j1", journal="Journal A", journal_openalex_id="S1", journal_2yr_mean_citedness=5.0)
    j2 = _merged("Protein design model", doi="10.1000/j2", journal="Journal B", journal_openalex_id="S2", journal_2yr_mean_citedness=5.0)
    j3 = _merged("Protein design model", doi="10.1000/j3", journal="Journal C", journal_openalex_id="S3", journal_2yr_mean_citedness=20.0)
    hits = rank_records([j1, j2, j3], ["protein design"], sort="balanced", reference_date=ref)
    by_doi = {h.paper.doi: h for h in hits}
    # Distinct journals: S1=5, S2=5 (tie midrank 0.5 / 2 = 0.25), S3=20 (rank 2/2 = 1.0)
    assert by_doi["10.1000/j1"].score_breakdown["journal_score"] == 0.25
    assert by_doi["10.1000/j2"].score_breakdown["journal_score"] == 0.25
    assert by_doi["10.1000/j3"].score_breakdown["journal_score"] == 1.0

    # With explicit preference on Journal A, J1 rises above J2 via 80/20 blend
    catalog = {"ja": Venue(slug="ja", name="Journal A", preference=1.0)}
    hits_pref = rank_records([j1, j2, j3], ["protein design"], sort="balanced", reference_date=ref, venue_catalog=catalog)
    by_doi_p = {h.paper.doi: h for h in hits_pref}
    assert by_doi_p["10.1000/j1"].score_breakdown["journal_preference_applied"] is True
    assert by_doi_p["10.1000/j1"].score_breakdown["journal_score"] > by_doi_p["10.1000/j2"].score_breakdown["journal_score"]


def test_preprint_cap_and_relaxation_rules():
    ref = date(2026, 12, 28)
    # 5 strong preprints + 10 strong published papers -> limit=10 should cap preprints at ceil(10*0.10)=1
    records = [
        _merged(
            f"Protein language model preprint {i}",
            doi=f"10.48550/arxiv.2601.0000{i}",
            year=2026,
            published_date="2026-12-01",
            citation_count=200,
            publication_status="preprint",
            document_type="preprint",
            journal="arXiv",
        )
        for i in range(5)
    ] + [
        _merged(
            f"Protein language model journal {i}",
            doi=f"10.1000/pub{i}",
            year=2025,
            published_date="2025-06-01",
            citation_count=10,
            publication_status="published",
            document_type="article",
            journal="Bioinformatics",
        )
        for i in range(10)
    ]
    capped = rank_records(records, ["protein language model"], sort="balanced", reference_date=ref, limit=10, preprint_policy="auto")
    top10_preprints = [h for h in capped[:10] if h.paper.publication_status == "preprint"]
    assert len(top10_preprints) == 1

    # Unrestricted lifts the cap
    unrestricted = rank_records(records, ["protein language model"], sort="balanced", reference_date=ref, limit=10, preprint_policy="unrestricted")
    assert sum(1 for h in unrestricted[:10] if h.paper.publication_status == "preprint") == 5

    # Strong preprint must NOT be displaced by off-topic formal paper when formal papers in strong tier run out
    strong_preprints = records[:3]
    off_topic_pub = _merged(
        "Unrelated geology survey",
        doi="10.1000/offtopic",
        year=2026,
        published_date="2026-12-01",
        citation_count=500,
        publication_status="published",
        journal="Nature",
    )
    mixed = rank_records([off_topic_pub, *strong_preprints], ["protein language model"], sort="balanced", reference_date=ref, limit=3, preprint_policy="auto")
    assert all(h.paper.doi != "10.1000/offtopic" for h in mixed[:3])


# ---------------------------------------------------------------------------
# Section 4 & 5: Merge preservation & PubMed preprint fix
# ---------------------------------------------------------------------------

def test_merge_preserves_openalex_signals_and_never_splices_preprint_percentile():
    # PubMed arrives first (no OpenAlex source ID or percentile), OpenAlex arrives second
    pm = PaperRecord(
        title="Small ORF translation in bacteria",
        doi="10.1000/abc",
        pmid="123456",
        journal="Bioinformatics",
        publication_status="published",
        source="pubmed",
        source_rank=1,
    )
    oa = PaperRecord(
        title="Small ORF translation in bacteria",
        doi="10.1000/abc",
        openalex_id="W100",
        journal="Bioinformatics",
        journal_openalex_id="S12345",
        journal_issns=["1367-4811"],
        citation_count=42,
        citation_normalized_percentile=0.88,
        citation_percentile_source="openalex",
        rerank_score=0.91,
        reranked_by="openalex",
        publication_status="published",
        source="openalex",
        source_rank=2,
    )
    merged = merge_records([pm, oa])[0].paper
    assert merged.journal_openalex_id == "S12345"
    assert merged.journal_issns == ["1367-4811"]
    assert merged.citation_normalized_percentile == 0.88
    assert merged.rerank_score == 0.91
    assert merged.reranked_by == "openalex"

    # Preprint with percentile promoted to published record WITHOUT percentile must NOT keep preprint's percentile
    pre = PaperRecord(
        title="Novel microprotein catalog",
        arxiv_id="2501.11111",
        published_doi="10.1000/pub1",
        year=2025,
        published_date="2025-01-10",
        citation_count=5,
        citation_normalized_percentile=0.77,
        citation_percentile_source="openalex",
        publication_status="preprint",
        source="openalex",
    )
    pub = PaperRecord(
        title="Novel microprotein catalog",
        doi="10.1000/pub1",
        year=2026,
        published_date="2026-03-15",
        journal="Nature Methods",
        publication_status="published",
        source="crossref",
    )
    promoted = merge_records([pre, pub])[0].paper
    assert promoted.publication_status == "published"
    assert promoted.doi == "10.1000/pub1"
    assert promoted.published_date == "2026-03-15"
    assert promoted.citation_normalized_percentile is None


def test_pubmed_checks_all_publication_types_for_preprint_and_unknown_status():
    xml = b"""<PubmedArticleSet>
      <PubmedArticle>
        <MedlineCitation>
          <PMID>111</PMID>
          <Article>
            <Journal><Title>bioRxiv</Title><JournalIssue><PubDate><Year>2025</Year></PubDate></JournalIssue></Journal>
            <ArticleTitle>A preprint indexed in PubMed</ArticleTitle>
            <PublicationTypeList>
              <PublicationType>Journal Article</PublicationType>
              <PublicationType>Preprint</PublicationType>
            </PublicationTypeList>
          </Article>
        </MedlineCitation>
      </PubmedArticle>
      <PubmedArticle>
        <MedlineCitation>
          <PMID>222</PMID>
          <Article>
            <ArticleTitle>Record with unknown status</ArticleTitle>
          </Article>
        </MedlineCitation>
      </PubmedArticle>
    </PubmedArticleSet>"""
    http = HTTPClient(HTTPSettings())
    provider = PubMedProvider(http)
    records = provider._parse_xml(xml, 0)
    assert records[0].publication_status == "preprint"
    assert records[0].document_type == "preprint"
    assert records[1].publication_status is None
    http.close()


# ---------------------------------------------------------------------------
# Section 4: Config validation & backward compatibility
# ---------------------------------------------------------------------------

def test_config_validation_and_legacy_compatibility(tmp_path):
    legacy_yaml = tmp_path / "legacy.yaml"
    legacy_yaml.write_text(
        "providers:\n  openalex: {enabled: true, per_page: 50, semantic_search: false}\n"
        "search:\n  quick_candidate_limit: 300\n"
    )
    settings = load_settings(legacy_yaml)
    assert settings.providers["openalex"].deep_semantic is False
    assert settings.providers["openalex"].per_page == 50
    assert settings.search.ranking.topic_weight == 0.45

    with pytest.raises(ValueError):
        RankingSettings(topic_weight=-0.1)
    with pytest.raises(ValueError):
        RankingSettings(topic_weight=0, citation_weight=0, journal_weight=0, freshness_weight=0, consensus_weight=0)
    with pytest.raises(ValueError):
        RankingSettings(freshness_half_life_years=0)
    with pytest.raises(ValueError):
        RankingSettings(preprint_max_ratio=1.5)
    with pytest.raises(ValueError):
        Venue(slug="x", name="X", preference=1.2)


# ---------------------------------------------------------------------------
# Section 6: OpenAlex rerank, fallback, deep semantic, venue metrics & sanitization
# ---------------------------------------------------------------------------

def test_openalex_quick_rerank_and_graceful_fallback_without_leaking_secrets(monkeypatch):
    monkeypatch.setenv("OPENALEX_API_KEY", "SECRET_KEY_123")
    monkeypatch.setenv("CONTACT_EMAIL", "secret@example.org")
    seen_urls: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen_urls.append(str(request.url))
        if request.url.path == "/sources":
            return httpx.Response(200, json={"results": [
                {"id": "https://openalex.org/S10", "issn_l": "1367-4811", "summary_stats": {"2yr_mean_citedness": 12.5}}
            ]})
        if request.url.params.get("rerank") == "true":
            return httpx.Response(429, json={"error": "quota exceeded"})
        return httpx.Response(200, json={
            "meta": {"count": 1, "reranked": False},
            "results": [{
                "id": "https://openalex.org/W1",
                "title": "Star formation in molecular clouds",
                "publication_year": 2025,
                "publication_date": "2025-05-01",
                "type": "article",
                "cited_by_count": 10,
                "citation_normalized_percentile": {"value": 0.8},
                "primary_location": {"source": {"id": "https://openalex.org/S10", "display_name": "ApJ", "issn_l": "1367-4811"}},
            }],
        })

    http = HTTPClient(HTTPSettings(max_retries=0), transport=httpx.MockTransport(handler))
    settings = Settings()
    registry = ProviderRegistry()
    registry.register(OpenAlexProvider(http, per_page=60, semantic_search=True, rerank=True, venue_metrics=True))
    service = SearchService(registry, settings)
    res = service.search("star formation", mode="quick", sort="balanced")
    http.close()

    assert res.status == "ok"
    assert len(res.results) == 1
    assert res.results[0].paper.journal_2yr_mean_citedness == 12.5
    assert any("fell back" in note for note in res.ranking_notes)
    # Secrets must never appear in ranking_notes or failures
    combined = " ".join(res.ranking_notes + list(res.failures.values()))
    assert "SECRET_KEY_123" not in combined
    assert "secret@example.org" not in combined
    # Never sent sort=balanced upstream
    assert all("sort=balanced" not in u for u in seen_urls)


def test_openalex_rerank_does_not_retry_when_cooling_down(monkeypatch):
    monkeypatch.delenv("OPENALEX_API_KEY", raising=False)
    calls = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        return httpx.Response(
            503,
            headers={"Retry-After": "60"},
            json={"message": "Anonymous search is paused while the search cluster recovers."},
            request=request,
        )

    http = HTTPClient(HTTPSettings(max_retries=3), transport=httpx.MockTransport(handler))
    settings = Settings()
    registry = ProviderRegistry()
    registry.register(OpenAlexProvider(http, per_page=60, semantic_search=True, rerank=True, venue_metrics=True))
    service = SearchService(registry, settings)
    res = service.search("star formation", mode="quick", sort="balanced")
    http.close()

    assert calls == 1
    assert res.status == "error"
    assert any("rlib setup" in msg for msg in res.failures.values())


def test_explicit_sources_without_openalex_never_calls_openalex():
    called = []

    class DummyPubMed:
        name = "pubmed"
        per_page = 60

        def discover(self, query, filters, cursor=None, *, per_page=None):
            called.append("pubmed")
            return DiscoveryPage(
                records=[PaperRecord(title="Star formation study", source="pubmed", source_rank=1, year=2025)],
                done=True,
                actual_query=query,
            )

    registry = ProviderRegistry()
    registry.register(DummyPubMed())
    res = SearchService(registry, Settings()).search("star formation", sort="balanced")
    assert res.status == "ok"
    assert called == ["pubmed"]


def test_http_cache_double_checked_locking_three_concurrent_requests():
    upstream_calls = 0
    lock = threading.Lock()

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal upstream_calls
        time.sleep(0.05)
        with lock:
            upstream_calls += 1
        return httpx.Response(200, json={"ok": True})

    http = HTTPClient(HTTPSettings(), transport=httpx.MockTransport(handler))
    results = []

    def worker():
        resp = http.get("openalex", "https://api.openalex.org/works", params={"search": "test"})
        results.append(resp.json())

    threads = [threading.Thread(target=worker) for _ in range(3)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    http.close()

    assert len(results) == 3
    assert upstream_calls == 1
    assert http.cache_hits["openalex"] == 2
    assert http.cache_misses["openalex"] == 1


def test_cli_explain_and_preprint_policy_guidance(monkeypatch):
    def fake_search(*args, **kwargs):
        return {
            "status": "ok",
            "query": "star formation",
            "sources": ["openalex"],
            "scope": "title_abstract",
            "sort": kwargs.get("sort") or "balanced",
            "preprint_policy": kwargs.get("preprint_policy", "auto"),
            "returned": 1,
            "raw_candidates": 2,
            "unique_candidates": 2,
            "has_more": True,
            "candidates_truncated": False,
            "display_truncated": True,
            "failures": {},
            "ranking_notes": ["OpenAlex rerank unavailable (meta.reranked=false); used local ranking"],
            "results": [{
                "paper": {"title": "Star formation in galaxies", "year": 2025, "source": "openalex"},
                "sources": ["openalex"],
                "source_ranks": {"openalex": 1},
                "score": 0.82,
                "keyword_score": 6.0,
                "bm25_score": 2.4,
                "score_breakdown": {
                    "topic_tier": 3,
                    "topic_score": 0.9,
                    "consensus_score": 1.0,
                    "citation_score": 0.7,
                    "citation_basis": "openalex_percentile",
                    "journal_score": 0.8,
                    "journal_basis": "openalex_2yr_mean_citedness_percentile",
                    "freshness_score": 0.85,
                },
            }],
        }

    monkeypatch.setattr(facade, "search_papers", fake_search)
    runner = CliRunner()
    out = runner.invoke(cli_app, ["search", "star formation", "--preprint-policy", "unrestricted", "--explain"])
    assert out.exit_code == 0
    assert "Sort (balanced)" in out.stdout
    assert "openalex_percentile" in out.stdout
    assert "--preprint-policy unrestricted" in out.stdout
    assert "meta.reranked=false" in out.stdout

    cmd = build_search_command("star formation", preprint_policy="unrestricted")
    assert "--preprint-policy unrestricted" in cmd
    cmd_no_pp = build_search_command("star formation", include_preprints=False, preprint_policy="unrestricted")
    assert "--no-preprints" in cmd_no_pp
    assert "--preprint-policy" not in cmd_no_pp
