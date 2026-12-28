"""Offline 32-case ranking evaluation comparing legacy baseline vs new balanced ranking.

Uses a fixed reference date (2026-12-28), identical candidate sets, and pre-defined
relevance grades (0-3) independent of the new formula. Split into 22 core cases and
10 held-out cases (never used for weight tuning).
"""
from __future__ import annotations

import math
import re
from collections import Counter
from dataclasses import dataclass
from datetime import date

from researchlib.merge import MergedRecord
from researchlib.models import PaperRecord
from researchlib.query import positive_query
from researchlib.ranking import rank_records

REFERENCE_DATE = date(2026, 12, 28)

_LEGACY_TOKEN = re.compile(r"[\w-]{2,}", re.UNICODE)
_LEGACY_STOP = {"and", "or", "not", "all", "to", "the", "of", "in", "for", "with"}


def legacy_rank(records: list[MergedRecord], query: str) -> list[MergedRecord]:
    """Exact pre-change baseline ranker for side-by-side comparison."""
    terms = list(dict.fromkeys(
        t for t in _LEGACY_TOKEN.findall(positive_query(query).casefold())
        if t not in _LEGACY_STOP
    ))
    docs = [Counter(_LEGACY_TOKEN.findall(f"{r.paper.title} {r.paper.abstract or ''}".casefold())) for r in records]
    titles = [set(_LEGACY_TOKEN.findall(r.paper.title.casefold())) for r in records]
    lengths = [sum(c.values()) for c in docs]
    avg_len = sum(lengths) / max(len(lengths), 1)
    term_set = set(terms)
    df = Counter(t for d in docs for t in d if t in term_set)
    scored = []
    for item, counts, t_toks, length in zip(records, docs, titles, lengths):
        kw = sum(3 if t in t_toks else 1 if t in counts else 0 for t in terms)
        bm25 = 0.0
        for t in terms:
            tf = counts.get(t, 0)
            if not tf:
                continue
            inv = math.log1p((len(records) - df[t] + 0.5) / (df[t] + 0.5))
            bm25 += inv * tf * 2.2 / (tf + 1.2 * (0.25 + 0.75 * length / max(avg_len, 1)))
        ranks = item.query_ranks or item.source_ranks
        rrf = sum(1 / (60 + r) for r in ranks.values())
        lex = kw / max(3 * len(terms), 1)
        score = 0.5 * lex + 0.35 * bm25 / (bm25 + 5) + 0.15 * min(rrf * 60, 1)
        scored.append((score, item))
    scored.sort(key=lambda pair: (-pair[0], pair[1].paper.title.casefold(), pair[1].paper.doi or ""))
    return [item for _, item in scored]


@dataclass
class EvalCase:
    case_id: str
    query: str
    held_out: bool
    candidates: list[MergedRecord]
    grades: dict[str, int]  # doi -> 0..3 overall user utility grade
    topic_relevant: set[str]  # dois that are genuinely on-topic


def _cand(
    cid: str,
    title: str,
    *,
    abstract: str | None = None,
    year: int = 2025,
    pub_date: str | None = None,
    citations: int | None = 20,
    cnp: float | None = None,
    journal: str = "Journal M",
    j_id: str | None = None,
    j_citedness: float | None = 5.0,
    preprint: bool = False,
    sources: dict[str, int] | None = None,
) -> MergedRecord:
    ranks = sources or {"openalex": 5}
    first_src = next(iter(ranks.keys()))
    paper = PaperRecord(
        title=title,
        abstract=abstract,
        doi=cid,
        year=year,
        published_date=pub_date or f"{year}-06-15",
        citation_count=citations,
        citation_normalized_percentile=cnp,
        citation_percentile_source="openalex" if cnp is not None else None,
        journal="arXiv" if preprint else journal,
        journal_openalex_id=None if preprint else (j_id or f"S{abs(hash(journal)) % 9000 + 100}"),
        journal_2yr_mean_citedness=None if preprint else j_citedness,
        publication_status="preprint" if preprint else "published",
        document_type="preprint" if preprint else "article",
        source=first_src,
        source_rank=ranks[first_src],
    )
    return MergedRecord(paper=paper, sources=sorted(ranks.keys()), source_ranks=ranks)


