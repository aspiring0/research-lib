"""Human-friendly and scriptable CLI built directly over the core facade."""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import textwrap
from enum import Enum
from typing import Any

import typer

from . import __version__, i18n, maintenance, mcp_clients
from . import app as api
from .config import ENV_KEY_SPECS, load_dotenv, read_env_file, save_env_values, user_env_path
from .formatting import format_bibtex, format_markdown
from .i18n import t
from .progress import TerminalProgress

MAIN_EPILOG = """\
[bold cyan]Detailed Command Usage & Examples[/bold cyan]

[bold]1. search[/bold] - Multi-source search (OpenAlex, Europe PMC, PubMed, Crossref, arXiv)
  Usage:   rlib search [QUERY] [OPTIONS]   (QUERY optional if -a/--author is set)
  Filters: -s/--sources LIST   --scope SCOPE   --from-year/--to-year
           --from-date/--to-date   -v/--venue LIST   --no-preprints
           --preprint-policy auto|unrestricted
           -a/--author NAME|ORCID|A... (repeatable)
           --author-role any|first|last|corresponding   --author-match any|all
  Scope:   title_abstract (default) | title_abstract_keywords | title | all | semantic
  Ranking: --mode quick|deep   --sort balanced|relevance|recent|citations
  Output:  -n/--limit 1..100 (default 10)   --output compact|full
           --abstract          -f/--format text|markdown|bibtex|json
  Examples:
    rlib search "protein language model" -s openalex,arxiv --sort recent -n 15
    rlib search "small ORF" -v bioinformatics,nature-methods -f bibtex > refs.bib
    rlib search "microprotein" -a "Luis Pedro Coelho" --author-role last
    rlib search -a 0000-0002-9280-7885 --sort recent -n 10

[bold]2. get[/bold] - Fetch verified metadata & abstracts for 1-15 identifiers
  Usage:   rlib get <ID> [ID ...] [--output full|compact] [-f FORMAT]
  IDs:     DOI (10.1038/...), PMID (pmid:12345 / 12345),
           OpenAlex (W12345 / openalex:W12345), arXiv (2401.12345)
  Examples:
    rlib get 10.1038/s41586-024-01234-5 arxiv:2401.12345 pmid:12345678
    rlib get 10.1093/bioinformatics/btr275 -f bibtex

[bold]3. related[/bold] - References (outgoing) & citing works (incoming) via OpenAlex
  Usage:   rlib related <ID> [-d both|references|citations]
                             [--sort citations|recent] [--from-year YEAR]
                             [-n 1..100] [--abstract] [-f FORMAT]
  Examples:
    rlib related 10.1038/s41586-021-03819-2 -d citations --sort recent -n 20
    rlib related arxiv:2401.12345 -d references --from-year 2022 -f markdown

[bold]4. track venues[/bold] - Recent journal articles by journal name, slug, or ISSN
  Usage:   rlib track venues [-v NAME|SLUG|ISSN] [-q QUERY]
                             [--days N | --from-date/--to-date YYYY-MM-DD]
                             [--all-types] [-n 1..100 (default 20)] [-f FORMAT]
  Examples:
    rlib track venues -v "Nature,Science,Bioinformatics" --days 7
    rlib track venues -v "Nature Methods" -v "Cell Genomics" -q "protein"

[bold]5. track preprints[/bold] - Recent arXiv, bioRxiv, and medRxiv preprints
  Usage:   rlib track preprints [-q QUERY] [-s arxiv,biorxiv,medrxiv]
                                [-c/--category CAT] [--days N]
                                [--from-date/--to-date] [-n 20] [-f FORMAT]
  Examples:
    rlib track preprints -q "small ORF" -s arxiv,biorxiv --days 7
    rlib track preprints -c cs.LG,cs.AI -s arxiv --days 3

[bold]6. watch / track watchlist[/bold] - Watch custom journals or a watchlists.yml preset
  Usage:   rlib watch -v "Nature,Bioinformatics,Cell Genomics" [-q QUERY] [--days N]
           rlib watch <NAME> [-v OVERRIDE_VENUES] [--days N] [-n LIMIT] [-f FORMAT]
  Examples:
    rlib watch -v "Nature,Bioinformatics,Cell Genomics" --days 7
    rlib watch ai-agents --days 7
    rlib watch computational-biology -v "Nature,Science" -f markdown

[bold]7. mcp[/bold] - Connect ResearchLib MCP to Claude Code, Codex, Antigravity (agy), Cursor, or Claude Desktop
  Usage:   rlib mcp install [CLIENT] [--all] [--dry-run]
           rlib mcp uninstall CLIENT [--dry-run]
           rlib mcp config [CLIENT]
           rlib mcp prompt [CLIENT]
           rlib mcp status [-f text|json]
           rlib mcp serve
  Examples:
    rlib mcp install claude-code
    rlib mcp install codex
    rlib mcp install agy
    rlib mcp prompt

[bold]8. setup / lang / venues / watchlists / doctor / interactive[/bold] - Configure API keys, language, inspect config, or launch wizard
  Usage:   rlib               (launches interactive wizard in a terminal)
           rlib interactive   (explicitly launch interactive wizard)
           rlib lang [en|zh]  (view or set default CLI language; override once via --lang zh|en)
           rlib setup         (configure OPENALEX_API_KEY, CONTACT_EMAIL, NCBI_API_KEY)
           rlib venues [-f text|json]
           rlib watchlists [-f text|json]
           rlib watchlists add [SLUG] [-v ...] [-q ...] [--days 7]
           rlib doctor [-f text|json]

[bold cyan]Config & Environment[/bold cyan]
  - Config lookup: RESEARCHLIB_CONFIG -> ./config/ -> ~/.config/researchlib/
  - API keys & email (shared by CLI and MCP): run `rlib setup` (saves to ~/.config/researchlib/.env)
    OPENALEX_API_KEY, CONTACT_EMAIL, NCBI_API_KEY, RESEARCHLIB_LANG, RESEARCHLIB_NO_PROGRESS
  - Run `rlib <cmd> --help` (e.g. `rlib search --help`) for every option.
"""

TRACK_EPILOG = """\
[bold cyan]Examples[/bold cyan]
  rlib track venues -v "Nature,Science,Bioinformatics" --days 7
  rlib track venues -v "Nature Methods" -v "Cell Genomics" -q "protein design" --from-date 2026-12-01
  rlib track preprints -q "small ORF" -s arxiv,biorxiv --days 7
  rlib track preprints -c cs.LG -s arxiv --days 3
  rlib track watchlist ai-agents --days 7
"""

MCP_EPILOG = """\
[bold cyan]Examples[/bold cyan]
  rlib mcp install                 # interactive picker for detected AI clients
  rlib mcp install claude-code     # configure Claude Code (~/.claude.json)
  rlib mcp install codex           # configure Codex (~/.codex/config.toml)
  rlib mcp install agy             # configure Antigravity (~/.gemini/antigravity/mcp_config.json)
  rlib mcp install --all --dry-run # preview changes for all detected clients
  rlib mcp prompt                  # print a copy-paste prompt for any AI assistant
  rlib mcp status                  # check which AI clients are connected
"""

WATCHLISTS_EPILOG = """\
[bold cyan]Examples[/bold cyan]
  rlib watchlists                                         # list all configured watchlists
  rlib watchlists add                                     # guided interactive wizard (in a TTY)
  rlib watchlists add protein-design -v "Nature,Science" -q '"protein design"' --days 14
  rlib watchlists show protein-design                     # inspect one watchlist
  rlib watchlists remove protein-design                   # delete a watchlist
  rlib watchlists path                                    # show active & writable watchlists.yml paths
"""

app = typer.Typer(
    no_args_is_help=False,
    rich_markup_mode="rich",
    help="Stateless real-time scientific literature search, citation exploration, and journal/preprint tracking.",
    epilog=MAIN_EPILOG,
)
track_app = typer.Typer(
    no_args_is_help=True,
    rich_markup_mode="rich",
    help="Track recent publications from journals (venues), preprints, or watchlists.",
    epilog=TRACK_EPILOG,
)
mcp_app = typer.Typer(
    no_args_is_help=True,
    rich_markup_mode="rich",
    help="Connect, inspect, or run the ResearchLib MCP server for AI clients.",
    epilog=MCP_EPILOG,
)
watchlists_app = typer.Typer(
    invoke_without_command=True,
    rich_markup_mode="rich",
    help="List, create, inspect, or remove tracking watchlists.",
    epilog=WATCHLISTS_EPILOG,
)
app.add_typer(track_app, name="track")
app.add_typer(mcp_app, name="mcp")
app.add_typer(watchlists_app, name="watchlists")


def _is_interactive_tty() -> bool:
    return bool(sys.stdin.isatty() and sys.stdout.isatty())


