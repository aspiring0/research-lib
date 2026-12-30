"""CLI parity, decoupled from MCP SDK, with mocked services; zero live API calls."""
import json
import sys
from unittest.mock import patch

import pytest
from typer.testing import CliRunner

from researchlib import app as facade
from researchlib import cli
from researchlib.models import (
    Author,
    PaperRecord,
    RealtimeSearchResult,
    RelatedPaperList,
    RelatedPapersResult,
    SearchHit,
    TrackResult,
)

runner = CliRunner()

CASES = [
    (
        "search_papers",
        ["search", "protein language model"],
        dict(
            query="protein language model",
            sources=None,
            scope="title_abstract",
            mode="quick",
            sort=None,
            limit=10,
            from_year=None,
            to_year=None,
            from_date=None,
            to_date=None,
            author=None,
            author_role="any",
            author_match="any",
            venue=None,
            include_preprints=True,
            output="compact",
        ),
    ),
    (
        "search_papers",
        [
            "search", "protein", "-s", "openalex,arxiv", "--scope", "title", "--mode", "deep", "--sort", "recent",
            "--from-year", "2020", "--to-year", "2026", "-a", "Coelho, Luis Pedro", "-a", "Peer Bork",
            "--author-role", "last", "--author-match", "all", "--venue", "nature,bioinformatics",
            "--no-preprints", "-n", "25", "--output", "full",
        ],
        dict(
            query="protein",
            sources=["openalex", "arxiv"],
            scope="title",
            mode="deep",
            sort="recent",
            limit=25,
            from_year=2020,
            to_year=2026,
            from_date=None,
            to_date=None,
            author=["Coelho, Luis Pedro", "Peer Bork"],
            author_role="last",
            author_match="all",
            venue=["nature", "bioinformatics"],
            include_preprints=False,
            output="full",
        ),
    ),
    (
        "search_papers",
        ["search", "-a", "0000-0002-9280-7885", "-n", "5"],
        dict(
            query=None,
            sources=None,
            scope="title_abstract",
            mode="quick",
            sort=None,
            limit=5,
            from_year=None,
            to_year=None,
            from_date=None,
            to_date=None,
            author=["0000-0002-9280-7885"],
            author_role="any",
            author_match="any",
            venue=None,
            include_preprints=True,
            output="compact",
        ),
    ),
    (
        "get_papers",
        ["get", "10.1000/fixture", "pmid:42"],
        dict(identifiers=["10.1000/fixture", "pmid:42"], output="full"),
    ),
    (
        "get_related_papers",
        ["related", "10.1000/fixture", "-d", "citations", "--sort", "recent", "-n", "5", "--from-year", "2024"],
        dict(
            identifier="10.1000/fixture",
            direction="citations",
            sort="recent",
            limit=5,
            from_year=2024,
            output="compact",
        ),
    ),
    (
        "track_venues",
        ["track", "venues", "-v", "Nature,Bioinformatics", "-q", "protein", "--scope", "all", "--days", "14", "-n", "15"],
        dict(
            days=14,
            venues=["Nature", "Bioinformatics"],
            query="protein",
            scope="all",
            from_date=None,
            to_date=None,
            article_types="articles",
            limit=15,
            output="compact",
        ),
    ),
    (
        "track_preprints",
        ["track", "preprints", "-q", "small ORF", "-s", "arxiv,biorxiv", "-c", "q-bio.QM", "--days", "7"],
        dict(
            days=7,
            query="small ORF",
            scope="title_abstract",
            sources=["arxiv", "biorxiv"],
            categories=["q-bio.QM"],
            from_date=None,
            to_date=None,
            limit=20,
            output="compact",
        ),
    ),
    (
        "track_watchlist",
        ["track", "watchlist", "small-orfs", "-v", "Nature,Science", "--scope", "title_abstract_keywords", "--days", "14", "-n", "15"],
        dict(name="small-orfs", venues=["Nature", "Science"], scope="title_abstract_keywords", days=14, from_date=None, to_date=None, limit=15, output="compact"),
    ),
    (
        "track_watchlist",
        ["watch", "small-orfs"],
        dict(name="small-orfs", venues=None, scope=None, days=None, from_date=None, to_date=None, limit=None, output="compact"),
    ),
    (
        "track_venues",
        ["watch", "-v", "Nature,Bioinformatics,Cell Genomics", "-q", "microprotein", "--scope", "title", "--days", "10", "-n", "12"],
        dict(
            days=10,
            venues=["Nature", "Bioinformatics", "Cell Genomics"],
            query="microprotein",
            scope="title",
            from_date=None,
            to_date=None,
            article_types="articles",
            limit=12,
            output="compact",
        ),
    ),
]