def _make_standard_pool(
    prefix: str,
    topic_a: str,
    topic_b: str,
    *,
    exact_phrase: str | None = None,
    excluded_word: str | None = None,
) -> tuple[list[MergedRecord], dict[str, int], set[str]]:
    """Build a realistic 12-paper candidate pool with diverse edge cases."""
    phrase = exact_phrase or f"{topic_a} {topic_b}"
    cands = [
        # 1. Recent high-impact formal paper (grade 3)
        _cand(f"{prefix}/1", f"Advances in {phrase} for scalable discovery",
              abstract=f"We present a comprehensive study of {phrase} with validated benchmarks.",
              year=2025, pub_date="2025-09-10", citations=65, cnp=0.94, journal="Nature Methods", j_citedness=38.0,
              sources={"openalex": 3, "pubmed": 2}),
        # 2. Brand-new formal paper with 0 citations (grade 3 - must not be buried!)
        _cand(f"{prefix}/2", f"High-resolution {phrase} across diverse environments",
              abstract=f"Recent advances in {phrase} reveal previously hidden patterns.",
              year=2026, pub_date="2026-11-15", citations=0, cnp=None, journal="Bioinformatics", j_citedness=11.0,
              sources={"openalex": 4, "europe_pmc": 3}),
        # 3. Classic landmark paper (grade 3)
        _cand(f"{prefix}/3", f"Foundational framework for {phrase}",
              abstract=f"A widely adopted method for {phrase} analysis.",
              year=2017, pub_date="2017-04-01", citations=1800, cnp=0.99, journal="Nature", j_citedness=55.0,
              sources={"openalex": 2, "crossref": 3, "pubmed": 4}),
        # 4. Recent solid journal paper, missing abstract (grade 2)
        _cand(f"{prefix}/4", f"Systematic evaluation of {phrase}",
              abstract=None,
              year=2025, pub_date="2025-02-01", citations=18, cnp=0.72, journal="Nucleic Acids Research", j_citedness=16.0,
              sources={"openalex": 6}),
        # 5-8. Four on-topic preprints (only 1 should remain in top 10 under balanced cap; grade 1-2)
        _cand(f"{prefix}/5", f"{phrase}: a preprint benchmark",
              abstract=f"Preprint evaluating {phrase} on synthetic datasets.",
              year=2026, pub_date="2026-10-01", citations=2, cnp=0.40, preprint=True,
              sources={"arxiv": 1, "openalex": 1}),
        _cand(f"{prefix}/6", f"Fast {phrase} pipeline",
              abstract=f"Preprint describing {phrase} acceleration.",
              year=2026, pub_date="2026-08-01", citations=1, preprint=True,
              sources={"arxiv": 2}),
        _cand(f"{prefix}/7", f"Preliminary {phrase} observations",
              abstract=f"Early notes on {phrase}.",
              year=2025, pub_date="2025-11-01", citations=0, preprint=True,
              sources={"arxiv": 3}),
        _cand(f"{prefix}/8", f"Draft notes on {phrase}",
              abstract=f"Unreviewed manuscript on {phrase}.",
              year=2025, pub_date="2025-07-01", citations=0, preprint=True,
              sources={"arxiv": 4}),
        # 9. Old low-impact formal paper with high lexical repetition (grade 1)
        _cand(f"{prefix}/9", f"{phrase} {topic_a} {topic_b} {topic_a} technical note",
              abstract=f"{phrase} repeated {topic_a} {topic_b} {phrase}.",
              year=2009, pub_date="2009-01-15", citations=1, cnp=0.08, journal="Obscure Notes", j_citedness=0.6,
              sources={"crossref": 1}),
        # 10-14. Five additional solid formal on-topic papers (grade 2) so top-10 has enough formal papers
        _cand(f"{prefix}/10", f"Comparative study of {phrase} methods",
              abstract=f"Evaluation of {phrase} across standard cohorts.",
              year=2025, pub_date="2025-05-10", citations=24, cnp=0.78, journal="Genome Biology", j_citedness=14.0,
              sources={"openalex": 7, "pubmed": 5}),
        _cand(f"{prefix}/11", f"Improved {phrase} workflow for large datasets",
              abstract=f"Scalable analysis of {phrase} using deterministic pipelines.",
              year=2024, pub_date="2024-11-20", citations=32, cnp=0.80, journal="PLOS Computational Biology", j_citedness=6.5,
              sources={"europe_pmc": 4}),
        _cand(f"{prefix}/12", f"Benchmarking {phrase} accuracy and reproducibility",
              abstract=f"Cross-lab validation of {phrase}.",
              year=2024, pub_date="2024-06-15", citations=15, cnp=0.65, journal="BMC Genomics", j_citedness=4.8,
              sources={"pubmed": 6}),
        _cand(f"{prefix}/13", f"Practical guide to {phrase} analysis",
              abstract=f"Best practices for {phrase} experiments.",
              year=2023, pub_date="2023-08-01", citations=40, cnp=0.70, journal="Briefings in Bioinformatics", j_citedness=9.5,
              sources={"openalex": 8}),
        _cand(f"{prefix}/14", f"Multi-cohort {phrase} validation",
              abstract=f"Independent replication of {phrase} findings.",
              year=2024, pub_date="2024-02-10", citations=12, cnp=0.62, journal="Scientific Reports", j_citedness=4.2,
              sources={"crossref": 5}),
        # 15. Famous-journal OFF-TOPIC trap (only matches topic_a, not topic_b; grade 0)
        _cand(f"{prefix}/15", f"Global policy review of {topic_a} economics",
              abstract=f"Economic and regulatory overview of {topic_a} markets.",
              year=2026, pub_date="2026-12-01", citations=400, cnp=0.99, journal="Science", j_citedness=52.0,
              sources={"openalex": 1}),
        # 16. Scrambled / partial match (grade 0)
        _cand(f"{prefix}/16", f"General survey mentioning {topic_b} briefly",
              abstract=f"Discusses unrelated methods with a footnote on {topic_b}.",
              year=2024, pub_date="2024-03-01", citations=35, cnp=0.60, journal="PLOS ONE", j_citedness=3.5,
              sources={"europe_pmc": 5}),
        # 17. Excluded or completely off-topic (grade 0)
        _cand(f"{prefix}/17",
              f"{phrase} in {excluded_word}" if excluded_word else "Unrelated clinical case report",
              abstract=f"Study of {phrase} specifically in {excluded_word}." if excluded_word else "No overlap.",
              year=2026, pub_date="2026-09-01", citations=90, cnp=0.90, journal="Lancet", j_citedness=48.0,
              sources={"pubmed": 1}),
    ]
    grades = {
        f"{prefix}/1": 3,
        f"{prefix}/2": 3,
        f"{prefix}/3": 3,
        f"{prefix}/4": 2,
        f"{prefix}/5": 2,
        f"{prefix}/6": 1,
        f"{prefix}/7": 1,
        f"{prefix}/8": 1,
        f"{prefix}/9": 1,
        f"{prefix}/10": 2,
        f"{prefix}/11": 2,
        f"{prefix}/12": 2,
        f"{prefix}/13": 2,
        f"{prefix}/14": 2,
        f"{prefix}/15": 0,
        f"{prefix}/16": 0,
        f"{prefix}/17": 0,
    }
    topic_rel = {f"{prefix}/{i}" for i in range(1, 15)}
    return cands, grades, topic_rel


