"""Local, explainable candidate ranking for relevance and balanced discovery.

- Explicit `sort="relevance"` uses ONLY topic relevance (T) and multi-source
  rank consensus (R). Citations, journal metrics, publication age, and preprint
  quotas never influence `sort="relevance"`.
- `sort="balanced"` ranks within topic tiers using `0.45*T + 0.20*C + 0.15*J + 0.15*F + 0.05*R`
  (configurable via `RankingSettings`) and applies the preprint cap only within
  the same topic tier when formal published papers are available.
"""
from __future__ import annotations

import math
import re
from collections import Counter
from datetime import date, datetime, timezone
from typing import Any

from .config import RankingSettings
from .merge import MergedRecord
from .models import PaperRecord, SearchHit
from .query import (
    AndNode,
    NotNode,
    OrNode,
    ParsedQuery,
    QueryNode,
    TermNode,
    normalize_text,
    parse_query,
    tokenize_text,
)
from .venues import Venue, normalize_venue_name

_STOP = {"and", "or", "not", "all", "to", "the", "of", "in", "for", "with", "a", "an", "on", "by"}
_ALPHA_ONLY = re.compile(r"^[a-z]+$")


def _is_preprint(paper: PaperRecord) -> bool:
    return paper.publication_status == "preprint" or paper.document_type == "preprint"


def _stable_tie_key(hit: SearchHit) -> tuple[str, ...]:
    p = hit.paper
    return (
        p.title.casefold(),
        p.doi or "",
        p.pmid or "",
        p.pmcid or "",
        p.arxiv_id or "",
        p.openalex_id or "",
        p.url or "",
    )


def _singular_plural_variants(token: str) -> set[str]:
    """Conservative plural normalization for alphabetic words >= 4 chars only.

    Never mutates short terms, numbers, or scientific identifiers (e.g. p53, IL-6, H3K27me3).
    """
    if len(token) < 4 or not _ALPHA_ONLY.match(token):
        return set()
    variants: set[str] = set()
    if token.endswith("ies") and len(token) >= 5:
        variants.add(token[:-3] + "y")
    elif token.endswith("es") and len(token) >= 5:
        variants.add(token[:-2])
        variants.add(token[:-1])
    elif token.endswith("s") and not token.endswith("ss"):
        variants.add(token[:-1])
    else:
        variants.add(token + "s")
        if token.endswith("y") and len(token) >= 4:
            variants.add(token[:-1] + "ies")
    return variants


def _phrase_in_text(phrase: str, text_norm: str) -> bool:
    if not phrase or not text_norm:
        return False
    return re.search(rf"(?<![a-z0-9]){re.escape(phrase)}(?![a-z0-9])", text_norm) is not None


def _term_match_in_field(term: TermNode, field_norm: str, field_tokens: set[str]) -> float:
    """Return match strength in [0.0, 1.0] for a single TermNode against one normalized field."""
    if not field_norm:
        return 0.0
    phrase = term.normalized
    if not phrase:
        return 0.0
    if term.is_phrase or " " in phrase:
        if _phrase_in_text(phrase, field_norm):
            return 1.0
        if "-" in phrase and _phrase_in_text(phrase.replace("-", " "), field_norm):
            return 0.92
        return 0.0
    # Single token (may include hyphens/dots/digits like "smorf", "il-6", "micro-protein")
    if phrase in field_tokens:
        return 1.0
    if "-" in phrase:
        alt_space = phrase.replace("-", " ")
        if _phrase_in_text(alt_space, field_norm):
            return 0.92
        # Only allow hyphen-elided form when it's purely alphabetic+hyphen and >= 6 chars
        # so distinct numeric identifiers (e.g. IL-6 vs IL6) are not recklessly collapsed
        # unless exact, wait: "micro-protein" -> "microprotein" is purely alphabetic!
        alt_joined = phrase.replace("-", "")
        if _ALPHA_ONLY.match(alt_joined) and len(alt_joined) >= 5 and alt_joined in field_tokens:
            return 0.92
        return 0.0
    # Pure alphabetic word: check hyphenated form in text or conservative plural
    for variant in _singular_plural_variants(phrase):
        if variant in field_tokens:
            return 0.92
    return 0.0