@pytest.fixture
def mock_services(monkeypatch):
    monkeypatch.setattr(facade, "_shared_http", lambda: object())
    paper = PaperRecord(
        title="Fixture microprotein paper",
        authors=[Author(name="Alice Smith"), Author(name="Bob Jones")],
        doi="10.1000/fixture",
        year=2025,
        published_date="2025-10-12",
        journal="Bioinformatics",
        url="https://doi.org/10.1000/fixture",
        source="openalex",
        abstract="Observed translation evidence across samples.",
        citation_count=12,
    )
    search = RealtimeSearchResult(
        status="ok",
        query="protein",
        sources=["openalex"],
        sort="relevance",
        returned=1,
        raw_candidates=1,
        unique_candidates=1,
        results=[SearchHit(
            paper=paper,
            sources=["openalex"],
            source_ranks={"openalex": 1},
            score=1.5,
            keyword_score=1,
            bm25_score=0.5,
        )],
    )
    track = TrackResult(
        status="ok",
        source_type="venues",
        window_start="2026-11-01",
        window_end="2026-11-07",
        returned=1,
        raw_candidates=1,
        unique_candidates=1,
        results=[paper],
    )
    related = RelatedPapersResult(
        identifier=paper.doi,
        doi=paper.doi,
        openalex_id="W1",
        status="ok",
        direction="citations",
        sort="recent",
        limit=10,
        paper=paper,
        complete=True,
        references=None,
        citations=RelatedPaperList(total=1, returned=1, complete=True, results=[paper]),
    )
    monkeypatch.setattr(facade.SearchService, "search", lambda *a, **kw: search)
    monkeypatch.setattr(facade.RealtimeTracker, "track_venues", lambda *a, **kw: track)
    monkeypatch.setattr(facade.RealtimeTracker, "track_preprints", lambda *a, **kw: track)
    monkeypatch.setattr(facade.RealtimeTracker, "track_watchlist", lambda *a, **kw: track)
    monkeypatch.setattr(facade.RelatedPapersService, "fetch", lambda *a, **kw: related)
    monkeypatch.setattr(
        facade.DetailsService,
        "fetch",
        lambda *a, **kw: {
            "status": "ok",
            "returned": 1,
            "results": [{
                "requested_id": paper.doi,
                "verified": True,
                "sources": ["openalex"],
                "record": paper.model_dump(mode="json"),
            }],
            "invalid": [],
            "not_found": [],
            "unresolved": [],
            "failures": {},
            "complete": True,
        },
    )


def test_cli_does_not_import_mcp_server():
    assert "researchlib.mcp_server" not in cli.__dict__


@pytest.mark.parametrize("name,args,kwargs", CASES)
def test_json_matches_facade_serialization_and_parameters(mock_services, name, args, kwargs):
    fn = getattr(facade, name)
    expected = fn(**kwargs)
    with patch.object(cli.api, name, wraps=fn) as called:
        result = runner.invoke(cli.app, [*args, "--format", "json"], color=True)
        assert result.exit_code == 0, result.output
        assert json.loads(result.stdout) == expected
        assert "\x1b[" not in result.stdout
        called.assert_called_once()


@pytest.mark.parametrize("name,args,kwargs", CASES)
def test_human_markdown_and_bibtex_outputs(mock_services, name, args, kwargs):
    for fmt in ("text", "markdown", "bibtex"):
        result = runner.invoke(cli.app, [*args, "--format", fmt], color=True)
        assert result.exit_code == 0, (fmt, result.output)
        assert result.stdout.strip()
        assert "\x1b[" not in result.stdout
        if fmt == "bibtex":
            assert "@" in result.stdout and "title =" in result.stdout
        elif fmt == "markdown":
            assert "Fixture microprotein paper" in result.stdout


