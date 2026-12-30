"""On-demand metadata lookup and per-identifier failure attribution; zero network calls."""
from __future__ import annotations

import httpx

from researchlib.config import HTTPSettings
from researchlib.details import DetailsService
from researchlib.http import HTTPClient
from researchlib.models import PaperRecord
from researchlib.providers.arxiv import ArxivProvider
from researchlib.providers.crossref import CrossrefProvider
from researchlib.providers.europe_pmc import EuropePMCProvider
from researchlib.providers.openalex import OpenAlexProvider
from researchlib.providers.pubmed import PubMedProvider


def _offline_client():
    def forbid_request(req):
        raise AssertionError(f"unexpected network request to {req.url}")
    return HTTPClient(HTTPSettings(), transport=httpx.MockTransport(forbid_request))


def test_details_empty_or_too_many_identifiers():
    client = _offline_client()
    try:
        service = DetailsService(client)
        assert "1 to 15" in service.fetch([])["error"]
        assert "1 to 15" in service.fetch(["pmid:1"] * 16)["error"]
    finally:
        client.close()


def test_details_doi_queries_openalex_europe_pmc_and_crossref(monkeypatch):
    doi = "10.1000/merge"

    def openalex(self, ids):
        assert ids == [{"doi": doi}]
        return [PaperRecord(title="Small proteins", doi=doi, openalex_id="W10", citation_count=42, source="openalex")]

    def europe(self, ids):
        assert ids == [{"doi": doi}]
        return [PaperRecord(title="Small proteins", doi=doi, source="europe_pmc", abstract="Observed translation evidence")]

    def crossref(self, ids):
        assert ids == [{"doi": doi}]
        return [PaperRecord(title="Small proteins", doi=doi, source="crossref", journal="Example Journal")]

    monkeypatch.setattr(OpenAlexProvider, "enrich", openalex)
    monkeypatch.setattr(EuropePMCProvider, "enrich", europe)
    monkeypatch.setattr(CrossrefProvider, "enrich", crossref)
    client = _offline_client()
    try:
        original = "https://doi.org/10.1000/MERGE"
        result = DetailsService(client).fetch([original])
        assert result["status"] == "ok" and result["complete"] is True
        assert result["invalid"] == [] and result["not_found"] == [] and result["unresolved"] == []
        assert result["failures"] == {}
        paper = result["results"][0]
        assert paper["requested_id"] == original
        assert paper["verified"] is True
        assert paper["sources"] == ["crossref", "europe_pmc", "openalex"]
        assert paper["record"]["abstract"] == "Observed translation evidence"
        assert paper["record"]["citation_count"] == 42
        assert paper["record"]["doi"] == doi
    finally:
        client.close()


def test_details_invalid_ids_are_reported_not_guessed():
    client = _offline_client()
    try:
        result = DetailsService(client).fetch(["arbitrary words", "garbage"])
        assert result["status"] == "invalid"
        assert result["invalid"] == ["arbitrary words", "garbage"]
        assert result["results"] == [] and result["complete"] is False
    finally:
        client.close()


def test_details_per_id_failure_attribution(monkeypatch):
    """A failure on arXiv must not misclassify an unrelated missing PMID as unresolved."""
    monkeypatch.setattr(PubMedProvider, "enrich", lambda self, ids: [])

    def fail_arxiv(self, ids):
        raise RuntimeError("arxiv timeout")

    monkeypatch.setattr(ArxivProvider, "enrich", fail_arxiv)
    client = _offline_client()
    try:
        result = DetailsService(client).fetch(["pmid:999999", "2401.12345"])
        assert result["not_found"] == ["pmid:999999"]
        assert result["unresolved"] == ["2401.12345"]
        assert "arxiv:2401.12345" in result["failures"]
        assert result["complete"] is False
    finally:
        client.close()


def test_details_compact_output_omits_abstract_and_nulls(monkeypatch):
    monkeypatch.setattr(
        PubMedProvider,
        "enrich",
        lambda self, ids: [PaperRecord(title="Compact test", pmid="42", abstract="Secret body", source="pubmed")],
    )
    client = _offline_client()
    try:
        result = DetailsService(client).fetch(["pmid:42"], output="compact")
        rec = result["results"][0]["record"]
        assert rec["abstract_available"] is True
        assert "abstract" not in rec
        assert all(v is not None for v in rec.values())
    finally:
        client.close()


def test_merge_upgrades_partial_truncated_and_untitled_titles():
    from researchlib.merge import merge_records

    # Main-only title upgraded when another source provides main + subtitle
    r1 = PaperRecord(title="AlphaFold 3", doi="10.1038/af3", source="openalex")
    r2 = PaperRecord(
        title="AlphaFold 3: Accurate structure prediction of biomolecular interactions",
        doi="10.1038/af3",
        source="crossref",
    )
    merged = merge_records([r1, r2])
    assert len(merged) == 1
    assert merged[0].paper.title == "AlphaFold 3: Accurate structure prediction of biomolecular interactions"
    assert merged[0].paper.field_sources["title"] == "crossref"

    # Ellipsis-truncated title upgraded by full title
    t1 = PaperRecord(title="Single-cell spatial transcriptomics reveals...", doi="10.1038/sc1", source="crossref")
    t2 = PaperRecord(
        title="Single-cell spatial transcriptomics reveals immune niches in tumors",
        doi="10.1038/sc1",
        source="openalex",
    )
    merged_trunc = merge_records([t1, t2])
    assert merged_trunc[0].paper.title == "Single-cell spatial transcriptomics reveals immune niches in tumors"

    # [untitled] upgraded by real title
    u1 = PaperRecord(title="[untitled]", doi="10.1038/u1", source="crossref")
    u2 = PaperRecord(title="Recovered Paper Title", doi="10.1038/u1", source="openalex")
    merged_untitled = merge_records([u1, u2])
    assert merged_untitled[0].paper.title == "Recovered Paper Title"