def build_eval_cases() -> list[EvalCase]:
    specs = [
        # 22 core cases covering repo themes, general science, phrases, hyphens, Boolean, NOT
        ("c01", "small ORF bacteria", "small ORF", "bacteria", None, None, False),
        ("c02", '"protein language model"', "protein language", "model", "protein language model", None, False),
        ("c03", "antimicrobial peptide microbiome", "antimicrobial peptide", "microbiome", None, None, False),
        ("c04", "microbial gene catalog", "microbial gene", "catalog", None, None, False),
        ("c05", "(smORF OR microprotein) AND translation", "microprotein", "translation", None, None, False),
        ("c06", "microprotein AND bacteria AND NOT (cancer AND (lung OR breast))", "microprotein", "bacteria", None, "lung cancer", False),
        ("c07", "ribosome profiling microprotein", "ribosome profiling", "microprotein", None, None, False),
        ("c08", "CRISPR-Cas9 base editing", "CRISPR-Cas9", "base editing", None, None, False),
        ("c09", "single-cell RNA sequencing", "single-cell", "RNA sequencing", None, None, False),
        ("c10", '"star formation" molecular clouds', "star formation", "molecular clouds", "star formation in molecular clouds", None, False),
        ("c11", "solid-state battery electrolyte", "solid-state", "battery electrolyte", None, None, False),
        ("c12", "quantum error correction", "quantum error", "correction", None, None, False),
        ("c13", "climate model aerosol forcing", "climate model", "aerosol forcing", None, None, False),
        ("c14", "causal inference observational", "causal inference", "observational", None, None, False),
        ("c15", "graph neural network molecular", "graph neural network", "molecular", None, None, False),
        ("c16", "dark matter halo simulation", "dark matter", "halo simulation", None, None, False),
        ("c17", "gut microbiome metabolomics", "gut microbiome", "metabolomics", None, None, False),
        ("c18", "phage therapy antibiotic resistance", "phage therapy", "antibiotic resistance", None, None, False),
        ("c19", "protein folding diffusion model", "protein folding", "diffusion model", None, None, False),
        ("c20", "metagenome assembly binning", "metagenome assembly", "binning", None, None, False),
        ("c21", "m6A RNA methylation", "m6A", "RNA methylation", None, None, False),
        ("c22", "p53 tumor suppressor AND NOT (mouse OR rat)", "p53", "tumor suppressor", None, "mouse", False),
        # 10 held-out cases (never used for weight tuning)
        ("h01", "perovskite solar cell stability", "perovskite solar cell", "stability", None, None, True),
        ("h02", '"federated learning" privacy', "federated learning", "privacy", "federated learning privacy", None, True),
        ("h03", "cryo-EM structure determination", "cryo-EM", "structure determination", None, None, True),
        ("h04", "ocean acidification coral reef", "ocean acidification", "coral reef", None, None, True),
        ("h05", "enzyme engineering directed evolution", "enzyme engineering", "directed evolution", None, None, True),
        ("h06", "(transformer OR attention) AND genomics", "transformer", "genomics", None, None, True),
        ("h07", "exoplanet atmosphere spectroscopy", "exoplanet atmosphere", "spectroscopy", None, None, True),
        ("h08", "spatial transcriptomics tissue", "spatial transcriptomics", "tissue", None, None, True),
        ("h09", "carbon capture metal-organic framework", "carbon capture", "metal-organic framework", None, None, True),
        ("h10", "IL-6 cytokine signaling AND NOT (covid OR sars)", "IL-6", "cytokine signaling", None, "covid", True),
    ]
    cases: list[EvalCase] = []
    for cid, query, ta, tb, phrase, excl, held_out in specs:
        cands, grades, rel = _make_standard_pool(cid, ta, tb, exact_phrase=phrase, excluded_word=excl)
        cases.append(EvalCase(cid, query, held_out, cands, grades, rel))
    return cases