@app.callback(invoke_without_command=True)
def main_callback(
    ctx: typer.Context,
    version: bool = typer.Option(False, "--version", is_eager=True, help="Show the installed version."),
    lang: str | None = typer.Option(
        None,
        "--lang",
        "-L",
        help="Override CLI display language for this run: en or zh.",
    ),
) -> None:
    """Launch interactive mode when run with no subcommand in a TTY; otherwise show help."""
    if version:
        typer.echo(f"ResearchLib {__version__}")
        raise typer.Exit()
    load_dotenv()
    explicit_lang: str | None = None
    if lang is not None:
        normalized = i18n.normalize_lang(lang)
        if normalized is None:
            raise typer.BadParameter(t("lang.unsupported", value=lang))
        explicit_lang = i18n.set_lang(normalized)
    else:
        i18n.reset_lang()
    ctx.obj = {"lang": explicit_lang}
    if ctx.invoked_subcommand is not None:
        return
    if _is_interactive_tty():
        from .interactive import run_interactive

        run_interactive(lang=explicit_lang)
        return
    typer.echo(ctx.get_help())


def _manage(*, update: bool = False, purge: bool = False) -> None:
    try:
        maintenance.manage(update=update, purge=purge)
    except (ValueError, OSError, subprocess.CalledProcessError) as exc:
        typer.echo(f"ResearchLib maintenance failed: {exc}", err=True)
        raise typer.Exit(1) from exc


@app.command("update")
def update_cmd() -> None:
    """Install the latest GitHub main release using the website installer."""
    _manage(update=True)


@app.command("uninstall")
def uninstall_cmd(
    purge: bool = typer.Option(False, "--purge", help="Also remove ~/.config/researchlib."),
) -> None:
    """Remove managed releases and both commands. Stop MCP clients first."""
    if purge:
        typer.confirm(t("cli.confirm_purge"), abort=True)
    _manage(purge=purge)
    typer.echo(t("cli.removed"))


@app.command("interactive")
def interactive_cmd(ctx: typer.Context) -> None:
    """Launch the guided interactive literature discovery wizard."""
    from .interactive import run_interactive

    explicit_lang = ctx.obj.get("lang") if isinstance(ctx.obj, dict) else None
    run_interactive(lang=explicit_lang)


class Mode(str, Enum):
    quick = "quick"
    deep = "deep"


class SearchScope(str, Enum):
    title_abstract = "title_abstract"
    title_abstract_keywords = "title_abstract_keywords"
    title = "title"
    all = "all"
    semantic = "semantic"


class SortOrder(str, Enum):
    balanced = "balanced"
    relevance = "relevance"
    recent = "recent"
    citations = "citations"


class PreprintPolicy(str, Enum):
    auto = "auto"
    unrestricted = "unrestricted"


class AuthorRole(str, Enum):
    any = "any"
    first = "first"
    last = "last"
    corresponding = "corresponding"


class AuthorMatch(str, Enum):
    any = "any"
    all = "all"


class RelatedDirection(str, Enum):
    both = "both"
    references = "references"
    citations = "citations"


class RelatedSort(str, Enum):
    citations = "citations"
    recent = "recent"


class Output(str, Enum):
    compact = "compact"
    full = "full"


class Format(str, Enum):
    text = "text"
    markdown = "markdown"
    bibtex = "bibtex"
    json = "json"


class SimpleFormat(str, Enum):
    text = "text"
    json = "json"


@app.command("lang")
def lang_cmd(
    language: str | None = typer.Argument(
        None,
        help="Language to set as default: en (English) or zh (Simplified Chinese). Omit to show current language.",
    ),
    format: SimpleFormat = typer.Option(SimpleFormat.text, "--format", "-f", help="Output format: text or json."),
) -> None:
    """Inspect or change the default CLI & interactive display language (en / zh)."""
    env_path = user_env_path()
    if language is None:
        active = i18n.get_lang()
        file_vals = read_env_file(env_path)
        saved_in_file = i18n.normalize_lang(file_vals.get(i18n.LANG_ENV_KEY)) is not None
        from_env = i18n.normalize_lang(os.getenv(i18n.LANG_ENV_KEY)) is not None
        if format == SimpleFormat.json:
            typer.echo(json.dumps({
                "lang": active,
                "label": i18n.lang_display_name(active),
                "saved": saved_in_file,
                "env_path": str(env_path),
            }, ensure_ascii=False))
            return
        if saved_in_file:
            source = t("lang.source_saved", path=env_path)
        elif from_env:
            source = t("lang.source_env")
        else:
            source = t("lang.source_default")
        _echo(
            t("lang.current", label=i18n.lang_display_name(active), code=active, source=source),
            fg=typer.colors.CYAN,
        )
        _echo(t("lang.usage_hint"), fg=typer.colors.BRIGHT_BLACK)
        return

    normalized = i18n.normalize_lang(language)
    if normalized is None:
        raise typer.BadParameter(t("lang.unsupported", value=language))
    saved_path = i18n.save_lang(normalized, env_path)
    if format == SimpleFormat.json:
        typer.echo(json.dumps({
            "lang": normalized,
            "label": i18n.lang_display_name(normalized),
            "saved": True,
            "env_path": str(saved_path),
        }, ensure_ascii=False))
        return
    _echo(
        t("lang.saved", label=i18n.lang_display_name(normalized), code=normalized, path=saved_path),
        fg=typer.colors.GREEN,
    )


def _split_csv(values: list[str] | None) -> list[str] | None:
    if not values:
        return None
    items = [part.strip() for raw in values for part in re.split(r",(?![^(]*\))", raw) if part.strip()]
    return items or None


def _split_authors(values: list[str] | None) -> list[str] | None:
    """Split repeatable --author options on ';' only (preserving commas in 'Last, First')."""
    if not values:
        return None
    items = [part.strip() for raw in values for part in raw.split(";") if part.strip()]
    return items or None


def _show_json_or_error(data: dict[str, Any], fmt: Format | SimpleFormat) -> bool:
    if fmt.value == "json":
        typer.echo(json.dumps(data, ensure_ascii=False))
        return True
    if data.get("error"):
        raise typer.BadParameter(str(data["error"]))
    return False


def _echo(
    text: str,
    *,
    fg: str | None = None,
    bold: bool = False,
    indent: str = "",
    subsequent_indent: str | None = None,
    err: bool = False,
) -> None:
    """Wrap plain text before styling; never emit ANSI to redirected stdout/stderr."""
    width = max(20, shutil.get_terminal_size(fallback=(100, 24)).columns)
    cont_indent = indent if subsequent_indent is None else subsequent_indent
    stream = sys.stderr if err else sys.stdout
    for line in str(text).splitlines() or [""]:
        wrapped = textwrap.fill(
            line,
            width=width,
            initial_indent=indent,
            subsequent_indent=cont_indent,
            break_long_words=False,
            break_on_hyphens=False,
        )
        typer.secho(
            wrapped,
            fg=fg,
            bold=bold,
            err=err,
            color=stream.isatty() and "NO_COLOR" not in os.environ,
        )


def _summary(data: dict[str, Any], prefix: str = "") -> None:
    failures = data.get("failures") or {}
    has_more = data.get("has_more", False)
    status = data.get("status", "ok")
    fg = typer.colors.RED if status == "error" else (typer.colors.YELLOW if (failures or has_more) else typer.colors.GREEN)
    _echo(
        f"{prefix}status={status} | returned={data.get('returned', len(data.get('results', [])))} | "
        f"unique={data.get('unique_candidates', 0)} | raw={data.get('raw_candidates', 0)} | "
        f"has_more={'yes' if has_more else 'no'} | failures={len(failures)}",
        fg=fg,
    )
    _echo("-" * min(shutil.get_terminal_size(fallback=(100, 24)).columns, 72), fg=typer.colors.BRIGHT_BLACK)
    for source, message in failures.items():
        _echo(t("common.warning_source", source=source, message=message), fg=typer.colors.YELLOW, indent="  ")
    if failures and not any("rlib setup" in str(msg) for msg in failures.values()):
        missing_tips: list[str] = []
        failed_keys = " ".join(failures).lower()
        if "openalex" in failed_keys and not os.getenv("OPENALEX_API_KEY"):
            missing_tips.append("OPENALEX_API_KEY")
        if "pubmed" in failed_keys and not os.getenv("NCBI_API_KEY"):
            missing_tips.append("NCBI_API_KEY")
        if "crossref" in failed_keys and not os.getenv("CONTACT_EMAIL"):
            missing_tips.append("CONTACT_EMAIL")
        if missing_tips:
            _echo(
                t("cli.tip_setup_keys", keys=" / ".join(missing_tips)),
                fg=typer.colors.YELLOW,
                indent="  ",
            )


def _author_line(paper: dict[str, Any]) -> str | None:
    authors = paper.get("authors")
    if isinstance(authors, list) and authors:
        names = [a["name"] if isinstance(a, dict) else str(a) for a in authors if a]
        if len(names) <= 3:
            return ", ".join(names)
        return t("common.authors_et_al", first=names[0], count=len(names))
    return paper.get("first_author")


