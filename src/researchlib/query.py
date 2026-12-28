"""Small deterministic adapters and evaluator for provider query syntaxes.

Providers that accept Boolean syntax (OpenAlex, PubMed, Europe PMC, arXiv)
receive Boolean expressions directly; plain-text endpoints (Crossref,
OpenAlex semantic search) receive positive plain terms/variants.
"""
from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass

_UNICODE_HYPHENS = re.compile(r"[\u2010\u2011\u2012\u2013\u2014\u2015\u2212]")
_PARTS = re.compile(r'"[^"]+"|\(|\)|\b(?:AND|OR|NOT)\b|[^\s()]+', re.I)
_TOKEN_RE = re.compile(r"[a-z0-9]+(?:[-_.][a-z0-9]+)*", re.I)
_NATIVE_FIELD_PREFIX = re.compile(r"^(?:all|ti|abs|au|cat|TITLE|AUTH|FIRST_AUTH|JOURNAL|DOI|EXT_ID|SRC|PUBLISHER):", re.I)
_PUBMED_FIELD_SUFFIX = re.compile(r"\[[^\]]+\]$")


def normalize_text(text: str) -> str:
    """Normalize case, Unicode hyphens/dashes, and whitespace while keeping identifiers intact."""
    value = unicodedata.normalize("NFKC", text)
    value = _UNICODE_HYPHENS.sub("-", value)
    return " ".join(value.casefold().split())


def tokenize_text(text: str) -> list[str]:
    """Extract normalized tokens, preserving scientific identifiers, numbers, and short terms."""
    norm = normalize_text(text)
    return _TOKEN_RE.findall(norm)


def _strip_native_field(raw: str) -> str:
    """Strip known provider field wrappers for local matching without corrupting identifiers."""
    cleaned = raw.strip()
    if cleaned.startswith('"') and cleaned.endswith('"'):
        return cleaned[1:-1].strip()
    cleaned = _NATIVE_FIELD_PREFIX.sub("", cleaned)
    cleaned = _PUBMED_FIELD_SUFFIX.sub("", cleaned)
    return cleaned.strip('"').strip()


@dataclass(frozen=True)
class TermNode:
    raw: str
    normalized: str
    is_phrase: bool
    tokens: tuple[str, ...]


@dataclass(frozen=True)
class NotNode:
    child: QueryNode


@dataclass(frozen=True)
class AndNode:
    children: tuple[QueryNode, ...]


@dataclass(frozen=True)
class OrNode:
    children: tuple[QueryNode, ...]


QueryNode = TermNode | NotNode | AndNode | OrNode


@dataclass(frozen=True)
class ParsedQuery:
    raw: str
    root: QueryNode | None
    has_boolean: bool
    has_negation: bool
    positive_terms: tuple[TermNode, ...]
    excluded_terms: tuple[TermNode, ...]


def _collect_terms(node: QueryNode | None, *, negated: bool = False) -> tuple[list[TermNode], list[TermNode]]:
    if node is None:
        return [], []
    if isinstance(node, TermNode):
        return ([], [node]) if negated else ([node], [])
    if isinstance(node, NotNode):
        # Anything inside a NOT subtree is excluded and must not contribute positive terms.
        return _collect_terms(node.child, negated=True)
    pos_all: list[TermNode] = []
    neg_all: list[TermNode] = []
    for child in node.children:
        p, n = _collect_terms(child, negated=negated)
        pos_all.extend(p)
        neg_all.extend(n)
    return pos_all, neg_all