def _term_match(
    term: TermNode,
    title_norm: str,
    title_tokens: set[str],
    abs_norm: str,
    abs_tokens: set[str],
) -> tuple[float, bool, bool]:
    t_str = _term_match_in_field(term, title_norm, title_tokens)
    a_str = _term_match_in_field(term, abs_norm, abs_tokens)
    if t_str > 0:
        return t_str, True, a_str > 0
    if a_str > 0:
        return a_str * 0.90, False, True
    return 0.0, False, False


def _eval_coverage(
    node: QueryNode | None,
    title_norm: str,
    title_tokens: set[str],
    abs_norm: str,
    abs_tokens: set[str],
) -> tuple[float, bool, bool]:
    """Evaluate AST node -> (coverage_score [0,1], all_required_matched, excluded_triggered)."""
    if node is None:
        return 1.0, True, False
    if isinstance(node, TermNode):
        strength, in_t, in_a = _term_match(node, title_norm, title_tokens, abs_norm, abs_tokens)
        return strength, (in_t or in_a), False
    if isinstance(node, NotNode):
        # Excluded clauses NEVER contribute positive score.
        matched = _eval_any_match(node.child, title_norm, title_tokens, abs_norm, abs_tokens)
        return 0.0, True, matched
    if isinstance(node, OrNode):
        best_cov = 0.0
        any_full = False
        any_excl = False
        for child in node.children:
            cov, full, excl = _eval_coverage(child, title_norm, title_tokens, abs_norm, abs_tokens)
            if cov > best_cov:
                best_cov = cov
            if full and not excl:
                any_full = True
            any_excl = any_excl or excl
        return best_cov, any_full, any_excl
    if isinstance(node, AndNode):
        pos_scores: list[float] = []
        all_full = True
        any_excl = False
        for child in node.children:
            if isinstance(child, NotNode):
                _, _, excl = _eval_coverage(child, title_norm, title_tokens, abs_norm, abs_tokens)
                any_excl = any_excl or excl
            else:
                cov, full, excl = _eval_coverage(child, title_norm, title_tokens, abs_norm, abs_tokens)
                pos_scores.append(cov)
                all_full = all_full and full
                any_excl = any_excl or excl
        mean_cov = (sum(pos_scores) / len(pos_scores)) if pos_scores else 1.0
        return mean_cov, all_full, any_excl
    return 1.0, True, False


def _eval_any_match(
    node: QueryNode | None,
    title_norm: str,
    title_tokens: set[str],
    abs_norm: str,
    abs_tokens: set[str],
) -> bool:
    """Boolean evaluation used for NOT subtrees (handles nested AND/OR/NOT cleanly)."""
    if node is None:
        return False
    if isinstance(node, TermNode):
        strength, _, _ = _term_match(node, title_norm, title_tokens, abs_norm, abs_tokens)
        return strength > 0
    if isinstance(node, NotNode):
        return not _eval_any_match(node.child, title_norm, title_tokens, abs_norm, abs_tokens)
    if isinstance(node, AndNode):
        return all(_eval_any_match(c, title_norm, title_tokens, abs_norm, abs_tokens) for c in node.children)
    if isinstance(node, OrNode):
        return any(_eval_any_match(c, title_norm, title_tokens, abs_norm, abs_tokens) for c in node.children)
    return False