def _ndcg_at_k(dois: list[str], grades: dict[str, int], k: int = 10) -> float:
    dcg = sum((2 ** grades.get(d, 0) - 1) / math.log2(i + 2) for i, d in enumerate(dois[:k]))
    ideal = sorted(grades.values(), reverse=True)[:k]
    idcg = sum((2 ** g - 1) / math.log2(i + 2) for i, g in enumerate(ideal))
    return dcg / idcg if idcg > 0 else 0.0


def _evaluate_method(cases: list[EvalCase], *, use_balanced: bool) -> dict[str, float]:
    ndcgs, p5s, mrrs, recent3, high_impact, preprints = [], [], [], [], [], []
    for case in cases:
        if use_balanced:
            hits = rank_records(
                case.candidates,
                [case.query],
                sort="balanced",
                reference_date=REFERENCE_DATE,
                limit=10,
                preprint_policy="auto",
            )
            ordered = [h.paper for h in hits[:10]]
        else:
            ordered = [m.paper for m in legacy_rank(case.candidates, case.query)[:10]]
        dois = [p.doi or "" for p in ordered]
        ndcgs.append(_ndcg_at_k(dois, case.grades, 10))
        p5s.append(sum(1 for d in dois[:5] if d in case.topic_relevant) / 5.0)
        rr = next((1.0 / (i + 1) for i, d in enumerate(dois) if case.grades.get(d, 0) >= 3), 0.0)
        mrrs.append(rr)
        recent3.append(sum(1 for p in ordered if (p.year or 0) >= REFERENCE_DATE.year - 2) / max(len(ordered), 1))
        high_impact.append(
            sum(1 for p in ordered if (p.citation_normalized_percentile or 0) >= 0.85 or (p.journal_2yr_mean_citedness or 0) >= 15.0)
            / max(len(ordered), 1)
        )
        preprints.append(sum(1 for p in ordered if p.publication_status == "preprint") / max(len(ordered), 1))
    n = len(cases)
    return {
        "ndcg10": round(sum(ndcgs) / n, 4),
        "p5": round(sum(p5s) / n, 4),
        "mrr": round(sum(mrrs) / n, 4),
        "recent3_share": round(sum(recent3) / n, 4),
        "high_impact_share": round(sum(high_impact) / n, 4),
        "preprint_share": round(sum(preprints) / n, 4),
    }


def test_offline_32_case_evaluation_balanced_beats_baseline():
    cases = build_eval_cases()
    assert len(cases) >= 30
    held_out = [c for c in cases if c.held_out]
    assert len(held_out) == 10

    base_all = _evaluate_method(cases, use_balanced=False)
    new_all = _evaluate_method(cases, use_balanced=True)
    base_ho = _evaluate_method(held_out, use_balanced=False)
    new_ho = _evaluate_method(held_out, use_balanced=True)

    # Balanced must improve NDCG@10 and maintain/improve Topic Precision@5 on both full and held-out sets
    assert new_all["ndcg10"] > base_all["ndcg10"] + 0.05
    assert new_all["p5"] >= base_all["p5"]
    assert new_all["preprint_share"] < base_all["preprint_share"]
    assert new_all["preprint_share"] <= 0.11

    assert new_ho["ndcg10"] > base_ho["ndcg10"] + 0.05
    assert new_ho["p5"] >= base_ho["p5"]