def _paper(
    paper: dict[str, Any],
    number: int,
    *,
    sources: list[str] | None = None,
    score: float | None = None,
    abstract: bool = False,
) -> None:
    prefix = f"{number}. "
    _echo(
        f"{prefix}{paper.get('title') or t('common.untitled')}",
        fg=typer.colors.CYAN,
        bold=True,
        subsequent_indent=" " * len(prefix),
    )
    meta_parts = []
    author = _author_line(paper)
    if author:
        meta_parts.append(author)
    if paper.get("journal"):
        meta_parts.append(paper["journal"])
    when = paper.get("published_date") or (str(paper["year"]) if paper.get("year") else "-")
    meta_parts.append(when)
    if paper.get("citation_count") is not None:
        meta_parts.append(t("cli.citations", count=paper["citation_count"]))
    _echo(" · ".join(meta_parts), indent="   ")

    ids = []
    if paper.get("doi"):
        ids.append(f"DOI: {paper['doi']}")
    if paper.get("arxiv_id"):
        ids.append(f"arXiv: {paper['arxiv_id']}")
    if paper.get("pmid"):
        ids.append(f"PMID: {paper['pmid']}")
    if paper.get("openalex_id"):
        ids.append(f"OpenAlex: {paper['openalex_id']}")
    if ids:
        _echo(" | ".join(ids), indent="   ")

    url = paper.get("url") or paper.get("oa_url")
    if url:
        _echo(f"URL: {url}", indent="   ")

    origins = sources if sources is not None else (paper.get("sources") or ([paper["source"]] if paper.get("source") else []))
    tail = t("cli.sources", sources=", ".join(origins)) if origins else ""
    if score is not None:
        tail += f"{' | ' if tail else ''}{t('cli.score', score=score)}"
    if tail:
        _echo(tail, indent="   ")

    if abstract:
        if paper.get("abstract"):
            _echo(t("cli.abstract_label"), fg=typer.colors.BRIGHT_BLACK, indent="   ")
            _echo(paper["abstract"], indent="   ")
        else:
            _echo(t("cli.abstract_unavailable"), fg=typer.colors.BRIGHT_BLACK, indent="   ")
    typer.echo()


def _render_get_warnings(data: dict[str, Any]) -> None:
    if data.get("invalid"):
        _echo(t("cli.invalid_ids", ids=", ".join(str(x) for x in data["invalid"])), fg=typer.colors.RED)
    if data.get("not_found"):
        _echo(t("cli.not_found", ids=", ".join(str(x) for x in data["not_found"])), fg=typer.colors.YELLOW)
    if data.get("unresolved"):
        _echo(t("cli.unresolved_ids", ids=", ".join(str(x) for x in data["unresolved"])), fg=typer.colors.YELLOW)
    failures = data.get("failures") or {}
    if isinstance(failures, dict):
        for source, message in failures.items():
            _echo(t("common.warning_source", source=source, message=message), fg=typer.colors.RED, indent="  ")
    elif failures:
        _echo(t("cli.failures", failures=failures), fg=typer.colors.RED)


def _emit_list(
    data: dict[str, Any],
    fmt: Format,
    *,
    heading: str | None = None,
    summary_prefix: str = "",
    show_abstract: bool = False,
) -> None:
    if _show_json_or_error(data, fmt):
        return
    results = data.get("results", [])
    if fmt == Format.markdown:
        typer.echo(format_markdown(results, heading=heading, include_abstract=show_abstract))
        return
    if fmt == Format.bibtex:
        typer.echo(format_bibtex(results))
        return
    _summary(data, prefix=summary_prefix)
    if not results:
        _echo(t("cli.no_matching_papers"), fg=typer.colors.YELLOW)
        if data.get("window_start") and data.get("status") != "error":
            _echo(
                t("cli.tip_expand_window"),
                fg=typer.colors.BRIGHT_BLACK,
            )
        return
    for number, item in enumerate(results, 1):
        paper = item.get("paper", item)
        _paper(
            paper,
            number,
            sources=item.get("sources"),
            score=item.get("score"),
            abstract=show_abstract,
        )


@app.command(
    epilog=(
        "[bold cyan]Examples[/bold cyan]\n"
        '  rlib search "protein language model" -s openalex,arxiv --sort recent --from-year 2025 -n 15\n'
        '  rlib search "small ORF" -v bioinformatics,nature-methods -f bibtex > refs.bib\n'
        '  rlib search "microprotein" -a "Luis Pedro Coelho" --author-role last\n'
        '  rlib search -a "Peer Bork" -a "Luis Pedro Coelho" --author-match all --sort recent\n'
        "  rlib search -a 0000-0002-9280-7885 --sort recent -n 10"
    )
)
def search(
    query: str | None = typer.Argument(
        None, help="Search query (Boolean AND/OR/NOT and quoted phrases; optional if -a/--author is set)."
    ),
    sources: list[str] | None = typer.Option(
        None, "--sources", "-s",
        help="Providers to query: openalex, europe_pmc, pubmed, crossref, arxiv (repeatable or comma-separated; default: all enabled).",
    ),
    scope: SearchScope = typer.Option(
        SearchScope.title_abstract, "--scope",
        help="Search field scope: title_abstract (default), title_abstract_keywords, title, all, or semantic.",
    ),
    mode: Mode = typer.Option(Mode.quick, help="Candidate budget mode: quick (fast) or deep (broader recall)."),
    sort: SortOrder | None = typer.Option(
        None, "--sort",
        help="Result ordering: balanced (default with query), relevance (topic + source rank only), recent (default for author-only), or citations.",
    ),
    explain: bool = typer.Option(False, "--explain", help="Show ranking signals, topic tier, source ranks and degradation notes in text output."),
    limit: int = typer.Option(10, "--limit", "-n", help="Max results to display (clamped to 1-100)."),
    from_year: int | None = typer.Option(None, help="Start publication year (inclusive)."),
    to_year: int | None = typer.Option(None, help="End publication year (inclusive)."),
    from_date: str | None = typer.Option(None, help="Start publication date (YYYY-MM-DD, inclusive)."),
    to_date: str | None = typer.Option(None, help="End publication date (YYYY-MM-DD, inclusive)."),
    author: list[str] | None = typer.Option(
        None, "--author", "-a",
        help="Filter by author name, ORCID (0000-...), or OpenAlex ID (A...); repeatable or ';'-separated.",
    ),
    author_role: AuthorRole = typer.Option(
        AuthorRole.any, "--author-role",
        help="Author position filter: any (default), first, last, or corresponding.",
    ),
    author_match: AuthorMatch = typer.Option(
        AuthorMatch.any, "--author-match",
        help="Multi-author logic: any (OR, default) or all (AND, co-authored papers).",
    ),
    venue: list[str] | None = typer.Option(
        None, "--venue", "-v",
        help="Filter by journal slug (see `rlib venues`), name, or ISSN (repeatable or comma-separated).",
    ),
    no_preprints: bool = typer.Option(False, "--no-preprints", help="Exclude preprints (skips arXiv and preprint records)."),
    preprint_policy: PreprintPolicy = typer.Option(
        PreprintPolicy.auto, "--preprint-policy",
        help="Preprint handling for balanced sort: auto (default cap) or unrestricted (no ratio cap; overridden by --no-preprints).",
    ),
    output: Output = typer.Option(Output.compact, help="Payload detail: compact (omits abstracts) or full."),
    abstract: bool = typer.Option(False, "--abstract", help="Print abstracts in text/markdown output (implies --output full)."),
    format: Format = typer.Option(Format.text, "--format", "-f", help="Output format: text, markdown, bibtex, or json."),
) -> None:
    """Search scholarly APIs by query, author (name/ORCID/OpenAlex ID), or both."""
    authors = _split_authors(author)
    if not (query and query.strip()) and not authors:
        raise typer.BadParameter("provide a search QUERY or at least one --author / -a filter")
    if explain and format != Format.text:
        raise typer.BadParameter("--explain requires text output")
    effective_output = Output.full if (abstract or explain or format == Format.bibtex) else output
    params = dict(
        query=query, sources=_split_csv(sources), scope=scope.value, mode=mode.value,
        sort=sort.value if sort is not None else None, limit=limit,
        from_year=from_year, to_year=to_year, from_date=from_date, to_date=to_date,
        author=authors, author_role=author_role.value, author_match=author_match.value,
        venue=_split_csv(venue), include_preprints=not no_preprints,
        preprint_policy=preprint_policy.value,
    )
    label = t("prog.searching_query", query=query) if query else t("prog.searching_author", authors=", ".join(authors or []))
    with TerminalProgress(label) as progress:
        data = api.search_papers(
            **params, output=effective_output.value,
            on_progress=progress.update if progress.enabled else None,
        )
    heading = f"Search: {query}" if query else f"Author: {', '.join(authors or [])}"
    _emit_list(
        data,
        format,
        heading=heading,
        show_abstract=abstract or output == Output.full,
    )
    if format == Format.text:
        from .interactive import show_search_guidance

        show_search_guidance(data, params)
        if explain and data.get("results"):
            from .ranking import matched_title_terms

            ordering = {
                "balanced": t("cli.explain_order_balanced"),
                "recent": t("cli.explain_order_recent"),
                "citations": t("cli.explain_order_citations"),
                "relevance": t("cli.explain_order_relevance"),
            }
            _echo(t("cli.sort_explain", sort=data["sort"], desc=ordering.get(data["sort"], data["sort"])))
            for note in data.get("ranking_notes") or []:
                _echo(t("cli.explain_note", note=note), fg=typer.colors.YELLOW)
            for index, hit in enumerate(data["results"], 1):
                terms = matched_title_terms(query or "", hit["paper"]["title"])
                ranks = ", ".join(f"{key} #{rank}" for key, rank in hit["source_ranks"].items())
                bd = hit.get("score_breakdown") or {}
                parts = [
                    f"Tier: {bd.get('topic_tier', '-')}",
                    f"T={bd.get('topic_score', '-')}",
                    f"R={bd.get('consensus_score', '-')}",
                ]
                if data["sort"] == "balanced" and "citation_score" in bd:
                    c_desc = f"C={bd['citation_score']} ({bd.get('citation_basis', 'unknown')})"
                    if bd.get("new_paper_shrunk"):
                        c_desc += " [new-paper-protected]"
                    j_desc = f"J={bd['journal_score']} ({bd.get('journal_basis', 'unknown')})"
                    if bd.get("journal_preference_applied"):
                        j_desc += " [+venue-pref]"
                    f_desc = f"F={bd['freshness_score']}"
                    parts.extend([c_desc, j_desc, f_desc])
                if bd.get("reranked_by"):
                    parts.append(f"reranked={bd['reranked_by']}")
                if bd.get("semantic_source"):
                    parts.append(f"semantic={bd['semantic_source']}")
                if bd.get("metadata_insufficient"):
                    parts.append("metadata_insufficient")
                _echo(
                    t(
                        "cli.explain_line",
                        index=index,
                        terms=", ".join(terms) or t("cli.explain_none"),
                        ranks=ranks or t("cli.explain_unavailable"),
                        kw=hit["keyword_score"],
                        bm25=hit["bm25_score"],
                    )
                )
                _echo(t("cli.explain_signals", signals=" | ".join(parts)), fg=typer.colors.BRIGHT_BLACK)