def _shortest_window_score(query_tokens: list[str], doc_tokens: list[str]) -> float:
    """Score proximity of query_tokens in doc_tokens via shortest covering window."""
    if len(query_tokens) < 2 or not doc_tokens:
        return 0.0
    # Map each query token to its positions in doc_tokens (allowing conservative plural)
    positions: dict[int, list[int]] = {}
    q_variants = [{qt} | _singular_plural_variants(qt) for qt in query_tokens]
    for idx, tok in enumerate(doc_tokens):
        for qi, variants in enumerate(q_variants):
            if tok in variants:
                positions.setdefault(qi, []).append(idx)
    if len(positions) < 2:
        return 0.0
    # Sliding window over all matched occurrences to find minimum span covering all matched query terms
    occ = sorted((pos, qi) for qi, pos_list in positions.items() for pos in pos_list)
    needed = len(positions)
    counts: dict[int, int] = {}
    covered = 0
    left = 0
    best_span = len(doc_tokens) + 1
    best_ordered = False
    for right, (r_pos, r_qi) in enumerate(occ):
        counts[r_qi] = counts.get(r_qi, 0) + 1
        if counts[r_qi] == 1:
            covered += 1
        while covered == needed:
            l_pos, l_qi = occ[left]
            span = r_pos - l_pos + 1
            if span < best_span:
                best_span = span
                # Check if first occurrences inside window are in query order
                window_qis = [qi for _, qi in occ[left:right + 1]]
                seen_order: list[int] = []
                for qi in window_qis:
                    if qi not in seen_order:
                        seen_order.append(qi)
                best_ordered = seen_order == sorted(seen_order)
            counts[l_qi] -= 1
            if counts[l_qi] == 0:
                covered -= 1
            left += 1
    if best_span > len(doc_tokens):
        return 0.0
    coverage_ratio = needed / len(query_tokens)
    tightness = needed / best_span
    order_factor = 1.0 if best_ordered else 0.85
    return min(1.0, coverage_ratio * tightness * order_factor)


def _proximity_score(
    parsed: ParsedQuery,
    pos_tokens: list[str],
    title_norm: str,
    title_toks: list[str],
    abs_norm: str,
    abs_toks: list[str],
) -> float | None:
    """Return phrase & proximity score in [0,1], or None if unavailable (single unquoted term)."""
    phrases = [t for t in parsed.positive_terms if t.is_phrase or " " in t.normalized]
    unique_pos_tokens = list(dict.fromkeys(pos_tokens))
    if not phrases and len(unique_pos_tokens) < 2:
        return None
    parts: list[float] = []
    if phrases:
        phrase_scores: list[float] = []
        for phrase in phrases:
            if _phrase_in_text(phrase.normalized, title_norm):
                phrase_scores.append(1.0)
            elif _phrase_in_text(phrase.normalized, abs_norm):
                phrase_scores.append(0.85)
            else:
                # Partial proximity fallback for phrase tokens if exact phrase missed
                p_toks = list(dict.fromkeys(phrase.tokens))
                if len(p_toks) >= 2:
                    t_prox = _shortest_window_score(p_toks, title_toks) * 0.45
                    a_prox = _shortest_window_score(p_toks, abs_toks) * 0.35
                    phrase_scores.append(max(t_prox, a_prox))
                else:
                    phrase_scores.append(0.0)
        parts.append(sum(phrase_scores) / len(phrase_scores))
    if len(unique_pos_tokens) >= 2 and not phrases:
        t_prox = _shortest_window_score(unique_pos_tokens, title_toks)
        a_prox = _shortest_window_score(unique_pos_tokens, abs_toks) * 0.85
        parts.append(max(t_prox, a_prox))
    elif len(unique_pos_tokens) >= 2 and len(parsed.positive_terms) > len(phrases):
        t_prox = _shortest_window_score(unique_pos_tokens, title_toks)
        a_prox = _shortest_window_score(unique_pos_tokens, abs_toks) * 0.85
        parts.append(max(t_prox, a_prox))
    return sum(parts) / len(parts) if parts else None


def _extract_positive_tokens(parsed_queries: list[ParsedQuery]) -> list[str]:
    raw_tokens: list[str] = []
    for pq in parsed_queries:
        for term in pq.positive_terms:
            raw_tokens.extend(term.tokens)
    filtered = [t for t in raw_tokens if t not in _STOP]
    chosen = filtered or raw_tokens
    return list(dict.fromkeys(chosen))


def query_terms(queries: list[str]) -> list[str]:
    """Return deduplicated positive query tokens for explanation and backwards compatibility."""
    parsed = [parse_query(q) for q in queries if q and q.strip()]
    return _extract_positive_tokens(parsed)


def matched_title_terms(query: str, title: str) -> list[str]:
    if not query or not title:
        return []
    title_toks = set(tokenize_text(title))
    terms = query_terms([query])
    matched: list[str] = []
    for term in terms:
        if term in title_toks or any(v in title_toks for v in _singular_plural_variants(term)):
            matched.append(term)
    return matched