def test_text_output_displays_author_journal_date_url_and_abstract(mock_services):
    result = runner.invoke(cli.app, ["search", "microprotein", "--abstract"])
    assert result.exit_code == 0
    assert "Alice Smith" in result.stdout
    assert "Bioinformatics" in result.stdout
    assert "2025-10-12" in result.stdout
    assert "https://doi.org/10.1000/fixture" in result.stdout
    assert "Observed translation evidence" in result.stdout


def test_venues_watchlists_and_doctor_commands():
    from researchlib.config import load_settings
    from researchlib.watchlists import load_watchlists

    venues = runner.invoke(cli.app, ["venues"])
    assert venues.exit_code == 0 and "bioinformatics" in venues.stdout
    configured_wls = load_watchlists(load_settings().tracking.watchlists_file)
    first_slug = next(iter(configured_wls))
    watchlists = runner.invoke(cli.app, ["watchlists"])
    assert watchlists.exit_code == 0 and first_slug in watchlists.stdout
    watch_no_args = runner.invoke(cli.app, ["watch"])
    assert watch_no_args.exit_code != 0
    doctor = runner.invoke(cli.app, ["doctor", "--format", "json"])
    assert doctor.exit_code == 0
    data = json.loads(doctor.stdout)
    assert data["mode"] == "stateless"
    assert "arxiv" in data["providers"]
    assert "biorxiv" in data["preprint_sources"]
    assert data["venues"] == 22 and data["watchlists"] == len(configured_wls)


@pytest.mark.parametrize("tty,no_color,expected_color", [
    (True, False, True),
    (False, False, False),
    (True, True, False),
])
def test_tty_color_and_no_color_environment(monkeypatch, capsys, tty, no_color, expected_color):
    monkeypatch.setattr(cli.sys.stdout, "isatty", lambda: tty)
    monkeypatch.delenv("NO_COLOR", raising=False)
    if no_color:
        monkeypatch.setenv("NO_COLOR", "1")
    cli._echo("Readable status", fg="green", bold=True)
    output = capsys.readouterr().out
    assert ("\x1b[" in output) == expected_color
    assert "Readable status" in output


def test_terminal_progress_renders_to_tty_stderr_and_clears(monkeypatch):
    import io

    from researchlib.progress import TerminalProgress

    class FakeTTY(io.StringIO):
        encoding = "utf-8"

        def isatty(self):
            return True

    monkeypatch.delenv("RESEARCHLIB_NO_PROGRESS", raising=False)
    monkeypatch.setenv("NO_COLOR", "1")
    fake_time = [10.0]
    buf = FakeTTY()
    with TerminalProgress("Searching 5 sources...", stream=buf, interval=0.5, monotonic=lambda: fake_time[0]) as prog:
        assert prog.enabled is True
        fake_time[0] = 11.2
        prog.update("Searching (1/5): openalex (20)")
    rendered = buf.getvalue()
    assert "Searching 5 sources..." in rendered
    assert "Searching (1/5): openalex (20) (1.2s)" in rendered
    assert rendered.endswith("\r")


def test_terminal_progress_reads_stderr_width_when_stdout_redirected(monkeypatch):
    import io
    import os

    from researchlib.progress import TerminalProgress, _display_width

    class FakeStderrTTY(io.StringIO):
        encoding = "utf-8"

        def isatty(self):
            return True

        def fileno(self):
            return 2

    def fake_get_terminal_size(fd=1):
        if fd == 2:
            return os.terminal_size((74, 24))
        raise OSError("stdout is redirected to a file")

    monkeypatch.delenv("RESEARCHLIB_NO_PROGRESS", raising=False)
    monkeypatch.setenv("NO_COLOR", "1")
    monkeypatch.setattr(os, "get_terminal_size", fake_get_terminal_size)

    buf = FakeStderrTTY()
    long_msg = "Running watchlist 'amp-training-bias' (venues, 2021-06-25..2026-12-15)..."
    with TerminalProgress(long_msg, stream=buf, interval=0.5, monotonic=lambda: 0.0) as prog:
        prog.update("搜索中文微蛋白文献 " * 10)
    frames = [seg.rstrip() for seg in buf.getvalue().split("\r") if seg.strip()]
    assert frames
    # Every rendered frame must fit strictly within stderr width - 1 (73 cols) to prevent line wrap!
    assert all(_display_width(frame) <= 73 for frame in frames)
    assert "(0.0s)" in frames[0]