@app.command(
    "get",
    epilog=(
        "[bold cyan]Examples[/bold cyan]\n"
        "  rlib get 10.1038/s41586-024-01234-5 arxiv:2401.12345 pmid:12345678\n"
        "  rlib get 10.1093/bioinformatics/btr275 -f bibtex\n"
        "  rlib get W2123456789 --output compact -f json"
    ),
)
def get_papers(
    identifiers: list[str] = typer.Argument(
        ..., help="1-15 identifiers: DOI, PMID (pmid:... or digits), OpenAlex (W...), or arXiv ID (2401.12345 / arxiv:...)."
    ),
    output: Output = typer.Option(Output.full, help="Payload detail: full (with abstracts) or compact."),
    format: Format = typer.Option(Format.text, "--format", "-f", help="Output format: text, markdown, bibtex, or json."),
) -> None:
    """Fetch verified metadata and available abstracts for 1-15 identifiers."""
    with TerminalProgress(t("prog.fetching_ids", count=len(identifiers))) as progress:
        data = api.get_papers(
            identifiers,
            output=output.value,
            on_progress=progress.update if progress.enabled else None,
        )
    if _show_json_or_error(data, format):
        return
    items = data.get("results", [])
    if format == Format.markdown:
        typer.echo(format_markdown(items, heading="Paper Details", include_abstract=output == Output.full))
        return
    if format == Format.bibtex:
        typer.echo(format_bibtex(items))
        return
    for number, item in enumerate(items, 1):
        _paper(item["record"], number, sources=item.get("sources"), abstract=output == Output.full)
    _render_get_warnings(data)


@app.command(
    "related",
    epilog=(
        "[bold cyan]Examples[/bold cyan]\n"
        "  rlib related 10.1038/s41586-021-03819-2 -d citations --sort recent --from-year 2025 -n 20\n"
        "  rlib related arxiv:2401.12345 -d references --sort citations -f markdown\n"
        "  rlib related pmid:21551138 -n 10"
    ),
)
def related_papers(
    identifier: str = typer.Argument(..., help="Target paper ID: DOI, OpenAlex ID (W...), PMID, or arXiv ID."),
    direction: RelatedDirection = typer.Option(
        RelatedDirection.both, "--direction", "-d",
        help="Citation direction: both, references (outgoing), or citations (incoming).",
    ),
    sort: RelatedSort = typer.Option(
        RelatedSort.citations,
        help="Ordering: citations (most cited first) or recent (newest first).",
    ),
    limit: int = typer.Option(10, "--limit", "-n", help="Max results per direction list (clamped to 1-100)."),
    from_year: int | None = typer.Option(None, help="Only include related papers published from this year onward."),
    output: Output = typer.Option(Output.compact, help="Payload detail: compact or full."),
    abstract: bool = typer.Option(False, "--abstract", help="Print abstracts in text/markdown output (implies --output full)."),
    format: Format = typer.Option(Format.text, "--format", "-f", help="Output format: text, markdown, bibtex, or json."),
) -> None:
    """Find outgoing references and/or incoming citing papers via OpenAlex."""
    effective_output = Output.full if (abstract or format == Format.bibtex) else output
    with TerminalProgress(t("prog.fetching_related", identifier=identifier)) as progress:
        data = api.get_related_papers(
            identifier,
            direction=direction.value,
            sort=sort.value,
            limit=limit,
            from_year=from_year,
            output=effective_output.value,
            on_progress=progress.update if progress.enabled else None,
        )
    if _show_json_or_error(data, format):
        return
    if format in {Format.markdown, Format.bibtex}:
        combined = []
        for relation in ("references", "citations"):
            branch = data.get(relation)
            if branch:
                combined.extend(branch.get("results", []))
        if format == Format.markdown:
            typer.echo(format_markdown(combined, heading=f"Related: {data['identifier']}", include_abstract=abstract or output == Output.full))
        else:
            typer.echo(format_bibtex(combined))
        return

    status = data["status"]
    _echo(
        f"ID: {data['identifier']} | status={status} | sort={data['sort']} | failures={len(data['failures'])}",
        fg=(
            typer.colors.RED if status in {"error", "invalid"}
            else typer.colors.GREEN if status == "ok"
            else typer.colors.YELLOW
        ),
    )
    if data.get("paper"):
        _echo(t("cli.target_paper", title=data["paper"].get("title")), fg=typer.colors.CYAN, bold=True)
        typer.echo()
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
        for number, paper in enumerate(branch["results"], 1):
            _paper(paper, number, abstract=abstract or output == Output.full)
    for source, message in data["failures"].items():
        _echo(t("common.warning_source", source=source, message=message), fg=typer.colors.YELLOW, indent="  ")


@track_app.command(
    "venues",
    epilog=(
        "[bold cyan]Examples[/bold cyan]\n"
        '  rlib track venues -v "Nature,Science,Bioinformatics" --days 7\n'
        '  rlib track venues -v "Nature Methods" -v "Cell Genomics" -q "protein design" --from-date 2026-12-01\n'
        "  rlib track venues -v 1367-4811 --days 14 -n 30 -f markdown"
    ),
)
def track_venues_cmd(
    venue: list[str] | None = typer.Option(
        None, "--venue", "-v",
        help="Journal name(s), slug(s), alias(es), or ISSN(s) (repeatable/CSV; unknown names resolved via OpenAlex).",
    ),
    query: str | None = typer.Option(None, "--query", "-q", help="Optional keyword filter applied to tracked journals."),
    scope: SearchScope = typer.Option(
        SearchScope.title_abstract, "--scope",
        help="Search field scope for --query: title_abstract (default), title_abstract_keywords, title, all, or semantic.",
    ),
    days: int = typer.Option(7, help="Lookback window in days (ignored when both --from-date and --to-date are set)."),
    from_date: str | None = typer.Option(None, help="Explicit window start date (YYYY-MM-DD)."),
    to_date: str | None = typer.Option(None, help="Explicit window end date (YYYY-MM-DD)."),
    all_types: bool = typer.Option(False, "--all-types", help="Include editorials, corrections, and news (default: research articles only)."),
    limit: int = typer.Option(20, "--limit", "-n", help="Max results to display (clamped to 1-100)."),
    output: Output = typer.Option(Output.compact, help="Payload detail: compact or full."),
    abstract: bool = typer.Option(False, "--abstract", help="Print abstracts in text/markdown output (implies --output full)."),
    format: Format = typer.Option(Format.text, "--format", "-f", help="Output format: text, markdown, bibtex, or json."),
) -> None:
    """Track recent papers from any journal names, configured shortcuts, or raw ISSNs."""
    effective_output = Output.full if (abstract or format == Format.bibtex) else output
    with TerminalProgress(t("prog.tracking_venues")) as progress:
        data = api.track_venues(
            days=days,
            venues=_split_csv(venue),
            query=query,
            scope=scope.value,
            from_date=from_date,
            to_date=to_date,
            article_types="all" if all_types else "articles",
            limit=limit,
            output=effective_output.value,
            on_progress=progress.update if progress.enabled else None,
        )
    _emit_list(
        data,
        format,
        heading=f"Tracked Venues ({data.get('window_start', '')}..{data.get('window_end', '')})",
        summary_prefix=f"venues {data.get('window_start', '')}..{data.get('window_end', '')} | ",
        show_abstract=abstract or output == Output.full,
    )


