"""Interactive terminal wizard and in-session result action loop over the core facade."""
from __future__ import annotations

import json
import os
import re
import shlex
import shutil
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Protocol

import typer

from . import app as api
from .cli import _echo, _paper, _render_get_warnings, _split_authors, _split_csv, _summary
from .config import ENV_KEY_SPECS, load_dotenv, read_env_file, save_env_values, user_env_path
from .formatting import format_bibtex, format_markdown
from .progress import TerminalProgress, _display_width, _truncate_display
from .watchlists import normalize_watchlist_slug

SEARCH_SOURCES = ("openalex", "europe_pmc", "pubmed", "crossref", "arxiv")
PREPRINT_SOURCES = ("arxiv", "biorxiv", "medrxiv")
SCOPES = (
    ("title_abstract", "Title + Abstract (default, high precision)"),
    ("title_abstract_keywords", "Title + Abstract + Keywords"),
    ("title", "Title only"),
    ("all", "All fields (includes fulltext on OpenAlex)"),
    ("semantic", "Semantic search (OpenAlex)"),
)


@dataclass(frozen=True)
class PromptChoice:
    title: str
    value: Any
    checked: bool = False


class Prompter(Protocol):
    def select(self, message: str, choices: list[PromptChoice], *, default: Any = None) -> Any | None: ...
    def checkbox(self, message: str, choices: list[PromptChoice]) -> list[Any] | None: ...
    def text(
        self,
        message: str,
        *,
        default: str = "",
        validate: Callable[[str], bool | str] | None = None,
    ) -> str | None: ...
    def confirm(self, message: str, *, default: bool = False) -> bool | None: ...


class QuestionaryPrompter:
    """Lazy-imported questionary prompter with NO_COLOR support and clean Ctrl+C handling."""

    @staticmethod
    def _style(q: Any) -> Any:
        if "NO_COLOR" in os.environ:
            return None
        return q.Style([
            ("qmark", "fg:#00bcd4 bold"),
            ("question", "bold"),
            ("answer", "fg:#00bcd4 bold"),
            ("pointer", "fg:#00bcd4 bold"),
            ("highlighted", "fg:#00bcd4 bold"),
            ("selected", "fg:#4caf50"),
            ("instruction", "fg:#888888"),
        ])

    @staticmethod
    def _to_choices(q: Any, choices: list[PromptChoice]) -> list[Any]:
        return [q.Choice(title=c.title, value=c.value, checked=c.checked) for c in choices]

    def select(self, message: str, choices: list[PromptChoice], *, default: Any = None) -> Any | None:
        import questionary

        q_choices = self._to_choices(questionary, choices)
        default_choice = next((c for c in q_choices if c.value == default), None) if default is not None else None
        try:
            return questionary.select(
                message,
                choices=q_choices,
                default=default_choice,
                style=self._style(questionary),
                use_shortcuts=False,
            ).ask()
        except (KeyboardInterrupt, EOFError):
            return None

    def checkbox(self, message: str, choices: list[PromptChoice]) -> list[Any] | None:
        import questionary

        q_choices = self._to_choices(questionary, choices)
        try:
            return questionary.checkbox(
                message,
                choices=q_choices,
                style=self._style(questionary),
            ).ask()
        except (KeyboardInterrupt, EOFError):
            return None

    def text(
        self,
        message: str,
        *,
        default: str = "",
        validate: Callable[[str], bool | str] | None = None,
    ) -> str | None:
        import questionary

        try:
            return questionary.text(
                message,
                default=default,
                validate=validate,
                style=self._style(questionary),
            ).ask()
        except (KeyboardInterrupt, EOFError):
            return None

    def confirm(self, message: str, *, default: bool = False) -> bool | None:
        import questionary

        try:
            return questionary.confirm(
                message,
                default=default,
                style=self._style(questionary),
            ).ask()
        except (KeyboardInterrupt, EOFError):
            return None


# ---------------------------------------------------------------------------
# Pure equivalent-CLI command builders
# ---------------------------------------------------------------------------

def build_search_command(
    query: str | None = None,
    *,
    sources: list[str] | None = None,
    scope: str = "title_abstract",
    mode: str = "quick",
    sort: str | None = None,
    limit: int = 10,
    from_year: int | None = None,
    to_year: int | None = None,
    from_date: str | None = None,
    to_date: str | None = None,
    author: list[str] | None = None,
    author_role: str = "any",
    author_match: str = "any",
    venue: list[str] | None = None,
    include_preprints: bool = True,
    preprint_policy: str = "auto",
) -> str:
    parts = ["rlib", "search"]
    if query and query.strip() and not query.strip().startswith("-"):
        parts.append(shlex.quote(query.strip()))
    for a in author or []:
        parts.extend(["-a", shlex.quote(a)])
    if author and author_role != "any":
        parts.extend(["--author-role", author_role])
    if author and author_match != "any":
        parts.extend(["--author-match", author_match])
    if sources:
        parts.extend(["-s", shlex.quote(",".join(sources))])
    if scope != "title_abstract":
        parts.extend(["--scope", scope])
    if mode != "quick":
        parts.extend(["--mode", mode])
    if sort is not None:
        parts.extend(["--sort", sort])
    if from_year is not None:
        parts.extend(["--from-year", str(from_year)])
    if to_year is not None:
        parts.extend(["--to-year", str(to_year)])
    if from_date:
        parts.extend(["--from-date", shlex.quote(from_date)])
    if to_date:
        parts.extend(["--to-date", shlex.quote(to_date)])
    if venue:
        parts.extend(["-v", shlex.quote(",".join(venue))])
    if not include_preprints:
        parts.append("--no-preprints")
    elif preprint_policy != "auto":
        parts.extend(["--preprint-policy", preprint_policy])
    if limit != 10:
        parts.extend(["-n", str(limit)])
    if query and query.strip().startswith("-"):
        parts.extend(["--", shlex.quote(query.strip())])
    return " ".join(parts)


def show_search_guidance(data: dict[str, Any], params: dict[str, Any]) -> None:
    if data.get("candidates_truncated"):
        _echo("Candidate limit reached. Additional matches may remain. Narrow the filters"
              + (" or try --mode deep." if params["mode"] == "quick" else "."))
    if data.get("display_truncated"):
        shown = data["returned"]
        available = min(100, data["unique_candidates"])
        _echo(f"Display limit reached. Showing {shown} of {data['unique_candidates']} ranked results.")
        if shown < available:
            typer.echo("Show more: " + build_search_command(**{**params, "limit": available}))
        elif shown >= 100:
            _echo("Maximum display limit is 100. Narrow the filters.")
    failures = {key.split(":")[0] for key in data.get("failures", {})}
    failed = [name for name in data.get("sources", SEARCH_SOURCES) if name in failures]
    if failed:
        typer.echo("Retry failed sources: " + build_search_command(**{**params, "sources": failed}))


def build_watchlist_command(
    name: str,
    *,
    venues: list[str] | None = None,
    scope: str | None = None,
    days: int | None = None,
    from_date: str | None = None,
    to_date: str | None = None,
    limit: int | None = None,
) -> str:
    parts = ["rlib", "watch", shlex.quote(name)]
    if venues:
        parts.extend(["-v", shlex.quote(",".join(venues))])
    if scope:
        parts.extend(["--scope", scope])
    if days is not None:
        parts.extend(["--days", str(days)])
    if from_date:
        parts.extend(["--from-date", shlex.quote(from_date)])
    if to_date:
        parts.extend(["--to-date", shlex.quote(to_date)])
    if limit is not None:
        parts.extend(["-n", str(limit)])
    return " ".join(parts)