def test_terminal_progress_disabled_for_non_tty_and_env_override(monkeypatch):
    import io

    from researchlib.progress import TerminalProgress

    non_tty = io.StringIO()
    with TerminalProgress("Searching...", stream=non_tty) as prog:
        assert prog.enabled is False
        prog.update("ignored")
    assert non_tty.getvalue() == ""

    class FakeTTY(io.StringIO):
        def isatty(self):
            return True

    monkeypatch.setenv("RESEARCHLIB_NO_PROGRESS", "1")
    tty = FakeTTY()
    with TerminalProgress("Searching...", stream=tty) as prog:
        assert prog.enabled is False
    assert tty.getvalue() == ""


def test_search_service_emits_provider_progress_events():
    from researchlib.config import Settings
    from researchlib.models import DiscoveryPage
    from researchlib.providers.base import Provider, ProviderRegistry
    from researchlib.service import SearchService

    class QuickProvider(Provider):
        name = "mock"
        per_page = 10

        def discover(self, query, filters, cursor=None, *, per_page=None):
            return DiscoveryPage(records=[PaperRecord(title="Hit", source="mock")], done=True, actual_query=query)

        def enrich(self, identifiers):
            return []

    events = []
    registry = ProviderRegistry()
    registry.register(QuickProvider())
    SearchService(registry, Settings()).search("hit", on_progress=events.append)
    assert any("Searching 1 source" in msg for msg in events)
    assert any("mock (1)" in msg for msg in events)
    assert any("Merging & ranking" in msg for msg in events)


def test_maintenance_commands():
    from researchlib import __version__

    assert __version__ in runner.invoke(cli.app, ["--version"]).output
    with patch.object(cli.maintenance, "manage") as manage:
        assert runner.invoke(cli.app, ["update"]).exit_code == 0
        manage.assert_called_once_with(update=True, purge=False)
        manage.reset_mock()
        assert runner.invoke(cli.app, ["uninstall", "--purge"], input="n\n").exit_code != 0
        manage.assert_not_called()
        assert runner.invoke(cli.app, ["uninstall", "--purge"], input="y\n").exit_code == 0
        manage.assert_called_once_with(update=False, purge=True)


@pytest.mark.parametrize("shown,unique,failed", [(0, 0, True), (2, 7, True), (100, 115, False), (1, 1, False)])
def test_search_coverage_and_retry(shown, unique, failed):
    import shlex

    data = dict(returned=shown, unique_candidates=unique, results=[],
                candidates_truncated=failed, display_truncated=unique > shown,
                failures={"pubmed:q1": "timeout", "pubmed:q2": "timeout"} if failed else {})
    with patch.object(cli.api, "search_papers", return_value=data) as called:
        result = runner.invoke(cli.app, [
            "search", "star formation", "-a", "A B", "--from-date", "2025-01-01",
            "--mode", "deep", "--no-preprints", "-s", "pubmed,crossref", "-n", str(shown or 10),
        ])
        called.assert_called_once()
    assert result.exit_code == 0, result.output
    assert ("Candidate limit" in result.output) == failed
    assert ("Display limit" in result.output) == (unique > shown)
    assert ("Show more:" in result.output) == (shown < min(unique, 100))
    assert ("Retry failed sources:" in result.output) == failed
    if failed:
        cmd = shlex.split(result.output.split("Retry failed sources: ")[1])
        assert cmd[:7] == ["rlib", "search", "star formation", "-a", "A B", "-s", "pubmed"]
        assert "--no-preprints" in cmd and "deep" in cmd and "2025-01-01" in cmd