@track_app.command(
    "preprints",
    epilog=(
        "[bold cyan]Examples[/bold cyan]\n"
        '  rlib track preprints -q "small ORF" -s arxiv,biorxiv --days 7\n'
        "  rlib track preprints -c cs.LG,cs.AI -s arxiv --days 3 -n 25\n"
        "  rlib track preprints -s biorxiv -c bioinformatics --from-date 2026-12-01"
    ),
)
def track_preprints_cmd(
    query: str | None = typer.Option(None, "--query", "-q", help="Optional keyword or Boolean query."),
    scope: SearchScope = typer.Option(
        SearchScope.title_abstract, "--scope",
        help="Search field scope for --query: title_abstract (default), title_abstract_keywords, title, all, or semantic.",
    ),
    sources: list[str] | None = typer.Option(
        None, "--sources", "-s",
        help="Preprint servers: arxiv, biorxiv, medrxiv (repeatable or comma-separated; default: all three).",
    ),
    category: list[str] | None = typer.Option(
        None, "--category", "-c",
        help="arXiv category (e.g. cs.LG, q-bio.QM) or bioRxiv category (e.g. bioinformatics); repeatable/CSV.",
    ),
    days: int = typer.Option(7, help="Lookback window in days."),
    from_date: str | None = typer.Option(None, help="Explicit window start date (YYYY-MM-DD)."),
    to_date: str | None = typer.Option(None, help="Explicit window end date (YYYY-MM-DD)."),
    limit: int = typer.Option(20, "--limit", "-n", help="Max results to display (clamped to 1-100)."),
    output: Output = typer.Option(Output.compact, help="Payload detail: compact or full."),
    abstract: bool = typer.Option(False, "--abstract", help="Print abstracts in text/markdown output (implies --output full)."),
    format: Format = typer.Option(Format.text, "--format", "-f", help="Output format: text, markdown, bibtex, or json."),
) -> None:
    """Track recent preprints from arXiv, bioRxiv, and medRxiv."""
    effective_output = Output.full if (abstract or format == Format.bibtex) else output
    with TerminalProgress(t("prog.tracking_preprints")) as progress:
        data = api.track_preprints(
            days=days,
            query=query,
            scope=scope.value,
            sources=_split_csv(sources),
            categories=_split_csv(category),
            from_date=from_date,
            to_date=to_date,
            limit=limit,
            output=effective_output.value,
            on_progress=progress.update if progress.enabled else None,
        )
    _emit_list(
        data,
        format,
        heading=f"Tracked Preprints ({data.get('window_start', '')}..{data.get('window_end', '')})",
        summary_prefix=f"preprints {data.get('window_start', '')}..{data.get('window_end', '')} | ",
        show_abstract=abstract or output == Output.full,
    )


def _run_watchlist(
    name: str,
    venues: list[str] | None,
    scope: SearchScope | None,
    days: int | None,
    from_date: str | None,
    to_date: str | None,
    limit: int | None,
    output: Output,
    abstract: bool,
    fmt: Format,
    preview: bool,
) -> None:
    if preview:
        from .config import load_settings
        from .tracking import preview_watchlist

        if fmt not in (Format.json, Format.text):
            raise typer.BadParameter("--preview supports text or json")
        try:
            plan = preview_watchlist(
                load_settings(), name, venues=venues, scope=scope.value if scope else None,
                days=days, from_date=from_date, to_date=to_date, limit=limit,
            )
        except ValueError as exc:
            typer.echo(f"Invalid watchlist: {exc}", err=True)
            raise typer.Exit(2) from exc
        if fmt == Format.json:
            typer.echo(json.dumps(plan, ensure_ascii=False))
        else:
            typer.echo(f"{plan['watchlist']} ({plan['config']})")
            typer.echo(f"Window: {plan['window_start']}..{plan['window_end']} | Limit: {plan['limit']}")
            typer.echo(f"Query ({plan['scope']}): {plan['query'] or '(none)'}")
            if plan["venues"]:
                typer.echo(f"Journals via OpenAlex with Crossref {plan['crossref_mode']}:")
                for journal in plan["venues"].values():
                    typer.echo(f"  {journal['name']} ({', '.join(journal['issns'])})")
            if plan["preprint_sources"]:
                typer.echo(f"Preprints: {', '.join(plan['preprint_sources'])}")
                if plan["categories"]:
                    typer.echo(f"Categories: {', '.join(plan['categories'])}")
        return
    effective_output = Output.full if (abstract or fmt == Format.bibtex) else output
    with TerminalProgress(t("prog.running_watchlist", name=name)) as progress:
        data = api.track_watchlist(
            name,
            venues=venues,
            scope=scope.value if scope is not None else None,
            days=days,
            from_date=from_date,
            to_date=to_date,
            limit=limit,
            output=effective_output.value,
            on_progress=progress.update if progress.enabled else None,
        )
    _emit_list(
        data,
        fmt,
        heading=f"Watchlist: {name} ({data.get('window_start', '')}..{data.get('window_end', '')})",
        summary_prefix=f"watchlist={name} {data.get('window_start', '')}..{data.get('window_end', '')} | ",
        show_abstract=abstract or output == Output.full,
    )


@track_app.command(
    "watchlist",
    epilog=(
        "[bold cyan]Examples[/bold cyan]\n"
        "  rlib track watchlist ai-agents\n"
        '  rlib track watchlist computational-biology --scope title_abstract_keywords --days 14\n'
        '  rlib track watchlist general-science -v "Nature,Science,Bioinformatics"'
    ),
)
def track_watchlist_cmd(
    name: str = typer.Argument(..., help="Watchlist slug from watchlists.yml (run `rlib watchlists` to list)."),
    venue: list[str] | None = typer.Option(
        None, "--venue", "-v",
        help="Override the watchlist's journals with custom journal name(s)/ISSN(s) (repeatable/CSV).",
    ),
    scope: SearchScope | None = typer.Option(
        None, "--scope",
        help="Override search scope: title_abstract (default), title_abstract_keywords, title, all, or semantic.",
    ),
    days: int | None = typer.Option(None, help="Override watchlist lookback window in days."),
    from_date: str | None = typer.Option(None, help="Explicit window start date (YYYY-MM-DD)."),
    to_date: str | None = typer.Option(None, help="Explicit window end date (YYYY-MM-DD)."),
    limit: int | None = typer.Option(None, "--limit", "-n", help="Override max results (clamped to 1-100)."),
    preview: bool = typer.Option(False, "--preview", help="Validate and preview a preset offline."),
    output: Output = typer.Option(Output.compact, help="Payload detail: compact or full."),
    abstract: bool = typer.Option(False, "--abstract", help="Print abstracts in text/markdown output (implies --output full)."),
    format: Format = typer.Option(Format.text, "--format", "-f", help="Output format: text, markdown, bibtex, or json."),
) -> None:
    """Run a configured watchlist preset (optionally overriding its journal list or scope)."""
    _run_watchlist(name, _split_csv(venue), scope, days, from_date, to_date, limit, output, abstract, format, preview)