def build_track_venues_command(
    *,
    venues: list[str] | None = None,
    query: str | None = None,
    scope: str = "title_abstract",
    days: int = 7,
    from_date: str | None = None,
    to_date: str | None = None,
    article_types: str = "articles",
    limit: int = 20,
) -> str:
    parts = ["rlib", "track", "venues"]
    if venues:
        parts.extend(["-v", shlex.quote(",".join(venues))])
    if query and query.strip():
        parts.extend(["-q", shlex.quote(query.strip())])
        if scope != "title_abstract":
            parts.extend(["--scope", scope])
    if from_date or to_date:
        if from_date:
            parts.extend(["--from-date", shlex.quote(from_date)])
        if to_date:
            parts.extend(["--to-date", shlex.quote(to_date)])
    elif days != 7:
        parts.extend(["--days", str(days)])
    if article_types == "all":
        parts.append("--all-types")
    if limit != 20:
        parts.extend(["-n", str(limit)])
    return " ".join(parts)


def build_track_preprints_command(
    *,
    query: str | None = None,
    scope: str = "title_abstract",
    sources: list[str] | None = None,
    categories: list[str] | None = None,
    days: int = 7,
    from_date: str | None = None,
    to_date: str | None = None,
    limit: int = 20,
) -> str:
    parts = ["rlib", "track", "preprints"]
    if query and query.strip():
        parts.extend(["-q", shlex.quote(query.strip())])
        if scope != "title_abstract":
            parts.extend(["--scope", scope])
    if sources and set(sources) != set(PREPRINT_SOURCES):
        parts.extend(["-s", shlex.quote(",".join(sources))])
    if categories:
        parts.extend(["-c", shlex.quote(",".join(categories))])
    if from_date or to_date:
        if from_date:
            parts.extend(["--from-date", shlex.quote(from_date)])
        if to_date:
            parts.extend(["--to-date", shlex.quote(to_date)])
    elif days != 7:
        parts.extend(["--days", str(days)])
    if limit != 20:
        parts.extend(["-n", str(limit)])
    return " ".join(parts)


def build_get_command(identifiers: list[str], *, output: str = "full") -> str:
    parts = ["rlib", "get", *(shlex.quote(i) for i in identifiers)]
    if output != "full":
        parts.extend(["--output", output])
    return " ".join(parts)


def build_related_command(
    identifier: str,
    *,
    direction: str = "both",
    sort: str = "citations",
    limit: int = 10,
    from_year: int | None = None,
) -> str:
    parts = ["rlib", "related", shlex.quote(identifier)]
    if direction != "both":
        parts.extend(["-d", direction])
    if sort != "citations":
        parts.extend(["--sort", sort])
    if from_year is not None:
        parts.extend(["--from-year", str(from_year)])
    if limit != 10:
        parts.extend(["-n", str(limit)])
    return " ".join(parts)


# ---------------------------------------------------------------------------
# Paper normalization & validation helpers
# ---------------------------------------------------------------------------

def _extract_paper(item: dict[str, Any]) -> dict[str, Any]:
    return item.get("paper") or item.get("record") or item


def _paper_identifier(paper: dict[str, Any]) -> str | None:
    if paper.get("doi"):
        return str(paper["doi"])
    if paper.get("pmid"):
        return f"pmid:{paper['pmid']}"
    if paper.get("arxiv_id"):
        return f"arxiv:{paper['arxiv_id']}"
    if paper.get("openalex_id"):
        return f"openalex:{paper['openalex_id']}"
    if paper.get("id"):
        return str(paper["id"])
    return None


def _short_label(paper: dict[str, Any], index: int, *, loaded: bool = False) -> str:
    title = str(paper.get("title") or "[untitled]").strip()
    year = paper.get("year") or (str(paper["published_date"])[:4] if paper.get("published_date") else "?")
    authors = paper.get("authors")
    if isinstance(authors, list) and authors:
        first = authors[0]["name"] if isinstance(authors[0], dict) else str(authors[0])
    else:
        first = paper.get("first_author") or "Unknown"
    prefix = f"#{index} "
    suffix = f" ({year}, {first})" + (" [loaded]" if loaded else "")
    cols = shutil.get_terminal_size(fallback=(100, 24)).columns
    budget = max(45, cols - 6 - _display_width(prefix) - _display_width(suffix))
    if _display_width(title) > budget:
        title = _truncate_display(title, budget)
    return f"{prefix}{title}{suffix}"


def _validate_int_range(raw: str, *, minimum: int, maximum: int, allow_blank: bool = False) -> bool | str:
    val = raw.strip()
    if not val:
        return True if allow_blank else f"Enter a whole number between {minimum} and {maximum}"
    if not re.fullmatch(r"\d+", val):
        return f"Enter a whole number between {minimum} and {maximum}"
    num = int(val)
    if not (minimum <= num <= maximum):
        return f"Must be between {minimum} and {maximum}"
    return True


def _parse_optional_int(raw: str | None) -> int | None:
    if raw is None or not raw.strip():
        return None
    return int(raw.strip())


def _print_cli_hint(cmd: str) -> None:
    _echo(f"CLI: {cmd}", fg=typer.colors.BRIGHT_BLACK)
    typer.echo()


def _render_list_results(
    data: dict[str, Any],
    *,
    summary_prefix: str = "",
    show_abstract: bool = False,
) -> list[dict[str, Any]]:
    if data.get("error"):
        _echo(f"Error: {data['error']}", fg=typer.colors.RED)
        return []
    _summary(data, prefix=summary_prefix)
    results = data.get("results", [])
    if not results:
        _echo("No matching papers found.", fg=typer.colors.YELLOW)
        typer.echo()
        return []
    for number, item in enumerate(results, 1):
        paper = _extract_paper(item)
        _paper(
            paper,
            number,
            sources=item.get("sources"),
            score=item.get("score"),
            abstract=show_abstract,
        )
    return results


# ---------------------------------------------------------------------------
# Interactive session
# ---------------------------------------------------------------------------