def parse_query(query: str) -> ParsedQuery:
    """Parse a Boolean query once into an AST with precedence: NOT > AND (explicit/implicit) > OR."""
    tokens = _PARTS.findall(query or "")
    if not tokens:
        return ParsedQuery(raw=query or "", root=None, has_boolean=False, has_negation=False, positive_terms=(), excluded_terms=())

    has_boolean = any(
        tok in {"(", ")"} or tok.upper() in {"AND", "OR", "NOT"}
        for tok in tokens
    )
    has_negation = any(tok.upper() == "NOT" for tok in tokens)
    pos = 0

    def peek() -> str | None:
        return tokens[pos] if pos < len(tokens) else None

    def parse_or() -> QueryNode | None:
        nonlocal pos
        items: list[QueryNode] = []
        first = parse_and()
        if first is not None:
            items.append(first)
        while (tok := peek()) is not None and tok.upper() == "OR":
            pos += 1
            nxt = parse_and()
            if nxt is not None:
                items.append(nxt)
        if not items:
            return None
        return items[0] if len(items) == 1 else OrNode(tuple(items))

    def parse_and() -> QueryNode | None:
        nonlocal pos
        items: list[QueryNode] = []
        first = parse_not()
        if first is not None:
            items.append(first)
        while (tok := peek()) is not None:
            upper = tok.upper()
            if upper == "AND":
                pos += 1
                nxt = parse_not()
                if nxt is not None:
                    items.append(nxt)
            elif upper == "OR" or tok == ")":
                break
            else:
                nxt = parse_not()
                if nxt is not None:
                    items.append(nxt)
        if not items:
            return None
        return items[0] if len(items) == 1 else AndNode(tuple(items))

    def parse_not() -> QueryNode | None:
        nonlocal pos
        if (tok := peek()) is not None and tok.upper() == "NOT":
            pos += 1
            child = parse_not()
            return NotNode(child) if child is not None else None
        return parse_primary()

    def parse_primary() -> QueryNode | None:
        nonlocal pos
        tok = peek()
        if tok is None:
            return None
        if tok == "(":
            pos += 1
            node = parse_or()
            if peek() == ")":
                pos += 1
            return node
        if tok == ")":
            pos += 1
            return None
        pos += 1
        is_phrase = tok.startswith('"') and tok.endswith('"')
        stripped = _strip_native_field(tok)
        norm = normalize_text(stripped)
        toks = tuple(tokenize_text(norm))
        if not norm and not toks:
            return None
        return TermNode(raw=tok, normalized=norm, is_phrase=is_phrase, tokens=toks)

    root = parse_or()
    pos_terms, neg_terms = _collect_terms(root)
    return ParsedQuery(
        raw=query,
        root=root,
        has_boolean=has_boolean,
        has_negation=has_negation,
        positive_terms=tuple(pos_terms),
        excluded_terms=tuple(neg_terms),
    )


def _strip_negated_clauses(query: str) -> str:
    """Remove arbitrarily nested NOT (...) and NOT term clauses from a query string."""
    tokens = _PARTS.findall(query or "")
    out: list[str] = []
    i = 0
    while i < len(tokens):
        tok = tokens[i]
        upper = tok.upper()
        if upper == "AND" and i + 1 < len(tokens) and tokens[i + 1].upper() == "NOT":
            i += 1
            continue
        if upper == "NOT":
            i += 1
            # Skip chained NOTs
            while i < len(tokens) and tokens[i].upper() == "NOT":
                i += 1
            if i < len(tokens):
                if tokens[i] == "(":
                    depth = 1
                    i += 1
                    while i < len(tokens) and depth > 0:
                        if tokens[i] == "(":
                            depth += 1
                        elif tokens[i] == ")":
                            depth -= 1
                        i += 1
                else:
                    i += 1
            continue
        out.append(tok)
        i += 1
    joined = " ".join(out)
    joined = re.sub(r"\(\s+", "(", joined)
    joined = re.sub(r"\s+\)", ")", joined)
    return joined.strip()


def positive_query(query: str) -> str:
    """Remove explicitly excluded clauses (including nested NOT groups) from relevance-bearing text."""
    return _strip_negated_clauses(query)


def plain_query(query: str) -> str:
    """Remove Boolean syntax/negative clauses for plain-text search APIs."""
    clean = positive_query(query)
    clean = re.sub(r"\b(?:AND|OR|NOT)\b", " ", clean, flags=re.I)
    clean = re.sub(r'[()"]', " ", clean)
    return " ".join(clean.split())


def openalex_query(query: str) -> str:
    """Normalize a Boolean query for OpenAlex `search=` (requires uppercase AND/OR/NOT)."""
    tokens = _PARTS.findall(query)
    out: list[str] = []
    for token in tokens:
        if token.startswith('"') and token.endswith('"'):
            inner = " ".join(token[1:-1].split())
            if inner:
                out.append(f'"{inner}"')
        elif token in {"(", ")"}:
            out.append(token)
        elif token.upper() in {"AND", "OR", "NOT"}:
            out.append(token.upper())
        else:
            out.append(token)
    joined = " ".join(out)
    joined = re.sub(r"\(\s+", "(", joined)
    joined = re.sub(r"\s+\)", ")", joined)
    return joined.strip()


def arxiv_query(query: str, *, field: str = "all") -> str:
    """Compile common AND/OR/NOT expression into arXiv field-prefixed terms (all: or ti:)."""
    if "all:" in query or "ti:" in query or "abs:" in query or "submittedDate:" in query:
        return query  # API-native queries
    tokens = _PARTS.findall(query)
    output: list[str] = []
    previous_operand = False
    for token in tokens:
        upper = token.upper()
        if upper in {"AND", "OR"}:
            if output and output[-1] not in {"AND", "OR", "ANDNOT", "("}:
                output.append(upper)
            previous_operand = False
        elif upper == "NOT":
            if output and output[-1] == "AND":
                output.pop()
            output.append("ANDNOT")
            previous_operand = False
        elif token == "(":
            if previous_operand:
                output.append("AND")
            output.append("(")
            previous_operand = False
        elif token == ")":
            if output and output[-1] in {"AND", "OR", "ANDNOT"}:
                output.pop()
            output.append(")")
            previous_operand = True
        else:
            if previous_operand:
                output.append("AND")
            literal = token.strip('"')
            output.append(f'{field}:"{literal}"')
            previous_operand = True
    return " ".join(output)