@app.command(
    "watch",
    epilog=(
        "[bold cyan]Examples[/bold cyan]\n"
        '  rlib watch -v "Nature,Bioinformatics,Cell Genomics" --days 7\n'
        '  rlib watch -v "Nature Methods" -v "Genome Biology" -q "protein" --scope title\n'
        '  rlib watch -v "Nature,Science" -q "CRISPR" --days 7 --save my-crispr\n'
        "  rlib watch ai-agents --days 7\n"
        '  rlib watch computational-biology --scope all -f markdown'
    ),
)
def watch_cmd(
    name: str | None = typer.Argument(
        None,
        help="Optional watchlist slug from watchlists.yml (omit when passing custom journals via -v/--venue).",
    ),
    venue: list[str] | None = typer.Option(
        None, "--venue", "-v",
        help="Custom journal name(s), slug(s), or ISSN(s) to watch (repeatable/CSV; overrides preset journals if NAME is given).",
    ),
    query: str | None = typer.Option(
        None, "--query", "-q",
        help="Optional keyword filter when watching custom journals without a watchlist name.",
    ),
    scope: SearchScope | None = typer.Option(
        None, "--scope",
        help="Search field scope: title_abstract (default), title_abstract_keywords, title, all, or semantic.",
    ),
    days: int | None = typer.Option(None, help="Lookback window in days (default: preset days or 7)."),
    from_date: str | None = typer.Option(None, help="Explicit window start date (YYYY-MM-DD)."),
    to_date: str | None = typer.Option(None, help="Explicit window end date (YYYY-MM-DD)."),
    all_types: bool = typer.Option(False, "--all-types", help="Include editorials/corrections when watching custom journals."),
    limit: int | None = typer.Option(None, "--limit", "-n", help="Max results (clamped to 1-100; default: preset limit or 20)."),
    save: str | None = typer.Option(None, "--save", help="Save this custom journal watch as a reusable watchlist slug."),
    overwrite: bool = typer.Option(False, "--overwrite", help="Allow overwriting an existing watchlist when using --save."),
    preview: bool = typer.Option(False, "--preview", help="Validate and preview a preset offline."),
    output: Output = typer.Option(Output.compact, help="Payload detail: compact or full."),
    abstract: bool = typer.Option(False, "--abstract", help="Print abstracts in text/markdown output (implies --output full)."),
    format: Format = typer.Option(Format.text, "--format", "-f", help="Output format: text, markdown, bibtex, or json."),
) -> None:
    """Watch custom journal names (-v/--venue) or run a watchlists.yml preset."""
    venue_list = _split_csv(venue)
    if name:
        if save:
            raise typer.BadParameter("--save cannot be combined with an existing watchlist NAME")
        _run_watchlist(name, venue_list, scope, days, from_date, to_date, limit, output, abstract, format, preview)
        return
    if preview:
        raise typer.BadParameter("--preview requires a watchlist name")
    if not venue_list:
        raise typer.BadParameter("provide a watchlist NAME (see `rlib watchlists`) or custom journals via --venue / -v")
    if save:
        saved = _save_watchlist_with_confirm(
            save,
            venues=venue_list,
            query=query,
            scope=scope.value if scope is not None else None,
            days=days if days is not None else 7,
            limit=limit,
            overwrite=overwrite,
            emit_json=False,
        )
        if format != Format.json:
            _echo(
                f"Saved watchlist '{saved['slug']}' ({saved['action']}) -> {saved['path']}",
                fg=typer.colors.GREEN,
            )
    effective_output = Output.full if (abstract or format == Format.bibtex) else output
    with TerminalProgress(t("prog.tracking_venues")) as progress:
        data = api.track_venues(
            days=days if days is not None else 7,
            venues=venue_list,
            query=query,
            scope=scope.value if scope is not None else None,
            from_date=from_date,
            to_date=to_date,
            article_types="all" if all_types else "articles",
            limit=limit if limit is not None else 20,
            output=effective_output.value,
            on_progress=progress.update if progress.enabled else None,
        )
    _emit_list(
        data,
        format,
        heading=f"Watched Journals ({data.get('window_start', '')}..{data.get('window_end', '')})",
        summary_prefix=f"venues {data.get('window_start', '')}..{data.get('window_end', '')} | ",
        show_abstract=abstract or output == Output.full,
    )


@app.command("venues")
def list_venues_cmd(
    format: SimpleFormat = typer.Option(SimpleFormat.text, "--format", "-f", help="Output format: text or json."),
) -> None:
    """List built-in journal shortcuts and verified ISSNs from venues.yml."""
    data = api.list_config("venues")
    if _show_json_or_error(data, format):
        return
    for slug, venue in data["venues"].items():
        _echo(f"{slug} | {venue['name']}", fg=typer.colors.CYAN, bold=True)
        aliases = venue.get("aliases") or []
        suffix = f" | aliases: {', '.join(aliases)}" if aliases else ""
        _echo(f"ISSN: {', '.join(venue['issns'])}{suffix}", indent="   ")


def _print_watchlist_item(slug: str, wl: dict[str, Any]) -> None:
    _echo(f"{slug} | {wl['name']}", fg=typer.colors.CYAN, bold=True)
    if wl.get("description"):
        _echo(wl["description"], indent="   ")
    parts = [f"days={wl.get('days', 7)}"]
    if wl.get("limit"):
        parts.append(f"limit={wl['limit']}")
    if wl.get("scope"):
        parts.append(f"scope={wl['scope']}")
    if wl.get("venues"):
        parts.append(f"venues={', '.join(wl['venues'])}")
    if wl.get("preprint_sources"):
        parts.append(f"preprints={','.join(wl['preprint_sources'])}")
    if wl.get("categories"):
        parts.append(f"categories={','.join(wl['categories'])}")
    _echo(" | ".join(parts), indent="   ")
    if wl.get("query"):
        _echo(f"query: {wl['query']}", fg=typer.colors.BRIGHT_BLACK, indent="   ")