def _bm25_field(
    terms: list[str],
    docs: list[Counter[str]],
    *,
    present_mask: list[bool] | None = None,
) -> list[float]:
    if not terms or not docs:
        return [0.0] * len(docs)
    active_lengths = [
        sum(doc.values())
        for idx, doc in enumerate(docs)
        if present_mask is None or present_mask[idx]
    ]
    n_docs = len(active_lengths)
    if n_docs == 0:
        return [0.0] * len(docs)
    avg_len = sum(active_lengths) / max(n_docs, 1)
    term_set = set(terms)
    df: Counter[str] = Counter()
    for idx, doc in enumerate(docs):
        if present_mask is not None and not present_mask[idx]:
            continue
        for term in term_set:
            if doc.get(term, 0) > 0:
                df[term] += 1
    scores: list[float] = []
    for idx, doc in enumerate(docs):
        if present_mask is not None and not present_mask[idx]:
            scores.append(0.0)
            continue
        length = sum(doc.values())
        score = 0.0
        for term in terms:
            tf = doc.get(term, 0)
            if not tf:
                continue
            idf = math.log1p((n_docs - df[term] + 0.5) / (df[term] + 0.5))
            denom = tf + 1.2 * (0.25 + 0.75 * length / max(avg_len, 1.0))
            score += idf * tf * 2.2 / denom
        scores.append(score)
    return scores


def _parse_pub_age_years(paper: PaperRecord, reference_date: date) -> tuple[float | None, bool]:
    """Return (age_years, is_year_only). Future dates clamp to 0.0; unknown returns None."""
    raw = (paper.published_date or "").strip()
    if len(raw) >= 10:
        try:
            pub = date.fromisoformat(raw[:10])
            days = (reference_date - pub).days
            return max(0.0, days / 365.25), False
        except ValueError:
            pass
    if len(raw) >= 7 and raw[4] == "-":
        try:
            yr, mo = int(raw[:4]), int(raw[5:7])
            if 1 <= mo <= 12:
                pub = date(yr, mo, 1)
                days = (reference_date - pub).days
                return max(0.0, days / 365.25), False
        except ValueError:
            pass
    if paper.year is not None:
        return max(0.0, float(reference_date.year - paper.year)), True
    if len(raw) >= 4 and raw[:4].isdigit():
        return max(0.0, float(reference_date.year - int(raw[:4]))), True
    return None, False


def _midrank_percentiles(values: dict[str, float]) -> dict[str, float]:
    """Compute mid-rank percentiles in [0, 1] across distinct keys; ties share mid-rank."""
    n = len(values)
    if n < 2:
        return {}
    sorted_items = sorted(values.items(), key=lambda kv: kv[1])
    result: dict[str, float] = {}
    i = 0
    while i < n:
        j = i
        while j + 1 < n and sorted_items[j + 1][1] == sorted_items[i][1]:
            j += 1
        mid_rank = (i + j) / 2.0
        pct = mid_rank / (n - 1)
        for k in range(i, j + 1):
            result[sorted_items[k][0]] = pct
        i = j + 1
    return result


def _p95(values: list[float]) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    idx = min(len(ordered) - 1, max(0, int(math.ceil(0.95 * len(ordered))) - 1))
    return ordered[idx]


def _journal_key(paper: PaperRecord) -> str | None:
    if paper.journal_openalex_id:
        return f"oa:{paper.journal_openalex_id.upper()}"
    if paper.journal_issns:
        return f"issn:{sorted(paper.journal_issns)[0].upper()}"
    return None


def _venue_preference_for(
    paper: PaperRecord,
    venue_catalog: dict[str, Venue] | None,
) -> float | None:
    if not venue_catalog:
        return None
    paper_issns = {i.upper() for i in paper.journal_issns}
    if paper_issns:
        for venue in venue_catalog.values():
            if venue.preference is None:
                continue
            if paper_issns & {i.upper() for i in venue.issns}:
                return venue.preference
    if paper.journal:
        norm = normalize_venue_name(paper.journal)
        if norm:
            for venue in venue_catalog.values():
                if venue.preference is None:
                    continue
                if norm in venue.accepted_names:
                    return venue.preference
    return None