def europe_pmc_query(query: str, *, title_only: bool = False) -> str:
    # Europe PMC uses explicit AND NOT in its Boolean query grammar.
    normalized = re.sub(r"(?<!AND)\s+NOT\s+", " AND NOT ", query, flags=re.I)
    if not title_only:
        return normalized
    tokens = _PARTS.findall(normalized)
    out: list[str] = []
    for token in tokens:
        if token in {"(", ")"} or token.upper() in {"AND", "OR", "NOT"}:
            out.append(token.upper() if token.isalpha() else token)
        elif ":" in token and not token.startswith('"'):
            out.append(token)
        else:
            literal = token.strip('"')
            out.append(f'TITLE:"{literal}"' if " " in literal else f"TITLE:{literal}")
    joined = " ".join(out)
    joined = re.sub(r"\(\s+", "(", joined)
    joined = re.sub(r"\s+\)", ")", joined)
    return joined.strip()


def pubmed_query(query: str, *, field: str | None = None) -> str:
    """Optionally tag bare/quoted terms with a PubMed field tag like Title or Title/Abstract."""
    if not field:
        return query
    tokens = _PARTS.findall(query)
    out: list[str] = []
    for token in tokens:
        if token in {"(", ")"} or token.upper() in {"AND", "OR", "NOT"}:
            out.append(token.upper() if token.isalpha() else token)
        elif "[" in token and "]" in token:
            out.append(token)
        else:
            out.append(f"{token}[{field}]")
    joined = " ".join(out)
    joined = re.sub(r"\(\s+", "(", joined)
    joined = re.sub(r"\s+\)", ")", joined)
    return joined.strip()


def plain_variants(query: str, max_variants: int = 4) -> list[str]:
    """Turn OR-heavy Boolean strings into bounded simple searches for plain-text APIs."""
    cleaned = positive_query(query)
    groups = list(re.finditer(r"\(([^()]*)\)", cleaned))
    alternatives: list[list[str]] = []
    fixed: list[str] = []
    for found in groups:
        inner = found.group(1)
        if re.search(r"\s+OR\s+", inner, flags=re.I):
            parts = [plain_query(part) for part in re.split(r"\s+OR\s+", inner, flags=re.I)]
            values = list(dict.fromkeys(part for part in parts if part))
            if values:
                alternatives.append(values)
        else:
            term = plain_query(inner)
            if term:
                fixed.append(term)
    outside = re.sub(r"\([^()]*\)", " ", cleaned)
    if not alternatives and re.search(r"\s+OR\s+", outside, flags=re.I):
        alternatives.append([plain_query(v) for v in re.split(r"\s+OR\s+", outside, flags=re.I) if plain_query(v)])
    else:
        remaining = plain_query(outside)
        if remaining:
            fixed.append(remaining)
    if not alternatives:
        return [plain_query(cleaned)] if plain_query(cleaned) else []
    limit = max(1, min(max_variants, 16))
    results: list[str] = []
    for i in range(limit):
        selected = fixed + [values[i % len(values)] for values in alternatives]
        value = " ".join(selected)
        if value and value not in results:
            results.append(value)
    return results


def _term_matches_haystack(term: TermNode, haystack: str) -> bool:
    phrase = term.normalized
    if not phrase:
        return True
    if " " in phrase or "-" in phrase:
        if phrase in haystack:
            return True
        if "-" in phrase:
            alt_space = phrase.replace("-", " ")
            alt_joined = phrase.replace("-", "")
            if alt_space in haystack:
                return True
            if len(alt_joined) >= 5 and re.search(rf"\b{re.escape(alt_joined)}\b", haystack):
                return True
        return False
    return re.search(rf"\b{re.escape(phrase)}\b", haystack) is not None


def _eval_node(node: QueryNode | None, haystack: str) -> bool:
    if node is None:
        return True
    if isinstance(node, TermNode):
        return _term_matches_haystack(node, haystack)
    if isinstance(node, NotNode):
        return not _eval_node(node.child, haystack)
    if isinstance(node, AndNode):
        return all(_eval_node(child, haystack) for child in node.children)
    if isinstance(node, OrNode):
        return any(_eval_node(child, haystack) for child in node.children)
    return True


def matches_boolean_query(text: str, query: str) -> bool:
    """Evaluate a Boolean query (AND/OR/NOT, parentheses, quoted phrases) against text.

    Precedence: NOT > AND (explicit or implicit) > OR.
    """
    parsed = parse_query(query)
    if parsed.root is None:
        return True
    haystack = normalize_text(text)
    return _eval_node(parsed.root, haystack)