def test_explain_uses_only_matched_title_terms():
    data = dict(sort="citations", results=[dict(
        paper={"title": "Star formation", "abstract": None}, keyword_score=3,
        bm25_score=0.4, source_ranks={"pubmed": 2},
    )])
    with patch.object(cli.api, "search_papers", return_value=data) as called:
        result = runner.invoke(cli.app, ["search", "star dust NOT formation", "--sort", "citations", "--explain"])
        called.assert_called_once()
    assert result.exit_code == 0, result.output
    assert "Title matches: star | Source ranks: pubmed #2" in result.output
    assert "Highest citation count first" in result.output
    assert "abstract" not in result.output.lower()


def test_offline_watchlist_preview_user_override(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("RESEARCHLIB_CONFIG", raising=False)
    monkeypatch.setenv("RESEARCHLIB_CONFIG_DIR", str(tmp_path))
    path = tmp_path / "watchlists.yml"
    path.write_text("watchlists:\n  mine: {name: Mine, venues: [Nature], query: stars, days: 3}\n", encoding="utf-8")
    with patch.object(facade, "_shared_http", side_effect=AssertionError):
        result = runner.invoke(cli.app, ["watch", "mine", "--preview", "--to-date", "2026-01-04", "-f", "json"])
        assert result.exit_code == 0, result.output
        plan = json.loads(result.stdout)
        assert plan["config"] == str(path) and plan["query"] == "stars"
        assert plan["window_start"] == "2026-01-02" and plan["window_end"] == "2026-01-04"
        assert plan["venues"]["nature"]["name"] == "Nature"
        assert plan["journal_sources"] == ["openalex", "crossref"]
        for field, hint in [("venues: [Natre]", "Nature"), ("venuse: []", "unknown fields"),
                            ("venues: [1367-4812]", "valid ISSN"), ("preprint_sources: [typo]", "arxiv")]:
            path.write_text("watchlists:\n  mine: {name: Mine, " + field + "}\n", encoding="utf-8")
            result = runner.invoke(cli.app, ["track", "watchlist", "mine", "--preview"])
            assert result.exit_code == 2
            assert "watchlists.yml" in result.output and hint in result.output, result.output


def test_setup_command_saves_env_atomically_and_never_prints_secrets(tmp_path, monkeypatch):
    import os
    import stat

    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("RESEARCHLIB_CONFIG_DIR", str(tmp_path))
    for key in ("OPENALEX_API_KEY", "CONTACT_EMAIL", "NCBI_API_KEY"):
        monkeypatch.delenv(key, raising=False)
    env_file = tmp_path / ".env"
    env_file.write_text("# user comment\nCUSTOM_VAR=keep_me\n", encoding="utf-8")

    res = runner.invoke(
        cli.app,
        ["setup", "--openalex-key", "oa_secret_999", "--email", "alice@example.org", "--ncbi-key", "ncbi_secret_888"],
    )
    assert res.exit_code == 0, res.output
    assert "oa_secret_999" not in res.output
    assert "ncbi_secret_888" not in res.output
    assert "OPENALEX_API_KEY=set" in res.output
    assert os.getenv("OPENALEX_API_KEY") == "oa_secret_999"
    if os.name == "posix":
        mode = stat.S_IMODE(env_file.stat().st_mode)
        assert mode == 0o600
    text = env_file.read_text(encoding="utf-8")
    assert "CUSTOM_VAR=keep_me" in text
    assert "OPENALEX_API_KEY=oa_secret_999" in text
    assert "CONTACT_EMAIL=alice@example.org" in text
    assert "NCBI_API_KEY=ncbi_secret_888" in text

    show_res = runner.invoke(cli.app, ["setup", "--show"])
    assert show_res.exit_code == 0, show_res.output
    assert "oa_secret_999" not in show_res.output
    assert "OPENALEX_API_KEY: set" in show_res.output

    clear_res = runner.invoke(cli.app, ["setup", "--clear", "OPENALEX_API_KEY"])
    assert clear_res.exit_code == 0, clear_res.output
    assert os.getenv("OPENALEX_API_KEY") is None
    assert "OPENALEX_API_KEY=" not in env_file.read_text(encoding="utf-8")
    assert "CUSTOM_VAR=keep_me" in env_file.read_text(encoding="utf-8")


def test_terminal_columns_handles_windows_py311_value_error(monkeypatch):
    import io
    import os

    from researchlib.progress import _terminal_columns

    def raise_value_error(_fd):
        raise ValueError("bad file descriptor")

    monkeypatch.setattr(os, "get_terminal_size", raise_value_error)
    monkeypatch.setenv("COLUMNS", "96")
    assert _terminal_columns(io.StringIO()) == 96


def test_doctor_prints_missing_key_guidance(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("RESEARCHLIB_CONFIG_DIR", str(tmp_path))
    for key in ("OPENALEX_API_KEY", "CONTACT_EMAIL", "NCBI_API_KEY"):
        monkeypatch.delenv(key, raising=False)

    res = runner.invoke(cli.app, ["doctor"])
    assert res.exit_code == 0, res.output
    assert "rlib setup" in res.output
    assert "OPENALEX_API_KEY" in res.output
    assert "https://openalex.org/settings/api" in res.output


def test_watchlists_subcommands_add_conflict_show_remove_path_and_watch_save(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("RESEARCHLIB_CONFIG", raising=False)
    monkeypatch.setenv("RESEARCHLIB_CONFIG_DIR", str(tmp_path / "cfg"))

    # Add a new watchlist via CLI flags
    add_res = runner.invoke(
        cli.app,
        [
            "watchlists", "add", "crispr-tools",
            "--name", "CRISPR Tools",
            "-v", "Nature,Nature Methods",
            "-q", "CRISPR AND editing",
            "--preprints", "biorxiv",
            "--days", "14",
            "-n", "25",
            "-f", "json",
        ],
    )
    assert add_res.exit_code == 0, add_res.output
    payload = json.loads(add_res.stdout)
    assert payload["status"] == "ok" and payload["action"] == "created"
    assert (tmp_path / "cfg" / "watchlists.yml").exists()

    # Duplicate without --overwrite fails in non-TTY
    dup_res = runner.invoke(
        cli.app,
        ["watchlists", "add", "crispr-tools", "-v", "Science"],
    )
    assert dup_res.exit_code != 0
    assert "already exists" in dup_res.output

    # Duplicate with --overwrite succeeds
    ow_res = runner.invoke(
        cli.app,
        ["watchlists", "add", "crispr-tools", "-v", "Science", "--days", "7", "--overwrite", "-f", "json"],
    )
    assert ow_res.exit_code == 0, ow_res.output
    assert json.loads(ow_res.stdout)["action"] == "updated"

    # Show single watchlist
    show_res = runner.invoke(cli.app, ["watchlists", "show", "crispr-tools", "-f", "json"])
    assert show_res.exit_code == 0, show_res.output
    shown = json.loads(show_res.stdout)
    assert shown["watchlist"]["venues"] == ["Science"]

    # Path subcommand
    path_res = runner.invoke(cli.app, ["watchlists", "path"])
    assert path_res.exit_code == 0 and "watchlists.yml" in path_res.stdout

    # Backward-compatible `rlib watchlists` still lists all
    list_res = runner.invoke(cli.app, ["watchlists"])
    assert list_res.exit_code == 0 and "crispr-tools" in list_res.stdout and "ai-agents" in list_res.stdout

    # Remove with --yes
    rm_res = runner.invoke(cli.app, ["watchlists", "remove", "crispr-tools", "--yes"])
    assert rm_res.exit_code == 0, rm_res.output
    assert "crispr-tools" not in runner.invoke(cli.app, ["watchlists"]).stdout

    # `rlib watch -v ... -q ... --save <slug>` saves and runs
    track_res = {
        "status": "ok",
        "source_type": "venues",
        "window_start": "2026-11-01",
        "window_end": "2026-11-07",
        "returned": 0,
        "raw_candidates": 0,
        "unique_candidates": 0,
        "candidates_truncated": False,
        "display_truncated": False,
        "has_more": False,
        "failures": {},
        "results": [],
    }
    with patch.object(cli.api, "track_venues", return_value=track_res):
        save_watch = runner.invoke(
            cli.app,
            ["watch", "-v", "Nature,Bioinformatics", "-q", "protein", "--days", "7", "--save", "quick-saved"],
        )
    assert save_watch.exit_code == 0, save_watch.output
    assert "quick-saved" in runner.invoke(cli.app, ["watchlists"]).stdout


def test_cli_paper_title_hanging_indent_and_echo_err(monkeypatch, capsys):
    import os

    monkeypatch.setattr(cli.shutil, "get_terminal_size", lambda fallback=(100, 24): os.terminal_size((44, 24)))
    cli._paper(
        {"title": "A very long scientific paper title that wraps cleanly across multiple terminal lines"},
        12,
    )
    out_lines = capsys.readouterr().out.splitlines()
    assert out_lines[0].startswith("12. A very long")
    # Continuation lines must align under the title text (len("12. ") == 4 spaces), not column 0
    assert out_lines[1].startswith("    ")

    # _echo must accept err=True without raising TypeError
    cli._echo("Stderr failure message", fg=cli.typer.colors.RED, err=True)
    captured = capsys.readouterr()
    assert "Stderr failure message" in captured.err
    assert captured.out == ""


def test_cli_empty_list_shows_no_matching_and_tracking_tip():
    empty_venues = {
        "status": "ok",
        "source_type": "venues",
        "window_start": "2026-12-24",
        "window_end": "2026-12-30",
        "returned": 0,
        "raw_candidates": 0,
        "unique_candidates": 0,
        "candidates_truncated": False,
        "display_truncated": False,
        "has_more": False,
        "failures": {},
        "results": [],
    }
    with patch.object(cli.api, "track_venues", return_value=empty_venues):
        res_text = runner.invoke(cli.app, ["track", "venues", "-v", "cell"])
        res_json = runner.invoke(cli.app, ["track", "venues", "-v", "cell", "-f", "json"])
    assert res_text.exit_code == 0
    assert "No matching papers found." in res_text.output
    assert "--days" in res_text.output
    assert json.loads(res_json.stdout)["results"] == []


def test_cli_get_warnings_are_human_readable():
    get_res = {
        "status": "partial",
        "results": [],
        "invalid": ["bad-id"],
        "not_found": ["10.1000/missing", "pmid:999"],
        "unresolved": [],
        "failures": {"openalex": "rate limited"},
    }
    with patch.object(cli.api, "get_papers", return_value=get_res):
        res = runner.invoke(cli.app, ["get", "bad-id", "10.1000/missing"])
    assert res.exit_code == 0
    assert "Invalid IDs: bad-id" in res.output
    assert "Not found: 10.1000/missing, pmid:999" in res.output
    assert "Warning [openalex]: rate limited" in res.output
    assert "['10.1000/missing'" not in res.output


def test_cli_epilogs_encode_cleanly_on_legacy_windows_codepages():
    for text in (cli.MAIN_EPILOG, cli.TRACK_EPILOG, cli.MCP_EPILOG, cli.WATCHLISTS_EPILOG):
        for enc in ("ascii", "gbk", "cp1252", "cp437"):
            text.encode(enc)


def test_cli_help_succeeds_under_gbk_stdio():
    import os
    import subprocess
    import sys

    env = dict(os.environ)
    env["PYTHONIOENCODING"] = "gbk"
    env.pop("PYTHONUTF8", None)
    proc = subprocess.run(
        [sys.executable, "-c", "import sys; from researchlib.cli import main; sys.argv = ['rlib', '--help']; main()"],
        env=env,
        capture_output=True,
    )
    assert proc.returncode == 0, proc.stderr.decode("utf-8", errors="replace")


def test_ensure_safe_stdio_handles_tty_and_redirected_streams():
    calls: list[tuple[str, dict]] = []

    class FakeStream:
        def __init__(self, name: str, encoding: str, is_tty: bool):
            self._name = name
            self.encoding = encoding
            self._is_tty = is_tty

        def isatty(self) -> bool:
            return self._is_tty

        def reconfigure(self, **kwargs):
            calls.append((self._name, kwargs))

    out_redirected = FakeStream("stdout", "gbk", False)
    err_tty = FakeStream("stderr", "gbk", True)
    with patch.object(cli.sys, "stdout", out_redirected), patch.object(cli.sys, "stderr", err_tty):
        cli._ensure_safe_stdio()

    assert calls == [
        ("stdout", {"encoding": "utf-8", "errors": "replace"}),
        ("stderr", {"errors": "replace"}),
    ]