def rank_records(
    records: list[MergedRecord],
    queries: list[str],
    *,
    sort: str = "relevance",
    ranking_settings: RankingSettings | None = None,
    active_source_count: int | None = None,
    reference_date: date | None = None,
    venue_catalog: dict[str, Venue] | None = None,
    preprint_policy: str = "auto",
    limit: int | None = None,
    relax_preprint_cap: bool = False,
) -> list[SearchHit]:
    """Rank merged candidate records deterministically.

    - `sort="relevance"` uses ONLY topic relevance (T) + multi-source consensus (R).
    - `sort="balanced"` uses `T, C, J, F, R` within topic tiers + optional preprint cap.
    - `sort="recent"` / `sort="citations"` compute topic scores first, then apply primary sort.
    """
    if not records:
        return []
    cfg = ranking_settings or RankingSettings()
    ref_date = reference_date or datetime.now(timezone.utc).date()
    clean_queries = [q.strip() for q in queries if q and q.strip()]
    parsed_queries = [parse_query(q) for q in clean_queries]
    pos_tokens = _extract_positive_tokens(parsed_queries)
    has_query = bool(parsed_queries and any(pq.root is not None for pq in parsed_queries))
    has_explicit_boolean = any(pq.has_boolean for pq in parsed_queries)

    title_norms = [normalize_text(item.paper.title) for item in records]
    abs_norms = [normalize_text(item.paper.abstract or "") for item in records]
    title_tok_lists = [tokenize_text(t) for t in title_norms]
    abs_tok_lists = [tokenize_text(a) for a in abs_norms]
    title_counters = [Counter(toks) for toks in title_tok_lists]
    abs_counters = [Counter(toks) for toks in abs_tok_lists]
    abs_present = [bool(item.paper.abstract and item.paper.abstract.strip()) for item in records]

    bm25_titles = _bm25_field(pos_tokens, title_counters)
    bm25_abstracts = _bm25_field(pos_tokens, abs_counters, present_mask=abs_present)

    # Check whether real semantic or rerank evidence is present in this candidate set.
    has_semantic_signal = any(
        (item.paper.rerank_score is not None and item.paper.reranked_by)
        or (item.paper.semantic_score is not None and item.paper.semantic_source)
        for item in records
    )
    max_sem_raw = max(
        (item.paper.semantic_score for item in records if item.paper.semantic_score is not None),
        default=1.0,
    )
    sem_scale = max(max_sem_raw, 1.0)

    # Active source count for RRF normalization (avoid premature clipping).
    distinct_sources = {src for item in records for src in item.source_ranks}
    effective_sources = max(active_source_count or 0, len(distinct_sources), 1)
    max_rrf = effective_sources * (1.0 / 61.0)

    # Precompute balanced-mode cohort statistics ONLY when sort == "balanced".
    ages: list[tuple[float | None, bool]] = []
    p95_log_cit = 0.0
    age_adj_pcts: dict[int, float] = {}
    journal_pcts: dict[str, float] = {}
    any_venue_pref = bool(venue_catalog and any(v.preference is not None for v in venue_catalog.values()))
    if sort == "balanced":
        ages = [_parse_pub_age_years(item.paper, ref_date) for item in records]
        known_logs = [
            math.log1p(max(0, item.paper.citation_count))
            for item in records
            if item.paper.citation_count is not None
        ]
        p95_log_cit = _p95(known_logs)
        # Age-adjusted citation rate for candidates without OpenAlex citation_normalized_percentile
        rate_map: dict[str, float] = {}
        for idx, item in enumerate(records):
            if item.paper.citation_count is not None:
                age_y = ages[idx][0]
                denom = max(age_y if age_y is not None else 1.0, 0.5)
                rate_map[str(idx)] = max(0, item.paper.citation_count) / denom
        raw_rate_pcts = _midrank_percentiles(rate_map)
        age_adj_pcts = {int(k): v for k, v in raw_rate_pcts.items()}

        # Distinct journals with valid 2yr_mean_citedness -> relative mid-rank percentile
        distinct_journals: dict[str, float] = {}
        for item in records:
            j_val = item.paper.journal_2yr_mean_citedness
            j_key = _journal_key(item.paper)
            if j_val is not None and j_key is not None and j_key not in distinct_journals:
                distinct_journals[j_key] = float(j_val)
        journal_pcts = _midrank_percentiles(distinct_journals)

    w_t_bm25 = cfg.title_bm25_weight
    w_a_bm25 = cfg.abstract_bm25_weight
    bm25_w_sum = w_t_bm25 + w_a_bm25

    scored_rows: list[tuple[int, SearchHit]] = []
    for idx, item in enumerate(records):
        paper = item.paper
        t_norm, a_norm = title_norms[idx], abs_norms[idx]
        t_toks, a_toks = title_tok_lists[idx], abs_tok_lists[idx]
        t_set, a_set = set(t_toks), set(a_toks)

        # 1. Concept coverage across parsed queries
        if has_query:
            cov_vals: list[float] = []
            full_flags: list[bool] = []
            excl_flags: list[bool] = []
            for pq in parsed_queries:
                if pq.root is None:
                    continue
                cov, full, excl = _eval_coverage(pq.root, t_norm, t_set, a_norm, a_set)
                cov_vals.append(cov)
                full_flags.append(full)
                excl_flags.append(excl)
            coverage = max(cov_vals) if cov_vals else 1.0
            all_required_matched = any(full_flags) if full_flags else True
            excluded_match = any(excl_flags)
        else:
            coverage = 1.0
            all_required_matched = True
            excluded_match = False

        # 2. Fielded BM25 (3:1 title:abstract; missing abstract stays 0.0)
        raw_bm25 = (w_t_bm25 * bm25_titles[idx] + w_a_bm25 * bm25_abstracts[idx]) / bm25_w_sum
        bm25_norm = (raw_bm25 / (raw_bm25 + 2.0)) if raw_bm25 > 0 else 0.0

        # 3. Phrase & proximity
        prox_vals = [
            val
            for pq in parsed_queries
            if (val := _proximity_score(pq, pos_tokens, t_norm, t_toks, a_norm, a_toks)) is not None
        ]
        proximity: float | None = max(prox_vals) if prox_vals else None

        # 4. Semantic / rerank evidence
        sem_val: float | None = None
        if has_semantic_signal:
            candidates_sem: list[float] = []
            if paper.rerank_score is not None and paper.reranked_by:
                candidates_sem.append(min(max(float(paper.rerank_score), 0.0), 1.0))
            if paper.semantic_score is not None and paper.semantic_source:
                candidates_sem.append(min(max(float(paper.semantic_score) / sem_scale, 0.0), 1.0))
            sem_val = max(candidates_sem) if candidates_sem else 0.0

        # Re-normalize available topic weights cleanly
        active_topic_parts: list[tuple[str, float, float]] = [
            ("coverage", cfg.coverage_weight, coverage),
            ("bm25", cfg.bm25_weight, bm25_norm),
        ]
        if proximity is not None:
            active_topic_parts.append(("proximity", cfg.proximity_weight, proximity))
        if sem_val is not None:
            active_topic_parts.append(("semantic", cfg.semantic_weight, sem_val))
        w_sum = sum(w for _, w, _ in active_topic_parts) or 1.0
        topic_score = sum((w / w_sum) * val for _, w, val in active_topic_parts)
        if excluded_match:
            topic_score = 0.0

        # Topic tier: prevents high citations or famous journals from jumping topic relevance
        metadata_insufficient = (
            (not paper.title or paper.title.strip() == "[untitled]") and not abs_present[idx]
        )
        strong_sem_support = (
            not has_explicit_boolean
            and sem_val is not None
            and sem_val >= 0.65
        )
        any_sem_support = (
            not has_explicit_boolean
            and sem_val is not None
            and sem_val > 0.0
        )
        if excluded_match:
            topic_tier = 0
        elif not has_query or all_required_matched or strong_sem_support:
            topic_tier = 3
        elif coverage > 0 or any_sem_support:
            topic_tier = 2
        else:
            topic_tier = 1

        # Multi-source consensus R (best rank per independent source, RRF k=60)
        rrf = sum(1.0 / (60.0 + max(1, rank)) for rank in item.source_ranks.values())
        consensus_score = min(rrf / max_rrf, 1.0) if max_rrf > 0 else 0.0

        # Keyword score preserved for backwards compatibility with existing callers/tests
        keyword_hits = sum(
            3 if (t in t_set or any(v in t_set for v in _singular_plural_variants(t)))
            else 1 if (t in a_set or any(v in a_set for v in _singular_plural_variants(t)))
            else 0
            for t in pos_tokens
        )

        # Relevance score (ONLY T + R; never citations/journal/freshness)
        rel_score = 0.85 * topic_score + 0.15 * consensus_score

        breakdown: dict[str, Any] = {
            "sort": sort,
            "score_note": "relative ranking signal, not a calibrated probability",
            "topic_tier": topic_tier,
            "topic_score": round(topic_score, 4),
            "consensus_score": round(consensus_score, 4),
            "topic_components": {
                name: {"value": round(val, 4), "weight": round(w / w_sum, 4)}
                for name, w, val in active_topic_parts
            },
            "excluded_match": excluded_match,
            "metadata_insufficient": metadata_insufficient,
            "reranked_by": paper.reranked_by,
            "semantic_source": paper.semantic_source,
        }

        final_score = rel_score
        if sort == "balanced":
            age_years, is_year_only = ages[idx]

            # C: Paper impact
            new_paper_shrunk = False
            if paper.citation_normalized_percentile is None and paper.citation_count is None:
                c_score = 0.5
                c_basis = "unknown_neutral"
            else:
                if paper.citation_normalized_percentile is not None:
                    pct_part = min(max(float(paper.citation_normalized_percentile), 0.0), 1.0)
                    c_basis = "openalex_percentile"
                elif idx in age_adj_pcts:
                    pct_part = age_adj_pcts[idx]
                    c_basis = "candidate_age_adjusted_rank"
                else:
                    pct_part = 0.5
                    c_basis = "candidate_single_neutral"
                if paper.citation_count is not None and p95_log_cit > 0:
                    log_part = min(math.log1p(max(0, paper.citation_count)) / p95_log_cit, 1.0)
                elif paper.citation_count == 0:
                    log_part = 0.0
                else:
                    log_part = pct_part
                w_pct = cfg.citation_percentile_weight
                c_score = w_pct * pct_part + (1.0 - w_pct) * log_part
                # New paper protection: published < 1 year -> shrink below-neutral toward 0.5
                if age_years is not None and age_years < 1.0 and c_score < 0.5:
                    alpha = max(0.0, min(1.0, age_years))
                    c_score = 0.5 - alpha * (0.5 - c_score)
                    new_paper_shrunk = True

            # J: Journal impact (2yr_mean_citedness mid-rank percentile + optional venues.yml preference)
            j_key = _journal_key(paper)
            if j_key and j_key in journal_pcts:
                j_obj = journal_pcts[j_key]
                j_basis = "openalex_2yr_mean_citedness_percentile"
            else:
                j_obj = 0.5
                j_basis = "unknown_neutral"
            pref_applied = False
            if any_venue_pref:
                pref = _venue_preference_for(paper, venue_catalog)
                pref_val = pref if pref is not None else 0.5
                w_pref = cfg.journal_preference_weight
                j_score = (1.0 - w_pref) * j_obj + w_pref * pref_val
                pref_applied = pref is not None
            else:
                j_score = j_obj

            # F: Freshness (2 ** (-age_years / half_life))
            if age_years is None:
                f_score = 0.5
            else:
                f_score = 2.0 ** (-age_years / cfg.freshness_half_life_years)

            b_w_sum = (
                cfg.topic_weight
                + cfg.citation_weight
                + cfg.journal_weight
                + cfg.freshness_weight
                + cfg.consensus_weight
            )
            final_score = (
                cfg.topic_weight * topic_score
                + cfg.citation_weight * c_score
                + cfg.journal_weight * j_score
                + cfg.freshness_weight * f_score
                + cfg.consensus_weight * consensus_score
            ) / b_w_sum

            breakdown.update({
                "citation_score": round(c_score, 4),
                "citation_basis": c_basis,
                "new_paper_shrunk": new_paper_shrunk,
                "journal_score": round(j_score, 4),
                "journal_basis": j_basis,
                "journal_2yr_mean_citedness": paper.journal_2yr_mean_citedness,
                "journal_preference_applied": pref_applied,
                "freshness_score": round(f_score, 4),
                "age_years": round(age_years, 3) if age_years is not None else None,
                "age_year_only": is_year_only,
                "preprint": _is_preprint(paper),
                "preprint_policy": preprint_policy,
            })

        hit = SearchHit(
            paper=paper,
            sources=sorted(item.sources),
            source_ranks=item.source_ranks,
            score=round(final_score, 6),
            keyword_score=float(keyword_hits),
            bm25_score=round(raw_bm25, 6),
            score_breakdown=breakdown,
        )
        scored_rows.append((topic_tier, hit))

    # Sort primarily by topic tier (descending), then score (descending), then stable tie-breaker
    scored_rows.sort(key=lambda row: (-row[0], -row[1].score, _stable_tie_key(row[1])))
    ordered_hits = [hit for _, hit in scored_rows]

    if sort == "balanced" and preprint_policy == "auto" and not relax_preprint_cap:
        ordered_hits = _apply_preprint_cap(
            scored_rows,
            limit=limit or len(ordered_hits),
            max_ratio=cfg.preprint_max_ratio,
        )
    elif sort in {"recent", "citations"}:
        ordered_hits = sort_hits(ordered_hits, sort=sort)

    return ordered_hits