class InteractiveSession:
    """Stateless interactive wizard + in-session result action loop."""

    def __init__(self, prompter: Prompter | None = None) -> None:
        self.prompter: Prompter = prompter or QuestionaryPrompter()

    def run(self) -> None:
        load_dotenv()
        _echo("ResearchLib Interactive CLI (stateless real-time literature discovery)", fg=typer.colors.CYAN, bold=True)
        _echo("Use arrow keys to navigate, Enter to select, Ctrl+C to go back/exit.", fg=typer.colors.BRIGHT_BLACK)
        missing_recommended = [k for k in ("OPENALEX_API_KEY", "CONTACT_EMAIL") if not os.getenv(k)]
        if missing_recommended:
            _echo(
                f"Tip: {' / '.join(missing_recommended)} not set — choose 'Configure API keys' below "
                "or run 'rlib setup' to avoid rate limits and slow searches.",
                fg=typer.colors.YELLOW,
            )
        typer.echo()
        while True:
            action = self.prompter.select(
                "What would you like to do?",
                [
                    PromptChoice("Search papers (keyword / author)", "search"),
                    PromptChoice("Track watchlist (presets from watchlists.yml)", "watchlist"),
                    PromptChoice("Track journals (venues)", "track_venues"),
                    PromptChoice("Track preprints (arXiv / bioRxiv / medRxiv)", "track_preprints"),
                    PromptChoice("Get paper details & abstracts (by ID)", "get"),
                    PromptChoice("Explore related papers (references & citations)", "related"),
                    PromptChoice("Configure API keys & email (rlib setup)", "setup"),
                    PromptChoice("Inspect config & diagnostics (watchlists / venues / doctor)", "config"),
                    PromptChoice("Exit", "exit"),
                ],
            )
            if action in (None, "exit"):
                _echo("Goodbye.", fg=typer.colors.BRIGHT_BLACK)
                return
            if action == "search":
                self._flow_search()
            elif action == "watchlist":
                self._flow_watchlist()
            elif action == "track_venues":
                self._flow_track_venues()
            elif action == "track_preprints":
                self._flow_track_preprints()
            elif action == "get":
                self._flow_get_papers()
            elif action == "related":
                self._flow_related()
            elif action == "setup":
                self._flow_setup()
            elif action == "config":
                self._flow_config()

    def _flow_setup(self) -> None:
        env_path = user_env_path()
        file_vals = read_env_file(env_path)
        _echo(f"Configure API keys & email ({env_path})", fg=typer.colors.CYAN, bold=True)
        _echo("Leave blank to keep current value; enter '-' to clear.", fg=typer.colors.BRIGHT_BLACK)
        updates: dict[str, str | None] = {}
        for spec in ENV_KEY_SPECS:
            key = spec["key"]
            status = "set" if (file_vals.get(key) or os.getenv(key)) else "unset"
            hint = f" | {spec['url']}" if spec["url"] else ""
            _echo(f"{spec['label']} ({key}) [{status}] — {spec['benefit']}{hint}", indent="  ")
            raw = self.prompter.text(f"{key} (Enter to keep):")
            if raw is None:
                return
            val = raw.strip()
            if val == "-":
                updates[key] = None
            elif val:
                updates[key] = val
        if not updates:
            _echo("No changes made.", fg=typer.colors.BRIGHT_BLACK)
            typer.echo()
            return
        saved = save_env_values(updates, env_path)
        _echo(f"Saved to {saved} (shared by CLI and MCP).", fg=typer.colors.GREEN)
        typer.echo()

    # ------------------------------------------------------------------
    # Sub-flows
    # ------------------------------------------------------------------

    def _prompt_venues(self, *, allow_any: bool = True, allow_all_configured: bool = False) -> list[str] | None:
        cfg = api.list_config("venues")
        venues_map = cfg.get("venues") or {}
        mode_choices: list[PromptChoice] = []
        if allow_any:
            mode_choices.append(PromptChoice("Any journal (no filter)", "any"))
        if venues_map:
            mode_choices.append(PromptChoice(f"Pick from configured venues.yml ({len(venues_map)} journals)", "pick"))
        mode_choices.append(PromptChoice("Enter journal name(s) or ISSN(s)", "custom"))
        if allow_all_configured and venues_map:
            mode_choices.append(PromptChoice(f"All enabled venues in venues.yml ({len(venues_map)})", "all"))
        mode_choices.append(PromptChoice("<- Back", "back"))

        choice = self.prompter.select("Journal / venue filter:", mode_choices)
        if choice in (None, "back"):
            return None
        if choice == "any":
            return []
        if choice == "all":
            return []
        selected: list[str] = []
        if choice == "pick":
            picked = self.prompter.checkbox(
                "Select journals (Space to toggle, Enter to confirm):",
                [
                    PromptChoice(f"{info['name']} ({slug})", slug)
                    for slug, info in venues_map.items()
                ],
            )
            if picked is None:
                return None
            selected.extend(picked)
            extra = self.prompter.text("Additional journal name(s) or ISSN(s) (comma-separated, Enter to skip):")
            if extra is None:
                return None
            selected.extend(_split_csv([extra]) or [])
            return selected
        raw = self.prompter.text("Journal name(s), slug(s), or ISSN(s) (comma-separated):")
        if raw is None:
            return None
        return _split_csv([raw]) or []

    def _flow_search(self, initial: dict[str, Any] | None = None) -> None:
        state = dict(initial or {})
        query = self.prompter.text(
            "Keyword / Boolean query (Enter to skip if searching by author):",
            default=state.get("query") or "",
        )
        if query is None:
            return
        author_default = "; ".join(state["author"]) if state.get("author") else ""
        author_raw = self.prompter.text(
            "Author — name, ORCID, or OpenAlex A... (optional; ';' for multiple):",
            default=author_default,
        )
        if author_raw is None:
            return
        authors = _split_authors([author_raw])
        if not query.strip() and not authors:
            _echo("Please provide a keyword query or at least one author.", fg=typer.colors.YELLOW)
            typer.echo()
            return

        if initial is None:
            run_mode = self.prompter.select(
                "How would you like to run the search?",
                [
                    PromptChoice("Search now (default: title+abstract, quick, limit 10)", "now"),
                    PromptChoice("Customize filters (sort, scope, year, journal, sources, limit...)", "custom"),
                    PromptChoice("<- Back", "back"),
                ],
                default="now",
            )
        else:
            run_mode = self.prompter.select(
                "How would you like to run the search?",
                [
                    PromptChoice("Customize filters", "custom"),
                    PromptChoice("Search with current filters", "now"),
                    PromptChoice("<- Back", "back"),
                ],
                default="custom",
            )
        if run_mode in (None, "back"):
            return

        sources: list[str] | None = state.get("sources")
        scope: str = state.get("scope", "title_abstract")
        mode: str = state.get("mode", "quick")
        sort: str | None = state.get("sort")
        limit: int = state.get("limit", 10)
        from_year: int | None = state.get("from_year")
        to_year: int | None = state.get("to_year")
        author_role: str = state.get("author_role", "any")
        author_match: str = state.get("author_match", "any")
        venue: list[str] | None = state.get("venue")
        include_preprints: bool = state.get("include_preprints", True)
        preprint_policy: str = state.get("preprint_policy", "auto")

        if run_mode == "custom":
            sort_choice = self.prompter.select(
                "Sort order:",
                [
                    PromptChoice("Auto (balanced with query; recent for author-only)", "auto"),
                    PromptChoice("Balanced (topic-first + recency/impact + preprint cap)", "balanced"),
                    PromptChoice("Relevance (topic + source rank only)", "relevance"),
                    PromptChoice("Recent (newest first)", "recent"),
                    PromptChoice("Citations (most cited first)", "citations"),
                ],
                default=sort or "auto",
            )
            if sort_choice is None:
                return
            sort = None if sort_choice == "auto" else sort_choice

            scope = self.prompter.select(
                "Search field scope:",
                [PromptChoice(label, val) for val, label in SCOPES],
                default=scope,
            ) or ""
            if not scope:
                return

            mode = self.prompter.select(
                "Candidate budget mode:",
                [
                    PromptChoice("quick (fast, balanced)", "quick"),
                    PromptChoice("deep (broader recall)", "deep"),
                ],
                default=mode,
            ) or ""
            if not mode:
                return

            selected_set = set(sources) if sources else set(SEARCH_SOURCES)
            picked_sources = self.prompter.checkbox(
                "Data sources (Space to toggle, Enter to confirm):",
                [PromptChoice(src, src, checked=(src in selected_set)) for src in SEARCH_SOURCES],
            )
            if picked_sources is None:
                return
            if not picked_sources:
                _echo("At least one source must be selected.", fg=typer.colors.YELLOW)
                return
            sources = None if set(picked_sources) == set(SEARCH_SOURCES) else picked_sources

            from_year_raw = self.prompter.text(
                "From year (YYYY, Enter to skip):",
                default=str(from_year) if from_year else "",
                validate=lambda s: _validate_int_range(s, minimum=1800, maximum=2100, allow_blank=True),
            )
            if from_year_raw is None:
                return
            from_year = _parse_optional_int(from_year_raw)

            to_year_raw = self.prompter.text(
                "To year (YYYY, Enter to skip):",
                default=str(to_year) if to_year else "",
                validate=lambda s: _validate_int_range(s, minimum=1800, maximum=2100, allow_blank=True),
            )
            if to_year_raw is None:
                return
            to_year = _parse_optional_int(to_year_raw)

            picked_venues = self._prompt_venues(allow_any=True)
            if picked_venues is None:
                return
            venue = picked_venues or None

            if authors:
                author_role = self.prompter.select(
                    "Author position / role:",
                    [
                        PromptChoice("Any position", "any"),
                        PromptChoice("First author", "first"),
                        PromptChoice("Last author", "last"),
                        PromptChoice("Corresponding author", "corresponding"),
                    ],
                    default=author_role,
                ) or ""
                if not author_role:
                    return
                if len(authors) > 1:
                    author_match = self.prompter.select(
                        "Multiple authors match:",
                        [
                            PromptChoice("Any of the authors (OR)", "any"),
                            PromptChoice("All authors together (AND / co-authored)", "all"),
                        ],
                        default=author_match,
                    ) or ""
                    if not author_match:
                        return

            inc_pp = self.prompter.confirm("Include preprints (arXiv, etc.)?", default=include_preprints)
            if inc_pp is None:
                return
            include_preprints = inc_pp
            if include_preprints and (sort in (None, "balanced")):
                pp_choice = self.prompter.select(
                    "Preprint policy (for balanced sort):",
                    [
                        PromptChoice("Auto (limit preprints in top results)", "auto"),
                        PromptChoice("Unrestricted (no preprint ratio cap)", "unrestricted"),
                    ],
                    default=preprint_policy,
                )
                if pp_choice is None:
                    return
                preprint_policy = pp_choice

            limit_raw = self.prompter.text(
                "Max results (1-100):",
                default=str(limit),
                validate=lambda s: _validate_int_range(s, minimum=1, maximum=100),
            )
            if limit_raw is None:
                return
            limit = int(limit_raw.strip())

        params = {
            "query": query.strip() or None,
            "sources": sources,
            "scope": scope,
            "mode": mode,
            "sort": sort,
            "limit": limit,
            "from_year": from_year,
            "to_year": to_year,
            "author": authors,
            "author_role": author_role,
            "author_match": author_match,
            "venue": venue,
            "include_preprints": include_preprints,
            "preprint_policy": preprint_policy,
        }
        cmd = build_search_command(
            params["query"],
            sources=sources,
            scope=scope,
            mode=mode,
            sort=sort,
            limit=limit,
            from_year=from_year,
            to_year=to_year,
            author=authors,
            author_role=author_role,
            author_match=author_match,
            venue=venue,
            include_preprints=include_preprints,
            preprint_policy=preprint_policy,
        )
        label = f"Searching for '{params['query']}'..." if params["query"] else f"Searching papers by {', '.join(authors or [])}..."
        with TerminalProgress(label) as progress:
            data = api.search_papers(
                params["query"],
                sources=sources,
                scope=scope,  # type: ignore[arg-type]
                mode=mode,  # type: ignore[arg-type]
                sort=sort,  # type: ignore[arg-type]
                limit=limit,
                from_year=from_year,
                to_year=to_year,
                author=authors,
                author_role=author_role,  # type: ignore[arg-type]
                author_match=author_match,  # type: ignore[arg-type]
                venue=venue,
                include_preprints=include_preprints,
                preprint_policy=preprint_policy,  # type: ignore[arg-type]
                output="compact",
                on_progress=progress.update if progress.enabled else None,
            )
        _print_cli_hint(cmd)
        results = _render_list_results(data)
        show_search_guidance(data, params)
        if results:
            self._result_action_loop(
                results,
                heading=f"Search: {params['query']}" if params["query"] else f"Author: {', '.join(authors or [])}",
                rerun=lambda: self._flow_search(initial=params),
            )
        elif not data.get("error") and data.get("status") != "error":
            self._offer_empty_rerun(lambda: self._flow_search(initial=params))

    def _flow_create_watchlist(self, initial_slug: str | None = None) -> str | None:
        def _validate_slug(raw: str) -> bool | str:
            try:
                normalize_watchlist_slug(raw)
                return True
            except ValueError as exc:
                return str(exc)

        slug_raw = self.prompter.text(
            "Watchlist slug (e.g. protein-design, lowercase letters/digits/-/_):",
            default=initial_slug or "",
            validate=_validate_slug,
        )
        if slug_raw is None:
            return None
        slug = normalize_watchlist_slug(slug_raw)

        default_name = slug.replace("-", " ").replace("_", " ").title()
        name_raw = self.prompter.text(
            f"Display name (Enter for '{default_name}'):",
            default=default_name,
        )
        if name_raw is None:
            return None
        display_name = name_raw.strip() or default_name

        desc_raw = self.prompter.text("Short description (optional, Enter to skip):", default="")
        if desc_raw is None:
            return None
        description = desc_raw.strip() or None

        venues: list[str] = []
        include_venues = self.prompter.confirm("Include journals (venues)?", default=True)
        if include_venues is None:
            return None
        if include_venues:
            picked = self._prompt_venues(allow_any=False)
            if picked is None:
                return None
            venues = picked

        preprint_choices = [PromptChoice(src, src, checked=False) for src in PREPRINT_SOURCES]
        preprints_picked = self.prompter.checkbox(
            "Preprint sources (Space to toggle, Enter to skip/confirm):",
            preprint_choices,
        )
        if preprints_picked is None:
            return None
        preprint_sources = [str(s) for s in preprints_picked]

        categories: list[str] = []
        if preprint_sources:
            cats_raw = self.prompter.text(
                "Preprint categories (optional CSV, e.g. cs.AI,cs.LG, Enter to skip):",
                default="",
            )
            if cats_raw is None:
                return None
            categories = _split_csv([cats_raw]) or []

        query_raw = self.prompter.text(
            "Boolean keyword query (optional, Enter to skip):",
            default="",
        )
        if query_raw is None:
            return None
        query = query_raw.strip() or None

        scope: str | None = None
        if query:
            scope_choice = self.prompter.select(
                "Keyword search scope:",
                [PromptChoice(label, val) for val, label in SCOPES],
                default="title_abstract",
            )
            if scope_choice is None:
                return None
            scope = scope_choice

        days_raw = self.prompter.text(
            "Default lookback window in days:",
            default="7",
            validate=lambda s: _validate_int_range(s, minimum=1, maximum=3650),
        )
        if days_raw is None:
            return None
        days = int(days_raw.strip())

        limit_raw = self.prompter.text(
            "Default max results (1-100, Enter for 20):",
            default="",
            validate=lambda s: _validate_int_range(s, minimum=1, maximum=100, allow_blank=True),
        )
        if limit_raw is None:
            return None
        limit = _parse_optional_int(limit_raw)

        res = api.manage_watchlist(
            "save",
            slug,
            name=display_name,
            description=description,
            query=query,
            scope=scope,  # type: ignore[arg-type]
            venues=venues,
            preprint_sources=preprint_sources,
            categories=categories,
            days=days,
            limit=limit,
            overwrite=False,
        )
        if res.get("status") == "conflict":
            existing = res.get("existing") or {}
            _echo(
                f"Watchlist '{slug}' already exists: {existing.get('name', slug)} "
                f"(days={existing.get('days', 7)}, venues={len(existing.get('venues') or [])})",
                fg=typer.colors.YELLOW,
            )
            confirm_ow = self.prompter.confirm(f"Overwrite existing watchlist '{slug}'?", default=False)
            if not confirm_ow:
                _echo("Cancelled.", fg=typer.colors.YELLOW)
                typer.echo()
                return None
            res = api.manage_watchlist(
                "save",
                slug,
                name=display_name,
                description=description,
                query=query,
                scope=scope,  # type: ignore[arg-type]
                venues=venues,
                preprint_sources=preprint_sources,
                categories=categories,
                days=days,
                limit=limit,
                overwrite=True,
            )

        if res.get("status") != "ok":
            _echo(f"Could not save watchlist: {res.get('error', 'unknown error')}", fg=typer.colors.RED)
            typer.echo()
            return None

        action = res.get("action", "saved")
        _echo(f"Watchlist '{slug}' {action} in {res.get('path')}", fg=typer.colors.GREEN, bold=True)
        _print_cli_hint(f"rlib watch {slug}")
        typer.echo()
        return slug

    def _flow_delete_watchlist(self) -> None:
        cfg = api.list_config("watchlists")
        watchlists = cfg.get("watchlists") or {}
        if not watchlists:
            _echo("No watchlists to delete.", fg=typer.colors.YELLOW)
            typer.echo()
            return
        choices = [
            PromptChoice(f"{slug} — {wl['name']}", slug)
            for slug, wl in watchlists.items()
        ]
        choices.append(PromptChoice("<- Back", "back"))
        slug = self.prompter.select("Select a watchlist to delete:", choices)
        if slug in (None, "back"):
            return
        confirm_del = self.prompter.confirm(f"Delete watchlist '{slug}'?", default=False)
        if not confirm_del:
            _echo("Cancelled.", fg=typer.colors.YELLOW)
            typer.echo()
            return
        res = api.manage_watchlist("delete", slug)
        if res.get("status") != "ok":
            _echo(f"Could not delete watchlist: {res.get('error', 'unknown error')}", fg=typer.colors.RED)
        else:
            _echo(f"Deleted watchlist '{slug}' from {res.get('path')}", fg=typer.colors.GREEN)
        typer.echo()

    def _flow_watchlist(self, initial: dict[str, Any] | None = None) -> None:
        cfg = api.list_config("watchlists")
        watchlists = cfg.get("watchlists") or {}

        state = dict(initial or {})
        wl_choices: list[PromptChoice] = [
            PromptChoice("+ Create new watchlist", "__create__"),
        ]
        wl_choices.extend(
            PromptChoice(
                f"{slug} — {wl['name']} (days={wl.get('days', 7)}, venues={len(wl.get('venues') or [])})",
                slug,
            )
            for slug, wl in watchlists.items()
        )
        if watchlists:
            wl_choices.append(PromptChoice("- Delete a watchlist", "__delete__"))
        wl_choices.append(PromptChoice("<- Back", "back"))
        slug = self.prompter.select("Select a watchlist:", wl_choices, default=state.get("name"))
        if slug in (None, "back"):
            return
        if slug == "__create__":
            created_slug = self._flow_create_watchlist()
            if created_slug:
                run_now = self.prompter.confirm(f"Run watchlist '{created_slug}' now?", default=True)
                if run_now:
                    self._flow_watchlist(initial={"name": created_slug})
            return
        if slug == "__delete__":
            self._flow_delete_watchlist()
            return

        run_mode = self.prompter.select(
            f"Run '{slug}' with preset defaults or override parameters?",
            [
                PromptChoice("Run with preset defaults", "default"),
                PromptChoice("Override days / scope / journals / limit", "override"),
                PromptChoice("<- Back", "back"),
            ],
            default="override" if initial else "default",
        )
        if run_mode in (None, "back"):
            return

        days: int | None = state.get("days")
        scope: str | None = state.get("scope")
        venues: list[str] | None = state.get("venues")
        limit: int | None = state.get("limit")

        if run_mode == "override":
            preset = watchlists[slug]
            days_raw = self.prompter.text(
                f"Lookback days (preset: {preset.get('days', 7)}, Enter to keep):",
                default=str(days) if days is not None else "",
                validate=lambda s: _validate_int_range(s, minimum=1, maximum=3650, allow_blank=True),
            )
            if days_raw is None:
                return
            days = _parse_optional_int(days_raw)

            scope_choice = self.prompter.select(
                "Override scope:",
                [PromptChoice("Keep preset default", "keep"), *(PromptChoice(label, val) for val, label in SCOPES)],
                default=scope or "keep",
            )
            if scope_choice is None:
                return
            scope = None if scope_choice == "keep" else scope_choice

            override_venues = self.prompter.confirm("Override preset journals?", default=bool(venues))
            if override_venues is None:
                return
            if override_venues:
                picked = self._prompt_venues(allow_any=False)
                if picked is None:
                    return
                venues = picked or None

            limit_raw = self.prompter.text(
                f"Max results (1-100, preset: {preset.get('limit') or 20}, Enter to keep):",
                default=str(limit) if limit is not None else "",
                validate=lambda s: _validate_int_range(s, minimum=1, maximum=100, allow_blank=True),
            )
            if limit_raw is None:
                return
            limit = _parse_optional_int(limit_raw)

        params = {"name": slug, "venues": venues, "scope": scope, "days": days, "limit": limit}
        cmd = build_watchlist_command(slug, venues=venues, scope=scope, days=days, limit=limit)
        with TerminalProgress(f"Running watchlist '{slug}'...") as progress:
            data = api.track_watchlist(
                slug,
                venues=venues,
                scope=scope,  # type: ignore[arg-type]
                days=days,
                limit=limit,
                output="compact",
                on_progress=progress.update if progress.enabled else None,
            )
        _print_cli_hint(cmd)
        prefix = f"watchlist={slug} {data.get('window_start', '')}..{data.get('window_end', '')} | "
        results = _render_list_results(data, summary_prefix=prefix)
        if results:
            self._result_action_loop(
                results,
                heading=f"Watchlist: {slug} ({data.get('window_start', '')}..{data.get('window_end', '')})",
                rerun=lambda: self._flow_watchlist(initial=params),
            )
        elif not data.get("error") and data.get("status") != "error":
            self._offer_empty_rerun(lambda: self._flow_watchlist(initial=params))

    def _flow_track_venues(self, initial: dict[str, Any] | None = None) -> None:
        state = dict(initial or {})
        venues = self._prompt_venues(allow_any=False, allow_all_configured=True)
        if venues is None:
            return
        venues_arg = venues or None

        query_raw = self.prompter.text(
            "Optional keyword filter (Enter for all recent articles):",
            default=state.get("query") or "",
        )
        if query_raw is None:
            return
        query = query_raw.strip() or None

        scope = state.get("scope", "title_abstract")
        if query:
            scope_choice = self.prompter.select(
                "Keyword search scope:",
                [PromptChoice(label, val) for val, label in SCOPES],
                default=scope,
            )
            if scope_choice is None:
                return
            scope = scope_choice

        days_raw = self.prompter.text(
            "Lookback window in days:",
            default=str(state.get("days", 7)),
            validate=lambda s: _validate_int_range(s, minimum=1, maximum=3650),
        )
        if days_raw is None:
            return
        days = int(days_raw.strip())

        limit_raw = self.prompter.text(
            "Max results (1-100):",
            default=str(state.get("limit", 20)),
            validate=lambda s: _validate_int_range(s, minimum=1, maximum=100),
        )
        if limit_raw is None:
            return
        limit = int(limit_raw.strip())

        articles_only = self.prompter.confirm(
            "Research articles only (exclude editorials/corrections)?",
            default=state.get("article_types", "articles") == "articles",
        )
        if articles_only is None:
            return
        article_types = "articles" if articles_only else "all"

        params = {
            "venues": venues_arg,
            "query": query,
            "scope": scope,
            "days": days,
            "limit": limit,
            "article_types": article_types,
        }
        cmd = build_track_venues_command(
            venues=venues_arg,
            query=query,
            scope=scope,
            days=days,
            article_types=article_types,
            limit=limit,
        )
        with TerminalProgress("Tracking journals...") as progress:
            data = api.track_venues(
                days=days,
                venues=venues_arg,
                query=query,
                scope=scope,  # type: ignore[arg-type]
                article_types=article_types,  # type: ignore[arg-type]
                limit=limit,
                output="compact",
                on_progress=progress.update if progress.enabled else None,
            )
        _print_cli_hint(cmd)
        prefix = f"venues {data.get('window_start', '')}..{data.get('window_end', '')} | "
        results = _render_list_results(data, summary_prefix=prefix)
        if results:
            self._result_action_loop(
                results,
                heading=f"Tracked Venues ({data.get('window_start', '')}..{data.get('window_end', '')})",
                rerun=lambda: self._flow_track_venues(initial=params),
            )
        elif not data.get("error") and data.get("status") != "error":
            self._offer_empty_rerun(lambda: self._flow_track_venues(initial=params))

    def _flow_track_preprints(self, initial: dict[str, Any] | None = None) -> None:
        state = dict(initial or {})
        query_raw = self.prompter.text(
            "Optional keyword / Boolean query (Enter for all recent preprints):",
            default=state.get("query") or "",
        )
        if query_raw is None:
            return
        query = query_raw.strip() or None

        scope = state.get("scope", "title_abstract")
        if query:
            scope_choice = self.prompter.select(
                "Keyword search scope:",
                [PromptChoice(label, val) for val, label in SCOPES],
                default=scope,
            )
            if scope_choice is None:
                return
            scope = scope_choice

        selected_set = set(state.get("sources") or PREPRINT_SOURCES)
        picked_sources = self.prompter.checkbox(
            "Preprint servers (Space to toggle, Enter to confirm):",
            [PromptChoice(src, src, checked=(src in selected_set)) for src in PREPRINT_SOURCES],
        )
        if picked_sources is None:
            return
        if not picked_sources:
            _echo("At least one preprint server must be selected.", fg=typer.colors.YELLOW)
            return
        sources_arg = None if set(picked_sources) == set(PREPRINT_SOURCES) else picked_sources

        cat_raw = self.prompter.text(
            "Optional categories (e.g. cs.LG, q-bio.QM, bioinformatics; comma-separated, Enter to skip):",
            default=", ".join(state.get("categories") or []),
        )
        if cat_raw is None:
            return
        categories = _split_csv([cat_raw])

        days_raw = self.prompter.text(
            "Lookback window in days:",
            default=str(state.get("days", 7)),
            validate=lambda s: _validate_int_range(s, minimum=1, maximum=3650),
        )
        if days_raw is None:
            return
        days = int(days_raw.strip())

        limit_raw = self.prompter.text(
            "Max results (1-100):",
            default=str(state.get("limit", 20)),
            validate=lambda s: _validate_int_range(s, minimum=1, maximum=100),
        )
        if limit_raw is None:
            return
        limit = int(limit_raw.strip())

        params = {
            "query": query,
            "scope": scope,
            "sources": sources_arg,
            "categories": categories,
            "days": days,
            "limit": limit,
        }
        cmd = build_track_preprints_command(
            query=query,
            scope=scope,
            sources=sources_arg,
            categories=categories,
            days=days,
            limit=limit,
        )
        with TerminalProgress("Tracking preprints...") as progress:
            data = api.track_preprints(
                days=days,
                query=query,
                scope=scope,  # type: ignore[arg-type]
                sources=sources_arg,
                categories=categories,
                limit=limit,
                output="compact",
                on_progress=progress.update if progress.enabled else None,
            )
        _print_cli_hint(cmd)
        prefix = f"preprints {data.get('window_start', '')}..{data.get('window_end', '')} | "
        results = _render_list_results(data, summary_prefix=prefix)
        if results:
            self._result_action_loop(
                results,
                heading=f"Tracked Preprints ({data.get('window_start', '')}..{data.get('window_end', '')})",
                rerun=lambda: self._flow_track_preprints(initial=params),
            )
        elif not data.get("error") and data.get("status") != "error":
            self._offer_empty_rerun(lambda: self._flow_track_preprints(initial=params))

    def _flow_get_papers(self) -> None:
        raw = self.prompter.text("Enter 1-15 paper IDs (DOI, PMID, arXiv, or OpenAlex W..., space/comma-separated):")
        if raw is None:
            return
        ids = [tok.strip() for tok in re.split(r"[\s,]+", raw.strip()) if tok.strip()]
        if not ids:
            _echo("No identifiers provided.", fg=typer.colors.YELLOW)
            typer.echo()
            return
        if len(ids) > 15:
            _echo("Too many identifiers (max 15); truncating to the first 15.", fg=typer.colors.YELLOW)
            ids = ids[:15]
        cmd = build_get_command(ids, output="full")
        with TerminalProgress(f"Fetching {len(ids)} identifier(s)...") as progress:
            data = api.get_papers(
                ids,
                output="full",
                on_progress=progress.update if progress.enabled else None,
            )
        _print_cli_hint(cmd)
        if data.get("error"):
            _echo(f"Error: {data['error']}", fg=typer.colors.RED)
            typer.echo()
            return
        items = data.get("results", [])
        for number, item in enumerate(items, 1):
            _paper(item["record"], number, sources=item.get("sources"), abstract=True)
        _render_get_warnings(data)
        if items:
            self._result_action_loop(items, heading="Paper Details", already_full=True)

    def _flow_related(
        self,
        identifier: str | None = None,
        initial: dict[str, Any] | None = None,
        *,
        back_label: str = "Back to main menu",
    ) -> None:
        state = dict(initial or {})
        ident = identifier
        if not ident:
            ident_raw = self.prompter.text(
                "Target paper ID (DOI, OpenAlex W..., PMID, or arXiv ID):",
                default=state.get("identifier") or "",
            )
            if ident_raw is None or not ident_raw.strip():
                return
            ident = ident_raw.strip()

        direction = self.prompter.select(
            "Citation direction:",
            [
                PromptChoice("Incoming citations (papers citing this work)", "citations"),
                PromptChoice("Outgoing references (papers cited by this work)", "references"),
                PromptChoice("Both references and citations", "both"),
            ],
            default=state.get("direction", "citations"),
        )
        if direction is None:
            return

        sort = self.prompter.select(
            "Sort order:",
            [
                PromptChoice("Recent (newest first)", "recent"),
                PromptChoice("Citations (most cited first)", "citations"),
            ],
            default=state.get("sort", "recent"),
        )
        if sort is None:
            return

        from_year_raw = self.prompter.text(
            "From year (YYYY, Enter to skip):",
            default=str(state["from_year"]) if state.get("from_year") else "",
            validate=lambda s: _validate_int_range(s, minimum=1800, maximum=2100, allow_blank=True),
        )
        if from_year_raw is None:
            return
        from_year = _parse_optional_int(from_year_raw)

        limit_raw = self.prompter.text(
            "Max results per direction (1-100):",
            default=str(state.get("limit", 10)),
            validate=lambda s: _validate_int_range(s, minimum=1, maximum=100),
        )
        if limit_raw is None:
            return
        limit = int(limit_raw.strip())

        params = {
            "identifier": ident,
            "direction": direction,
            "sort": sort,
            "from_year": from_year,
            "limit": limit,
        }
        cmd = build_related_command(ident, direction=direction, sort=sort, limit=limit, from_year=from_year)
        with TerminalProgress(f"Fetching related papers for {ident}...") as progress:
            data = api.get_related_papers(
                ident,
                direction=direction,  # type: ignore[arg-type]
                sort=sort,  # type: ignore[arg-type]
                limit=limit,
                from_year=from_year,
                output="compact",
                on_progress=progress.update if progress.enabled else None,
            )
        _print_cli_hint(cmd)
        if data.get("error"):
            _echo(f"Error: {data['error']}", fg=typer.colors.RED)
            typer.echo()
            return

        status = data.get("status", "ok")
        _echo(
            f"ID: {data.get('identifier')} | status={status} | sort={data.get('sort')} | failures={len(data.get('failures') or {})}",
            fg=(
                typer.colors.RED if status in {"error", "invalid"}
                else typer.colors.GREEN if status == "ok"
                else typer.colors.YELLOW
            ),
        )
        if data.get("paper"):
            _echo(f"Target: {data['paper'].get('title')}", fg=typer.colors.CYAN, bold=True)
            typer.echo()

        combined: list[dict[str, Any]] = []
        number = 1
        for relation in ("references", "citations"):
            branch = data.get(relation)
            if branch is None:
                continue
            _echo(
                f"{relation}: total={branch['total']} | returned={branch['returned']} | "
                f"has_more={'yes' if branch['has_more'] else 'no'} | complete={branch['complete']}",
                fg=typer.colors.CYAN,
                bold=True,
            )
            for paper in branch.get("results", []):
                _paper(paper, number, abstract=False)
                combined.append(paper)
                number += 1
        for source, message in (data.get("failures") or {}).items():
            _echo(f"Warning [{source}]: {message}", fg=typer.colors.YELLOW, indent="  ")

        if combined:
            self._result_action_loop(
                combined,
                heading=f"Related: {data.get('identifier', ident)}",
                rerun=lambda: self._flow_related(identifier=ident, initial=params, back_label=back_label),
                back_label=back_label,
            )
        elif status != "error":
            _echo("No related papers found for the selected direction/filters.", fg=typer.colors.YELLOW)
            self._offer_empty_rerun(lambda: self._flow_related(identifier=ident, initial=params, back_label=back_label))

    def _flow_config(self) -> None:
        while True:
            section = self.prompter.select(
                "Inspect configuration & diagnostics:",
                [
                    PromptChoice("Configured watchlists (watchlists.yml)", "watchlists"),
                    PromptChoice("Configured venues & ISSNs (venues.yml)", "venues"),
                    PromptChoice("Doctor (config paths, providers & env keys)", "doctor"),
                    PromptChoice("<- Back", "back"),
                ],
            )
            if section in (None, "back"):
                return
            if section == "watchlists":
                data = api.list_config("watchlists")
                for slug, wl in (data.get("watchlists") or {}).items():
                    _echo(f"{slug} | {wl['name']}", fg=typer.colors.CYAN, bold=True)
                    if wl.get("description"):
                        _echo(wl["description"], indent="   ")
                    parts = [f"days={wl.get('days', 7)}"]
                    if wl.get("venues"):
                        parts.append(f"venues={', '.join(wl['venues'])}")
                    if wl.get("preprint_sources"):
                        parts.append(f"preprints={','.join(wl['preprint_sources'])}")
                    _echo(" | ".join(parts), indent="   ")
                typer.echo()
            elif section == "venues":
                data = api.list_config("venues")
                for slug, venue in (data.get("venues") or {}).items():
                    _echo(f"{slug} | {venue['name']}", fg=typer.colors.CYAN, bold=True)
                    aliases = venue.get("aliases") or []
                    suffix = f" | aliases: {', '.join(aliases)}" if aliases else ""
                    _echo(f"ISSN: {', '.join(venue['issns'])}{suffix}", indent="   ")
                typer.echo()
            elif section == "doctor":
                data = api.doctor_info()
                _echo(
                    f"mode={data['mode']} | providers={','.join(data['providers'])} | "
                    f"preprints={','.join(data['preprint_sources'])} | "
                    f"venues={data['venues']} | watchlists={data['watchlists']}",
                    fg=typer.colors.GREEN,
                )
                _echo(f"config: {data['config_path'] or '(defaults)'}", indent="  ")
                _echo(f"venues_file: {data['venues_file']}", indent="  ")
                _echo(f"watchlists_file: {data['watchlists_file']}", indent="  ")
                env_summary = ", ".join(f"{k}={'set' if v else 'unset'}" for k, v in data["env"].items())
                _echo(f"env: {env_summary}", indent="  ")
                typer.echo()

    # ------------------------------------------------------------------
    # In-session result action loop
    # ------------------------------------------------------------------

    def _offer_empty_rerun(self, rerun: Callable[[], None]) -> None:
        retry = self.prompter.confirm("No results found. Modify filters & run again?", default=False)
        if retry:
            rerun()

    def _result_action_loop(
        self,
        results: list[dict[str, Any]],
        *,
        heading: str,
        already_full: bool = False,
        rerun: Callable[[], None] | None = None,
        back_label: str = "Back to main menu",
    ) -> None:
        full_cache: dict[str, dict[str, Any]] = {}
        if already_full:
            for item in results:
                paper = _extract_paper(item)
                ident = _paper_identifier(paper)
                if ident:
                    full_cache[ident] = item

        n = len(results)
        noun = "paper" if n == 1 else "papers"
        show_list_option = False

        while True:
            actions: list[PromptChoice] = []
            if not already_full:
                actions.append(PromptChoice(f"View full details & abstracts (pick from {n} {noun})", "abstracts"))
            actions.append(PromptChoice("Explore references / citations (pick a paper)", "related"))
            actions.append(PromptChoice(f"Export results (all {n} or pick specific papers)", "export"))
            if show_list_option:
                actions.append(PromptChoice(f"Show result list again ({n} {noun})", "show_list"))
            if rerun is not None:
                actions.append(PromptChoice("Modify filters & run again", "rerun"))
            actions.append(PromptChoice(f"<- {back_label}", "back"))

            choice = self.prompter.select(f"Action for {heading} ({n} {noun}):", actions)
            if choice in (None, "back"):
                return
            if choice == "rerun" and rerun is not None:
                rerun()
                return
            if choice == "show_list":
                _echo(f"--- {heading} ({n} {noun}) ---", fg=typer.colors.CYAN, bold=True)
                for number, item in enumerate(results, 1):
                    paper = _extract_paper(item)
                    _paper(
                        paper,
                        number,
                        sources=item.get("sources"),
                        score=item.get("score"),
                        abstract=already_full,
                    )
            elif choice == "abstracts":
                if self._action_fetch_abstracts(results, full_cache, heading=heading):
                    show_list_option = True
            elif choice == "related":
                if self._action_related(results, parent_heading=heading):
                    show_list_option = True
            elif choice == "export":
                if self._action_export(results, heading=heading, full_cache=full_cache):
                    show_list_option = True

    def _action_fetch_abstracts(
        self,
        results: list[dict[str, Any]],
        full_cache: dict[str, dict[str, Any]],
        *,
        heading: str,
    ) -> bool:
        selectable: list[PromptChoice] = []
        id_to_index: dict[str, int] = {}
        for idx, item in enumerate(results, 1):
            paper = _extract_paper(item)
            ident = _paper_identifier(paper)
            if ident:
                id_to_index.setdefault(ident, idx)
                selectable.append(PromptChoice(_short_label(paper, idx, loaded=(ident in full_cache)), ident))
        if not selectable:
            _echo("None of the returned papers have a resolvable identifier (DOI/PMID/arXiv/OpenAlex).", fg=typer.colors.YELLOW)
            return False
        picked = self.prompter.checkbox(
            "Select up to 15 papers to fetch full details & abstracts (Space to select, Enter to confirm):",
            selectable,
        )
        if picked is None:
            return False
        if not picked:
            _echo("No papers selected (press Space to select items before Enter).", fg=typer.colors.YELLOW)
            return False
        if len(picked) > 15:
            _echo("Selecting first 15 papers (get_papers limit).", fg=typer.colors.YELLOW)
            picked = picked[:15]

        uncached = [ident for ident in picked if ident not in full_cache]
        fetch_data: dict[str, Any] | None = None
        if uncached:
            _print_cli_hint(build_get_command(uncached, output="full"))
            with TerminalProgress(f"Fetching {len(uncached)} paper(s)...") as progress:
                fetch_data = api.get_papers(
                    uncached,
                    output="full",
                    on_progress=progress.update if progress.enabled else None,
                )
            if fetch_data.get("error"):
                _echo(f"Error: {fetch_data['error']}", fg=typer.colors.RED)
                return False
            for item in fetch_data.get("results", []):
                req_id = item.get("requested_id")
                if req_id:
                    full_cache[req_id] = item

        _echo(
            f"--- Full details & abstracts ({len(picked)} selected from {heading}) ---",
            fg=typer.colors.CYAN,
            bold=True,
        )
        typer.echo()
        shown_any = False
        for ident in picked:
            cached = full_cache.get(ident)
            if cached is not None:
                orig_num = id_to_index.get(ident, 1)
                _paper(cached["record"], orig_num, sources=cached.get("sources"), abstract=True)
                shown_any = True
        if fetch_data is not None:
            _render_get_warnings(fetch_data)
        _echo("-" * min(shutil.get_terminal_size(fallback=(100, 24)).columns, 72), fg=typer.colors.BRIGHT_BLACK)
        return shown_any

    def _action_related(self, results: list[dict[str, Any]], *, parent_heading: str) -> bool:
        choices: list[PromptChoice] = []
        for idx, item in enumerate(results, 1):
            paper = _extract_paper(item)
            ident = _paper_identifier(paper)
            if ident:
                choices.append(PromptChoice(_short_label(paper, idx), ident))
        if not choices:
            _echo("None of the returned papers have a resolvable identifier.", fg=typer.colors.YELLOW)
            return False
        choices.append(PromptChoice(f"<- Back to {parent_heading}", "back"))
        selected_id = self.prompter.select("Choose a paper to explore its citation network:", choices)
        if selected_id in (None, "back"):
            return False
        self._flow_related(identifier=selected_id, back_label=f"Back to {parent_heading}")
        n = len(results)
        noun = "paper" if n == 1 else "papers"
        _echo(f"Returned to: {parent_heading} ({n} {noun})", fg=typer.colors.BRIGHT_BLACK)
        return True

    def _action_export(
        self,
        results: list[dict[str, Any]],
        *,
        heading: str,
        full_cache: dict[str, dict[str, Any]],
    ) -> bool:
        fmt = self.prompter.select(
            "Export format:",
            [
                PromptChoice("BibTeX (.bib)", "bibtex"),
                PromptChoice("Markdown (.md)", "markdown"),
                PromptChoice("Markdown with abstracts (.md)", "markdown_abs"),
                PromptChoice("JSON (.json)", "json"),
                PromptChoice(f"<- Back to {heading}", "back"),
            ],
        )
        if fmt in (None, "back"):
            return False

        scope_choice = self.prompter.select(
            "Which papers to export?",
            [
                PromptChoice(f"All {len(results)} results", "all"),
                PromptChoice("Select specific papers", "pick"),
                PromptChoice(f"<- Back to {heading}", "back"),
            ],
        )
        if scope_choice in (None, "back"):
            return False

        chosen_items = results
        if scope_choice == "pick":
            picked_indices = self.prompter.checkbox(
                "Select papers to export (Space to select, Enter to confirm):",
                [PromptChoice(_short_label(_extract_paper(item), idx), idx - 1) for idx, item in enumerate(results, 1)],
            )
            if picked_indices is None:
                return False
            if not picked_indices:
                _echo("No papers selected (press Space to select items before Enter).", fg=typer.colors.YELLOW)
                return False
            chosen_items = [results[i] for i in picked_indices]

        # Enrich compact records on demand when exporting BibTeX or Markdown+abstracts
        export_items = list(chosen_items)
        if fmt in {"bibtex", "markdown_abs"}:
            to_fetch: list[str] = []
            for item in export_items:
                paper = _extract_paper(item)
                ident = _paper_identifier(paper)
                is_compact = "authors" not in paper or (fmt == "markdown_abs" and "abstract" not in paper and paper.get("abstract_available"))
                if ident and ident not in full_cache and is_compact:
                    to_fetch.append(ident)
            if 0 < len(to_fetch) <= 15:
                with TerminalProgress(f"Enriching {len(to_fetch)} paper(s) for export...") as progress:
                    fetched = api.get_papers(
                        to_fetch,
                        output="full",
                        on_progress=progress.update if progress.enabled else None,
                    )
                for rec_item in fetched.get("results", []):
                    req_id = rec_item.get("requested_id")
                    if req_id:
                        full_cache[req_id] = rec_item
            elif len(to_fetch) > 15:
                _echo(
                    f"Note: {len(to_fetch)} compact records exceed get_papers limit (15); exporting cached/compact fields.",
                    fg=typer.colors.YELLOW,
                )
            export_items = [
                full_cache.get(_paper_identifier(_extract_paper(item)) or "", item)
                for item in export_items
            ]

        if fmt == "bibtex":
            rendered = format_bibtex(export_items)
            default_path = "papers.bib"
        elif fmt == "markdown":
            rendered = format_markdown(export_items, heading=heading, include_abstract=False)
            default_path = "papers.md"
        elif fmt == "markdown_abs":
            rendered = format_markdown(export_items, heading=heading, include_abstract=True)
            default_path = "papers.md"
        else:
            rendered = json.dumps([_extract_paper(i) for i in export_items], ensure_ascii=False, indent=2)
            default_path = "papers.json"

        dest = self.prompter.select(
            "Where should the export go?",
            [
                PromptChoice("Save to file", "file"),
                PromptChoice("Print to terminal", "print"),
                PromptChoice(f"<- Back to {heading}", "back"),
            ],
        )
        if dest in (None, "back"):
            return False
        if dest == "print":
            typer.echo(rendered)
            typer.echo()
            return True

        path_raw = self.prompter.text("File path:", default=default_path)
        if not path_raw or not path_raw.strip():
            return False
        target = Path(path_raw.strip())
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(rendered + "\n", encoding="utf-8")
        _echo(f"Saved {len(export_items)} paper(s) to {target}", fg=typer.colors.GREEN)
        typer.echo()
        return True


def run_watchlist_wizard(initial_slug: str | None = None, prompter: Prompter | None = None) -> str | None:
    """Launch the guided interactive watchlist creator."""
    return InteractiveSession(prompter=prompter)._flow_create_watchlist(initial_slug=initial_slug)


def run_interactive(prompter: Prompter | None = None) -> None:
    """Entry point for `rlib` (TTY default) and `rlib interactive`."""
    InteractiveSession(prompter=prompter).run()