def _save_watchlist_with_confirm(
    slug: str,
    *,
    name: str | None = None,
    description: str | None = None,
    query: str | None = None,
    scope: str | None = None,
    venues: list[str] | None = None,
    preprint_sources: list[str] | None = None,
    categories: list[str] | None = None,
    days: int | None = None,
    limit: int | None = None,
    overwrite: bool = False,
    emit_json: bool = False,
) -> dict[str, Any]:
    res = api.manage_watchlist(
        "save",
        slug,
        name=name,
        description=description,
        query=query,
        scope=scope,  # type: ignore[arg-type]
        venues=venues,
        preprint_sources=preprint_sources,
        categories=categories,
        days=days,
        limit=limit,
        overwrite=overwrite,
    )
    if res.get("status") == "conflict":
        if not emit_json and _is_interactive_tty():
            existing = res.get("existing") or {}
            _echo(f"Watchlist '{res['slug']}' already exists in {res['path']}:", fg=typer.colors.YELLOW)
            _print_watchlist_item(res["slug"], existing)
            if typer.confirm(f"Overwrite existing watchlist '{res['slug']}'?", default=False):
                res = api.manage_watchlist(
                    "save",
                    slug,
                    name=name,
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
            else:
                _echo("Cancelled.", fg=typer.colors.YELLOW)
                raise typer.Exit(1)
        else:
            if emit_json:
                typer.echo(json.dumps(res, ensure_ascii=False, indent=2))
            else:
                typer.echo(
                    f"Error: watchlist '{res['slug']}' already exists in {res['path']}. Pass --overwrite to replace it.",
                    err=True,
                )
            raise typer.Exit(1)
    if res.get("status") != "ok":
        if emit_json:
            typer.echo(json.dumps(res, ensure_ascii=False, indent=2))
        else:
            typer.echo(f"Error: {res.get('error', 'could not save watchlist')}", err=True)
        raise typer.Exit(1)
    return res


@watchlists_app.callback(invoke_without_command=True)
def watchlists_callback(
    ctx: typer.Context,
    format: SimpleFormat = typer.Option(SimpleFormat.text, "--format", "-f", help="Output format: text or json."),
) -> None:
    """List configured tracking watchlists from watchlists.yml (or use add/show/remove/path)."""
    if ctx.invoked_subcommand is not None:
        return
    data = api.list_config("watchlists")
    if _show_json_or_error(data, format):
        return
    for slug, wl in data["watchlists"].items():
        _print_watchlist_item(slug, wl)


@watchlists_app.command("add")
def watchlists_add_cmd(
    slug: str | None = typer.Argument(None, help="Watchlist slug (e.g. protein-design). Omit in a TTY for interactive wizard."),
    name: str | None = typer.Option(None, "--name", help="Human-readable display name (defaults to title-cased slug)."),
    description: str | None = typer.Option(None, "--description", help="Optional short description."),
    venue: list[str] | None = typer.Option(None, "--venue", "-v", help="Journal name(s), slug(s), or ISSN(s) (repeatable/CSV)."),
    query: str | None = typer.Option(None, "--query", "-q", help="Optional Boolean keyword query."),
    scope: SearchScope | None = typer.Option(None, "--scope", help="Optional search scope for query."),
    preprints: list[str] | None = typer.Option(None, "--preprints", "-s", help="Preprint source(s): arxiv, biorxiv, medrxiv (repeatable/CSV)."),
    categories: list[str] | None = typer.Option(None, "--categories", "-c", help="Preprint category filter(s) (repeatable/CSV)."),
    days: int | None = typer.Option(None, "--days", help="Default lookback window in days (default: 7)."),
    limit: int | None = typer.Option(None, "--limit", "-n", help="Default max results (1-100)."),
    overwrite: bool = typer.Option(False, "--overwrite", help="Replace an existing watchlist without prompting."),
    interactive: bool = typer.Option(False, "--interactive", "-i", help="Launch the guided interactive watchlist wizard."),
    format: SimpleFormat = typer.Option(SimpleFormat.text, "--format", "-f", help="Output format: text or json."),
) -> None:
    """Create or update a watchlist in ~/.config/researchlib/watchlists.yml."""
    venue_list = _split_csv(venue)
    preprint_list = _split_csv(preprints)
    category_list = _split_csv(categories)
    has_content_flags = any([venue_list, query, preprint_list, category_list])

    if interactive or (slug is None and not has_content_flags):
        if not _is_interactive_tty():
            raise typer.BadParameter(
                "provide a SLUG and at least one of --venue, --preprints, --categories, or --query (or run in a TTY for the wizard)"
            )
        from .interactive import run_watchlist_wizard

        run_watchlist_wizard(initial_slug=slug)
        return

    if not slug:
        raise typer.BadParameter("provide a watchlist SLUG (e.g. `rlib watchlists add protein-design -v Nature`)")

    res = _save_watchlist_with_confirm(
        slug,
        name=name,
        description=description,
        query=query,
        scope=scope.value if scope is not None else None,
        venues=venue_list,
        preprint_sources=preprint_list,
        categories=category_list,
        days=days,
        limit=limit,
        overwrite=overwrite,
        emit_json=(format == SimpleFormat.json),
    )
    if format == SimpleFormat.json:
        typer.echo(json.dumps(res, ensure_ascii=False, indent=2))
        return
    _echo(f"Watchlist '{res['slug']}' {res['action']} -> {res['path']}", fg=typer.colors.GREEN, bold=True)
    _print_watchlist_item(res["slug"], res["watchlist"])
    vr = res.get("venue_resolution") or {}
    if vr.get("dynamic_openalex"):
        _echo(
            f"Note: resolved dynamically via OpenAlex at runtime: {', '.join(vr['dynamic_openalex'])}",
            fg=typer.colors.BRIGHT_BLACK,
        )
    _echo(f"Run: rlib watch {res['slug']}", fg=typer.colors.CYAN)


@watchlists_app.command("show")
def watchlists_show_cmd(
    slug: str = typer.Argument(..., help="Watchlist slug to inspect."),
    format: SimpleFormat = typer.Option(SimpleFormat.text, "--format", "-f", help="Output format: text or json."),
) -> None:
    """Show details of a single configured watchlist."""
    from .config import load_settings

    settings = load_settings()
    data = api.list_config("watchlists")
    watchlists = data.get("watchlists") or {}
    key = slug.strip()
    if key not in watchlists:
        err = {
            "status": "not_found",
            "slug": key,
            "path": str(settings.tracking.watchlists_file),
            "error": f"unknown watchlist '{key}'; available: {', '.join(sorted(watchlists)) or '(none)'}",
        }
        if format == SimpleFormat.json:
            typer.echo(json.dumps(err, ensure_ascii=False, indent=2))
        else:
            typer.echo(f"Error: {err['error']}", err=True)
        raise typer.Exit(1)
    payload = {
        "status": "ok",
        "slug": key,
        "path": str(settings.tracking.watchlists_file),
        "watchlist": watchlists[key],
    }
    if format == SimpleFormat.json:
        typer.echo(json.dumps(payload, ensure_ascii=False, indent=2))
        return
    _print_watchlist_item(key, watchlists[key])
    _echo(f"config: {payload['path']}", fg=typer.colors.BRIGHT_BLACK, indent="   ")


@watchlists_app.command("remove")
def watchlists_remove_cmd(
    slug: str = typer.Argument(..., help="Watchlist slug to delete."),
    yes: bool = typer.Option(False, "--yes", "-y", help="Skip confirmation prompt."),
    format: SimpleFormat = typer.Option(SimpleFormat.text, "--format", "-f", help="Output format: text or json."),
) -> None:
    """Delete a watchlist from ~/.config/researchlib/watchlists.yml."""
    if not yes and format != SimpleFormat.json and _is_interactive_tty():
        if not typer.confirm(f"Delete watchlist '{slug}'?", default=False):
            _echo("Cancelled.", fg=typer.colors.YELLOW)
            raise typer.Exit(1)
    res = api.manage_watchlist("delete", slug)
    if format == SimpleFormat.json:
        typer.echo(json.dumps(res, ensure_ascii=False, indent=2))
        if res.get("status") != "ok":
            raise typer.Exit(1)
        return
    if res.get("status") != "ok":
        typer.echo(f"Error: {res.get('error', 'could not delete watchlist')}", err=True)
        raise typer.Exit(1)
    _echo(f"Deleted watchlist '{res['slug']}' from {res['path']}", fg=typer.colors.GREEN)


@watchlists_app.command("path")
def watchlists_path_cmd(
    format: SimpleFormat = typer.Option(SimpleFormat.text, "--format", "-f", help="Output format: text or json."),
) -> None:
    """Show active and writable watchlists.yml file paths."""
    from .config import load_settings, writable_watchlists_path

    settings = load_settings()
    payload = {
        "active": str(settings.tracking.watchlists_file),
        "writable": str(writable_watchlists_path(settings)),
    }
    if format == SimpleFormat.json:
        typer.echo(json.dumps(payload, ensure_ascii=False, indent=2))
        return
    _echo(f"active:   {payload['active']}")
    _echo(f"writable: {payload['writable']}")


@app.command("setup")
def setup_cmd(
    openalex_key: str | None = typer.Option(
        None, "--openalex-key", help="Set OPENALEX_API_KEY (free at https://openalex.org/settings/api)."
    ),
    email: str | None = typer.Option(
        None, "--email", help="Set CONTACT_EMAIL (enters Crossref Polite Pool and identifies API requests)."
    ),
    ncbi_key: str | None = typer.Option(
        None, "--ncbi-key", help="Set NCBI_API_KEY (free at https://account.ncbi.nlm.nih.gov/settings/)."
    ),
    clear: list[str] | None = typer.Option(
        None, "--clear", help="Remove an existing key (OPENALEX_API_KEY, CONTACT_EMAIL, or NCBI_API_KEY)."
    ),
    show: bool = typer.Option(
        False, "--show", help="Show current key status (set/unset) and env file path without prompting."
    ),
) -> None:
    """Configure free API keys and contact email in ~/.config/researchlib/.env (shared by CLI and MCP)."""
    load_dotenv()
    env_path = user_env_path()
    file_vals = read_env_file(env_path)
    valid_keys = {spec["key"] for spec in ENV_KEY_SPECS}

    if show:
        state_str = t("setup.cli_exists") if env_path.exists() else t("setup.cli_not_created")
        _echo(t("setup.cli_env_file", path=env_path, state=state_str), fg=typer.colors.CYAN)
        for spec in ENV_KEY_SPECS:
            key = spec["key"]
            is_set = key in file_vals or bool(os.getenv(key))
            status_label = t("common.set") if is_set else t("common.unset")
            color = typer.colors.GREEN if is_set else typer.colors.YELLOW
            _echo(f"{key}: {status_label} — {spec['benefit']}", fg=color, indent="  ")
            if not is_set and spec["url"]:
                _echo(t("setup.cli_get_free_key", url=spec["url"]), fg=typer.colors.BRIGHT_BLACK, indent="    ")
        return

    updates: dict[str, str | None] = {}
    if openalex_key is not None:
        updates["OPENALEX_API_KEY"] = openalex_key.strip() or None
    if email is not None:
        updates["CONTACT_EMAIL"] = email.strip() or None
    if ncbi_key is not None:
        updates["NCBI_API_KEY"] = ncbi_key.strip() or None
    for raw_clear in _split_csv(clear) or []:
        key = raw_clear.strip().upper()
        if key not in valid_keys:
            raise typer.BadParameter(f"unsupported key {raw_clear!r}; expected one of: {', '.join(sorted(valid_keys))}")
        updates[key] = None

    if not updates:
        _echo(t("setup.cli_title"), fg=typer.colors.CYAN, bold=True)
        _echo(
            t("setup.cli_desc", path=env_path),
            fg=typer.colors.BRIGHT_BLACK,
        )
        _echo(t("setup.cli_hint"), fg=typer.colors.BRIGHT_BLACK)
        typer.echo()
        for spec in ENV_KEY_SPECS:
            key = spec["key"]
            is_set = bool(file_vals.get(key) or os.getenv(key))
            status = t("common.set") if is_set else t("common.unset")
            _echo(f"{spec['label']} ({key}) [{status}]", fg=typer.colors.CYAN, bold=True)
            _echo(spec["benefit"], indent="  ")
            if spec["url"]:
                _echo(t("setup.cli_free_key", url=spec["url"]), fg=typer.colors.BRIGHT_BLACK, indent="  ")
            prompt_label = f"  {t('setup.key_prompt', key=key).rstrip(':')}"
            raw = typer.prompt(
                prompt_label,
                default="",
                show_default=False,
                hide_input=(key != "CONTACT_EMAIL"),
            ).strip()
            if raw == "-":
                updates[key] = None
            elif raw:
                updates[key] = raw
            typer.echo()

    if not updates:
        _echo(t("common.no_changes"), fg=typer.colors.BRIGHT_BLACK)
        return

    saved_path = save_env_values(updates, env_path)
    _echo(t("setup.cli_saved", path=saved_path), fg=typer.colors.GREEN)
    summary = ", ".join(
        f"{spec['key']}={'set' if os.getenv(spec['key']) else 'unset'}"
        for spec in ENV_KEY_SPECS
    )
    _echo(f"env: {summary}", indent="  ")
    _echo(
        t("setup.cli_next"),
        fg=typer.colors.BRIGHT_BLACK,
        indent="  ",
    )
    _echo(t("setup.cli_restart"), fg=typer.colors.BRIGHT_BLACK, indent="  ")


@mcp_app.command("serve")
def mcp_serve_cmd() -> None:
    """Run the ResearchLib MCP server over stdio (equivalent to `rlib-mcp`)."""
    from .mcp_server import main as mcp_main

    mcp_main()


@mcp_app.command("status")
def mcp_status_cmd(
    format: SimpleFormat = typer.Option(SimpleFormat.text, "--format", "-f"),
) -> None:
    """Show MCP configuration status across supported AI clients."""
    cmd = mcp_clients.resolve_mcp_command()
    rows = [mcp_clients.inspect_client_status(spec.id) for spec in mcp_clients.CLIENT_SPECS]
    payload = {"command": cmd, "clients": rows}
    if format == SimpleFormat.json:
        typer.echo(json.dumps(payload, indent=2, ensure_ascii=False))
        return
    _echo(f"MCP server binary: {cmd}", fg=typer.colors.CYAN)
    for row in rows:
        status = row["status"]
        color = (
            typer.colors.GREEN
            if status == "configured"
            else (typer.colors.RED if status in {"invalid_path", "error"} else typer.colors.BRIGHT_BLACK)
        )
        detected_tag = "detected" if row["detected"] else "not detected"
        _echo(
            f"{row['client']:15s} ({row['label']}) — {status} [{detected_tag}]",
            fg=color,
            indent="  ",
        )
        _echo(f"config: {row['config_path']}", fg=typer.colors.BRIGHT_BLACK, indent="    ")
        if row.get("command"):
            _echo(f"command: {row['command']}", fg=typer.colors.BRIGHT_BLACK, indent="    ")
        if row.get("error"):
            _echo(f"error: {row['error']}", fg=typer.colors.RED, indent="    ")


@mcp_app.command("config")
def mcp_config_cmd(
    client: str | None = typer.Argument(
        None,
        help="Target client: claude-code, codex, antigravity (agy), cursor, or claude-desktop (omit for all).",
    ),
    command: str | None = typer.Option(None, "--command", help="Override the rlib-mcp command path."),
) -> None:
    """Print copy-pasteable MCP config snippet(s) without modifying any files."""
    cmd = command or mcp_clients.resolve_mcp_command()
    targets = [mcp_clients.get_client_spec(client)] if client else list(mcp_clients.CLIENT_SPECS)
    for idx, spec in enumerate(targets):
        if idx > 0:
            typer.echo()
        cfg_path = mcp_clients.client_config_path(spec.id)
        _echo(f"# {spec.label} ({cfg_path})", fg=typer.colors.CYAN, bold=True)
        typer.echo(mcp_clients.render_client_snippet(spec.id, cmd).rstrip())


@mcp_app.command("prompt")
def mcp_prompt_cmd(
    client: str | None = typer.Argument(
        None,
        help="Optional target client (claude-code, codex, antigravity/agy, cursor, claude-desktop).",
    ),
) -> None:
    """Print a copy-paste prompt so any AI assistant can install and connect ResearchLib for you."""
    try:
        prompt = mcp_clients.render_agent_prompt(client)
    except ValueError as exc:
        raise typer.BadParameter(str(exc)) from exc
    typer.echo(prompt.rstrip())


@mcp_app.command("install")
def mcp_install_cmd(
    client: str | None = typer.Argument(
        None,
        help="Target client: claude-code, codex, antigravity (agy), cursor, or claude-desktop.",
    ),
    all_detected: bool = typer.Option(False, "--all", help="Configure all detected AI clients on this machine."),
    dry_run: bool = typer.Option(False, "--dry-run", help="Preview config changes without writing files."),
    command: str | None = typer.Option(None, "--command", help="Override the rlib-mcp command path."),
) -> None:
    """Register ResearchLib as an MCP server in Claude Code, Codex, Antigravity (agy), Cursor, or Claude Desktop."""
    if client and all_detected:
        raise typer.BadParameter("pass either a specific CLIENT or --all, not both")

    targets: list[str] = []
    if client:
        try:
            targets = [mcp_clients.canonical_client_id(client)]
        except ValueError as exc:
            raise typer.BadParameter(str(exc)) from exc
    elif all_detected:
        targets = [spec.id for spec in mcp_clients.detect_clients()]
        if not targets:
            _echo("No supported AI clients were detected on this machine.", fg=typer.colors.YELLOW)
            _echo(
                "Pass a client name explicitly, e.g. `rlib mcp install claude-code` or `rlib mcp config`.",
                fg=typer.colors.BRIGHT_BLACK,
            )
            return
    else:
        if not (sys.stdin.isatty() and sys.stdout.isatty()):
            raise typer.BadParameter(
                "specify a client (claude-code, codex, antigravity, cursor, claude-desktop) or pass --all"
            )
        import questionary

        detected_ids = {spec.id for spec in mcp_clients.detect_clients()}
        choices = [
            questionary.Choice(
                title=f"{spec.label} ({mcp_clients.client_config_path(spec.id)})"
                + (" [detected]" if spec.id in detected_ids else ""),
                value=spec.id,
                checked=(spec.id in detected_ids),
            )
            for spec in mcp_clients.CLIENT_SPECS
        ]
        selected = questionary.checkbox(
            "Select AI clients to connect to ResearchLib MCP:",
            choices=choices,
        ).ask()
        if not selected:
            _echo("No clients selected.", fg=typer.colors.BRIGHT_BLACK)
            return
        targets = list(selected)

    cmd = command or mcp_clients.resolve_mcp_command()
    for cid in targets:
        try:
            res = mcp_clients.install_client(cid, cmd, dry_run=dry_run)
        except Exception as exc:
            _echo(f"Failed to configure {cid}: {exc}", fg=typer.colors.RED, err=True)
            raise typer.Exit(1) from exc
        prefix = "[dry-run] " if dry_run else ""
        color = typer.colors.CYAN if dry_run else typer.colors.GREEN
        _echo(
            f"{prefix}{res['label']}: {res['action']} -> {res['config_path']}",
            fg=color,
        )
        if dry_run:
            typer.echo(res["snippet"].rstrip())
    if not dry_run:
        _echo(
            "Restart your AI client(s) to load the `researchlib` MCP tools. "
            "API keys from `rlib setup` (~/.config/researchlib/.env) are loaded automatically.",
            fg=typer.colors.BRIGHT_BLACK,
        )


@mcp_app.command("uninstall")
def mcp_uninstall_cmd(
    client: str = typer.Argument(
        ...,
        help="Target client: claude-code, codex, antigravity (agy), cursor, or claude-desktop.",
    ),
    dry_run: bool = typer.Option(False, "--dry-run", help="Preview removal without modifying files."),
) -> None:
    """Remove ResearchLib from an AI client's MCP configuration."""
    try:
        cid = mcp_clients.canonical_client_id(client)
    except ValueError as exc:
        raise typer.BadParameter(str(exc)) from exc
    res = mcp_clients.uninstall_client(cid, dry_run=dry_run)
    prefix = "[dry-run] " if dry_run else ""
    color = typer.colors.YELLOW if res["action"] == "not_configured" else typer.colors.GREEN
    _echo(f"{prefix}{res['label']}: {res['action']} ({res['config_path']})", fg=color)


@app.command("doctor")
def doctor_cmd(
    format: SimpleFormat = typer.Option(SimpleFormat.text, "--format", "-f"),
) -> None:
    """Check resolved configuration, enabled providers, and environment keys."""
    data = api.doctor_info()
    if _show_json_or_error(data, format):
        return
    _echo(
        f"mode={data['mode']} | providers={','.join(data['providers'])} | "
        f"preprints={','.join(data['preprint_sources'])} | "
        f"venues={data['venues']} | watchlists={data['watchlists']}",
        fg=typer.colors.GREEN,
    )
    _echo(f"config: {data['config_path'] or '(defaults)'}", indent="  ")
    _echo(f"venues_file: {data['venues_file']}", indent="  ")
    _echo(f"watchlists_file: {data['watchlists_file']}", indent="  ")
    _echo(f"env_file: {data['env_file']}", indent="  ")
    env_summary = ", ".join(f"{k}={'set' if v else 'unset'}" for k, v in data["env"].items())
    _echo(f"env: {env_summary}", indent="  ")
    mcp_rows = [mcp_clients.inspect_client_status(spec.id) for spec in mcp_clients.CLIENT_SPECS]
    configured_clients = [row["client"] for row in mcp_rows if row["status"] == "configured"]
    if configured_clients:
        _echo(f"mcp clients: {', '.join(configured_clients)}", indent="  ")
    else:
        _echo(t("cfg.mcp_none"), fg=typer.colors.BRIGHT_BLACK, indent="  ")
    missing = [spec for spec in ENV_KEY_SPECS if not data["env"].get(spec["key"])]
    if missing:
        typer.echo()
        _echo(t("cfg.recommended_missing"), fg=typer.colors.YELLOW, bold=True)
        for spec in missing:
            suffix = f" ({spec['url']})" if spec["url"] else ""
            _echo(f"- {spec['key']}: {spec['benefit']}{suffix}", fg=typer.colors.YELLOW, indent="  ")
        _echo("Run `rlib setup` to configure once for both CLI and MCP.", fg=typer.colors.CYAN, indent="  ")


def _ensure_safe_stdio() -> None:
    """Prevent UnicodeEncodeError on legacy Windows codepages (e.g. GBK/CP1252)."""
    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if not callable(reconfigure):
            continue
        encoding = (getattr(stream, "encoding", None) or "").lower()
        if "utf" in encoding:
            continue
        try:
            is_tty = bool(getattr(stream, "isatty", lambda: False)())
            if is_tty:
                reconfigure(errors="replace")
            else:
                reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, OSError, ValueError):
            try:
                reconfigure(errors="replace")
            except (AttributeError, OSError, ValueError):
                pass


def main() -> None:
    _ensure_safe_stdio()
    app()


if __name__ == "__main__":
    main()