def _apply_preprint_cap(
    scored_rows: list[tuple[int, SearchHit]],
    *,
    limit: int,
    max_ratio: float,
) -> list[SearchHit]:
    """Limit preprints in the top `limit` to ceil(limit * max_ratio) by preferring formal
    published papers within the SAME topic tier. Never lets a lower-tier (off-topic)
    formal paper displace a higher-tier (strongly relevant) preprint.
    """
    if not scored_rows or limit <= 0:
        return [hit for _, hit in scored_rows]
    max_preprints = math.ceil(limit * max_ratio)
    # Process tier-by-tier (descending) so lower tiers never jump above higher tiers
    by_tier: dict[int, list[SearchHit]] = {}
    for tier, hit in scored_rows:
        by_tier.setdefault(tier, []).append(hit)

    selected: list[SearchHit] = []
    deferred_all: list[SearchHit] = []
    preprints_selected = 0

    for tier in sorted(by_tier.keys(), reverse=True):
        tier_hits = by_tier[tier]
        tier_deferred: list[SearchHit] = []
        for hit in tier_hits:
            if len(selected) >= limit:
                tier_deferred.append(hit)
                continue
            if _is_preprint(hit.paper):
                if preprints_selected < max_preprints:
                    selected.append(hit)
                    preprints_selected += 1
                else:
                    tier_deferred.append(hit)
            else:
                selected.append(hit)
        # If this tier didn't fill `limit` with non-preprints, relax cap within this tier
        # BEFORE moving down to a lower (less relevant) topic tier!
        remaining_needed = limit - len(selected)
        if remaining_needed > 0 and tier_deferred:
            # Fill from deferred preprints in this same tier so off-topic formal papers don't jump ahead
            take = tier_deferred[:remaining_needed]
            selected.extend(take)
            preprints_selected += sum(1 for h in take if _is_preprint(h.paper))
            tier_deferred = tier_deferred[remaining_needed:]
        deferred_all.extend(tier_deferred)

    return selected + deferred_all


def sort_hits(hits: list[SearchHit], sort: str = "relevance") -> list[SearchHit]:
    if sort in {"relevance", "balanced"}:
        return hits
    if sort == "recent":
        return sorted(
            hits,
            key=lambda hit: (
                hit.paper.published_date or (f"{hit.paper.year:04d}" if hit.paper.year else ""),
                hit.score,
                hit.paper.title.casefold(),
            ),
            reverse=True,
        )
    if sort == "citations":
        return sorted(
            hits,
            key=lambda hit: (
                hit.paper.citation_count if hit.paper.citation_count is not None else -1,
                hit.score,
            ),
            reverse=True,
        )
    raise ValueError(f"unsupported sort: {sort}")
