"""Offline tests for interactive CLI mode, command builders, and TTY routing."""
from __future__ import annotations

import json
from typing import Any, Callable

import pytest
from typer.testing import CliRunner

from researchlib import app as facade
from researchlib import cli, interactive
from researchlib.interactive import (
    InteractiveSession,
    PromptChoice,
    QuestionaryPrompter,
    build_get_command,
    build_related_command,
    build_search_command,
    build_track_preprints_command,
    build_track_venues_command,
    build_watchlist_command,
)

runner = CliRunner()


@pytest.fixture(autouse=True)
def _isolate_interactive_lang(monkeypatch, tmp_path):
    """Isolate config dir and default interactive tests to English unless overridden."""
    monkeypatch.setenv("RESEARCHLIB_CONFIG_DIR", str(tmp_path / "rlib_cfg"))
    monkeypatch.setenv("RESEARCHLIB_LANG", "en")
    from researchlib import i18n
    i18n.reset_lang()
    yield
    i18n.reset_lang()


class ScriptedPrompter:
    """Deterministic test prompter feeding scripted answers in order."""

    def __init__(self, answers: list[Any]) -> None:
        self._answers = list(answers)
        self.prompts: list[tuple[str, str]] = []

    def _next(self, kind: str, message: str) -> Any:
        self.prompts.append((kind, message))
        if not self._answers:
            raise AssertionError(f"ScriptedPrompter ran out of answers at {kind}: {message!r}")
        return self._answers.pop(0)

    def select(self, message: str, choices: list[PromptChoice], *, default: Any = None) -> Any | None:
        return self._next("select", message)

    def checkbox(self, message: str, choices: list[PromptChoice]) -> list[Any] | None:
        return self._next("checkbox", message)

    def text(
        self,
        message: str,
        *,
        default: str = "",
        validate: Callable[[str], bool | str] | None = None,
    ) -> str | None:
        val = self._next("text", message)
        if val is not None and validate is not None:
            res = validate(val)
            if res is not True:
                raise AssertionError(f"Scripted text {val!r} failed validation: {res}")
        return val

    def confirm(self, message: str, *, default: bool = False) -> bool | None:
        return self._next("confirm", message)


@pytest.fixture
def mocked_api(monkeypatch):
    compact_hit = {
        "id": "10.1000/fixture",
        "title": "Fixture microprotein paper",
        "year": 2025,
        "published_date": "2025-10-12",
        "first_author": "Alice Smith",
        "journal": "Bioinformatics",
        "citation_count": 12,
        "doi": "10.1000/fixture",
        "url": "https://doi.org/10.1000/fixture",
        "abstract_available": True,
        "sources": ["openalex"],
        "score": 1.5,
    }
    full_record = {
        "title": "Fixture microprotein paper",
        "authors": [{"name": "Alice Smith"}, {"name": "Bob Jones"}],
        "year": 2025,
        "published_date": "2025-10-12",
        "journal": "Bioinformatics",
        "doi": "10.1000/fixture",
        "url": "https://doi.org/10.1000/fixture",
        "abstract": "Observed translation evidence across samples.",
        "citation_count": 12,
        "source": "openalex",
    }
    search_res = {
        "status": "ok",
        "query": "microprotein",
        "sources": ["openalex"],
        "scope": "title_abstract",
        "sort": "relevance",
        "returned": 1,
        "raw_candidates": 1,
        "unique_candidates": 1,
        "has_more": False,
        "failures": {},
        "results": [compact_hit],
    }
    track_res = {
        "status": "ok",
        "source_type": "venues",
        "window_start": "2026-12-15",
        "window_end": "2026-12-21",
        "returned": 1,
        "raw_candidates": 1,
        "unique_candidates": 1,
        "has_more": False,
        "failures": {},
        "results": [compact_hit],
    }
    get_res = {
        "status": "ok",
        "returned": 1,
        "results": [{
            "requested_id": "10.1000/fixture",
            "verified": True,
            "sources": ["openalex"],
            "record": full_record,
        }],
        "invalid": [],
        "not_found": [],
        "unresolved": [],
        "failures": {},
        "complete": True,
    }
    related_res = {
        "identifier": "10.1000/fixture",
        "doi": "10.1000/fixture",
        "openalex_id": "W1",
        "status": "ok",
        "direction": "citations",
        "sort": "recent",
        "limit": 10,
        "paper": compact_hit,
        "references": None,
        "citations": {
            "total": 1,
            "returned": 1,
            "has_more": False,
            "complete": True,
            "failures": {},
            "results": [compact_hit],
        },
        "complete": True,
        "failures": {},
    }

    calls: list[tuple[str, dict[str, Any]]] = []

    def _record(name: str, payload: dict[str, Any]):
        def _fn(*args, **kwargs):
            calls.append((name, {"args": args, "kwargs": kwargs}))
            return payload
        return _fn

    monkeypatch.setattr(facade, "search_papers", _record("search_papers", search_res))
    monkeypatch.setattr(facade, "track_watchlist", _record("track_watchlist", track_res))
    monkeypatch.setattr(facade, "track_venues", _record("track_venues", track_res))
    monkeypatch.setattr(facade, "track_preprints", _record("track_preprints", track_res))
    monkeypatch.setattr(facade, "get_papers", _record("get_papers", get_res))
    monkeypatch.setattr(facade, "get_related_papers", _record("get_related_papers", related_res))
    monkeypatch.setattr(
        facade,
        "list_config",
        lambda section="all": {
            "venues": {
                "bioinformatics": {"name": "Bioinformatics", "issns": ["1367-4811"]},
                "nature": {"name": "Nature", "issns": ["1476-4687"]},
            } if section in {"all", "venues"} else {},
            "watchlists": {
                "smorf-prediction": {
                    "name": "Small ORF Prediction",
                    "description": "smORF gene finding",
                    "days": 30,
                    "venues": ["Nature", "Bioinformatics"],
                },
            } if section in {"all", "watchlists"} else {},
        },
    )
    monkeypatch.setattr(
        facade,
        "doctor_info",
        lambda: {
            "mode": "stateless",
            "config_path": None,
            "venues_file": "config/venues.yml",
            "watchlists_file": "config/watchlists.yml",
            "providers": ["openalex", "arxiv"],
            "preprint_sources": ["arxiv", "biorxiv", "medrxiv"],
            "venues": 2,
            "watchlists": 1,
            "env": {"CONTACT_EMAIL": True, "OPENALEX_API_KEY": False, "NCBI_API_KEY": False},
        },
    )
    return calls


# ---------------------------------------------------------------------------
# Entrypoint & TTY routing tests
# ---------------------------------------------------------------------------

def test_rlib_no_args_tty_launches_interactive(monkeypatch):
    called = []
    monkeypatch.setattr(cli, "_is_interactive_tty", lambda: True)
    monkeypatch.setattr(interactive, "run_interactive", lambda *a, **kw: called.append(True))
    result = runner.invoke(cli.app, [])
    assert result.exit_code == 0
    assert called == [True]


def test_rlib_no_args_non_tty_prints_help(monkeypatch):
    called = []
    monkeypatch.setattr(cli, "_is_interactive_tty", lambda: False)
    monkeypatch.setattr(interactive, "run_interactive", lambda *a, **kw: called.append(True))
    result = runner.invoke(cli.app, [])
    assert result.exit_code == 0
    assert called == []
    assert "Usage:" in result.stdout


def test_rlib_interactive_subcommand(monkeypatch):
    called = []
    monkeypatch.setattr(interactive, "run_interactive", lambda *a, **kw: called.append(True))
    result = runner.invoke(cli.app, ["interactive"])
    assert result.exit_code == 0
    assert called == [True]


# ---------------------------------------------------------------------------
# Command builder tests
# ---------------------------------------------------------------------------

def test_build_command_helpers():
    assert build_search_command("protein language model") == "rlib search 'protein language model'"
    assert build_search_command(
        None,
        author=["Luis Pedro Coelho", "Peer Bork"],
        author_role="last",
        author_match="all",
        sources=["openalex", "arxiv"],
        scope="title",
        mode="deep",
        sort="recent",
        from_year=2022,
        to_year=2026,
        venue=["nature"],
        include_preprints=False,
        limit=25,
    ) == (
        "rlib search -a 'Luis Pedro Coelho' -a 'Peer Bork' --author-role last --author-match all "
        "-s openalex,arxiv --scope title --mode deep --sort recent --from-year 2022 --to-year 2026 "
        "-v nature --no-preprints -n 25"
    )
    assert build_watchlist_command("smorf-prediction", days=14, scope="all", limit=30) == (
        "rlib watch smorf-prediction --scope all --days 14 -n 30"
    )
    assert build_track_venues_command(venues=["Nature", "Science"], query="smORF", days=7, limit=20) == (
        "rlib track venues -v Nature,Science -q smORF"
    )
    assert build_track_preprints_command(sources=["arxiv"], categories=["cs.LG"], days=3, limit=15) == (
        "rlib track preprints -s arxiv -c cs.LG --days 3 -n 15"
    )
    assert build_get_command(["10.1000/a", "pmid:123"]) == "rlib get 10.1000/a pmid:123"
    assert build_related_command("10.1000/a", direction="citations", sort="recent", from_year=2025, limit=20) == (
        "rlib related 10.1000/a -d citations --sort recent --from-year 2025 -n 20"
    )


# ---------------------------------------------------------------------------
# End-to-end scripted interactive flows
# ---------------------------------------------------------------------------

def test_interactive_search_quick_abstracts_related_and_export(mocked_api, tmp_path, capsys):
    bib_file = tmp_path / "refs.bib"
    md_file = tmp_path / "refs.md"
    prompter = ScriptedPrompter([
        # Main menu -> search
        "search",
        "microprotein",          # query
        "",                      # author (skip)
        "now",                   # fast path
        # Result action loop: fetch abstracts
        "abstracts",
        ["10.1000/fixture"],     # checkbox selection
        # Result action loop: explore related papers
        "related",
        "10.1000/fixture",       # select paper
        "citations",             # direction
        "recent",                # sort
        "2024",                  # from_year
        "5",                     # limit
        "back",                  # back from related result loop
        # Result action loop: export BibTeX to file (uses full_cache)
        "export",
        "bibtex",
        "all",
        "file",
        str(bib_file),
        # Result action loop: export Markdown+abstracts to file
        "export",
        "markdown_abs",
        "all",
        "file",
        str(md_file),
        # Result action loop: export JSON to terminal
        "export",
        "json",
        "all",
        "print",
        # Back to main menu -> exit
        "back",
        "exit",
    ])
    InteractiveSession(prompter=prompter).run()

    out = capsys.readouterr().out
    assert "CLI: rlib search microprotein" in out
    assert "Observed translation evidence across samples." in out
    assert "CLI: rlib related 10.1000/fixture -d citations --sort recent --from-year 2024 -n 5" in out
    assert bib_file.exists()
    assert "@article{" in bib_file.read_text(encoding="utf-8")
    assert "Alice Smith and Bob Jones" in bib_file.read_text(encoding="utf-8")
    assert md_file.exists()
    assert "Observed translation evidence" in md_file.read_text(encoding="utf-8")
    assert '"doi": "10.1000/fixture"' in out
    assert "Goodbye." in out

    called_names = [name for name, _ in mocked_api]
    assert called_names == ["search_papers", "get_papers", "get_related_papers"]


def test_interactive_search_advanced_author_only_and_validation(mocked_api, capsys):
    prompter = ScriptedPrompter([
        # Empty query + empty author -> warns & returns to main menu
        "search",
        "",
        "",
        # Search with custom filters & author-only
        "search",
        "",
        "Peer Bork; Luis Pedro Coelho",
        "custom",
        "recent",                # sort
        "title",                 # scope
        "deep",                  # mode
        ["openalex", "pubmed"],  # sources
        "2022",                  # from_year
        "2026",                  # to_year
        "any",                   # venue mode
        "last",                  # author_role
        "all",                   # author_match
        False,                   # include_preprints
        "15",                    # limit
        "back",
        None,                    # Ctrl+C at main menu exits cleanly
    ])
    InteractiveSession(prompter=prompter).run()
    out = capsys.readouterr().out
    assert "Please provide a keyword query or at least one author." in out
    assert "Goodbye." in out
    assert len(mocked_api) == 1
    name, call = mocked_api[0]
    assert name == "search_papers"
    assert call["kwargs"]["author"] == ["Peer Bork", "Luis Pedro Coelho"]
    assert call["kwargs"]["author_role"] == "last"
    assert call["kwargs"]["author_match"] == "all"
    assert call["kwargs"]["include_preprints"] is False
    assert call["kwargs"]["limit"] == 15


def test_interactive_watchlist_venues_preprints_and_config(mocked_api, capsys):
    prompter = ScriptedPrompter([
        # Watchlist preset defaults
        "watchlist",
        "smorf-prediction",
        "default",
        "back",
        # Track venues picking from venues.yml
        "track_venues",
        "pick",
        ["bioinformatics"],
        "Nature",
        "small ORF",
        "title_abstract",
        "14",
        "25",
        True,
        "back",
        # Track preprints
        "track_preprints",
        "smORF",
        "title_abstract",
        ["arxiv", "biorxiv"],
        "q-bio.QM",
        "7",
        "20",
        "back",
        # Config & doctor
        "config",
        "watchlists",
        "venues",
        "doctor",
        "back",
        "exit",
    ])
    InteractiveSession(prompter=prompter).run()
    out = capsys.readouterr().out
    assert "CLI: rlib watch smorf-prediction" in out
    assert "CLI: rlib track venues -v bioinformatics,Nature -q 'small ORF' --days 14 -n 25" in out
    assert "CLI: rlib track preprints -q smORF -s arxiv,biorxiv -c q-bio.QM" in out
    assert "Small ORF Prediction" in out
    assert "1367-4811" in out
    assert "mode=stateless" in out
    assert [name for name, _ in mocked_api] == ["track_watchlist", "track_venues", "track_preprints"]


def test_interactive_create_overwrite_and_delete_watchlist(monkeypatch, tmp_path, capsys):
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("RESEARCHLIB_CONFIG", raising=False)
    monkeypatch.setenv("RESEARCHLIB_CONFIG_DIR", str(tmp_path / "cfg"))

    prompter = ScriptedPrompter([
        # Enter watchlist menu -> Create new watchlist
        "watchlist",
        "__create__",
        "my-topic",              # slug
        "My Topic",              # display name
        "Track my topic",        # description
        True,                    # include journals?
        "pick",                  # pick from venues.yml
        ["nature"],              # selected venues
        "",                      # extra journals
        ["biorxiv"],             # preprint sources
        "",                      # categories
        "CRISPR",                # query
        "title_abstract",        # scope
        "14",                    # days
        "20",                    # limit
        False,                   # run watchlist now? -> No
        # Create again with same slug -> triggers overwrite prompt -> confirm True
        "watchlist",
        "__create__",
        "my-topic",
        "My Topic Updated",
        "",
        True,
        "custom",
        "Science",
        [],
        "",
        "7",
        "",
        True,                    # confirm overwrite
        False,                   # run watchlist now? -> No
        # Delete the created watchlist
        "watchlist",
        "__delete__",
        "my-topic",
        True,                    # confirm delete
        "exit",
    ])
    InteractiveSession(prompter=prompter).run()
    out = capsys.readouterr().out
    assert "rlib watch my-topic" in out
    assert "Deleted watchlist 'my-topic'" in out
    from researchlib.watchlists import load_watchlists
    assert "my-topic" not in load_watchlists(tmp_path / "cfg" / "watchlists.yml")


def test_questionary_prompter_choice_conversion(monkeypatch):
    import questionary

    captured: dict[str, Any] = {}

    class DummyQuestion:
        def __init__(self, value: Any) -> None:
            self._value = value

        def ask(self) -> Any:
            return self._value

    def fake_select(message, *, choices, default=None, style=None, use_shortcuts=False):
        captured["choices"] = choices
        captured["default"] = default
        captured["style"] = style
        return DummyQuestion(default.value if default is not None else None)

    monkeypatch.setattr(questionary, "select", fake_select)
    monkeypatch.setenv("NO_COLOR", "1")
    prompter = QuestionaryPrompter()
    result = prompter.select(
        "Pick one:",
        [PromptChoice("First", "a"), PromptChoice("Second", "b")],
        default="b",
    )
    assert result == "b"
    assert isinstance(captured["default"], questionary.Choice)
    assert captured["default"].value == "b"
    assert captured["style"] is None


def test_empty_search_shows_retry_without_running_it(monkeypatch, capsys):
    calls = []

    def search(*args, **kwargs):
        calls.append(args)
        return {"returned": 0, "results": [], "status": "error", "sources": ["pubmed"],
                "failures": {"pubmed:q1": "timeout"}, "candidates_truncated": True}

    monkeypatch.setattr(facade, "search_papers", search)
    InteractiveSession(prompter=ScriptedPrompter(["search", "stars", "", "now", None])).run()
    output = capsys.readouterr().out
    assert len(calls) == 1
    assert "Retry failed sources: rlib search stars -s pubmed" in output
    assert "Candidate limit" in output and "Show more:" not in output


def test_short_label_adapts_to_terminal_width_and_cjk(monkeypatch):
    import os
    from researchlib import interactive

    long_title = "Comprehensive atlas of small open reading frames across human tissues and developmental stages"
    paper = {"title": long_title, "year": 2026, "first_author": "Ada Lovelace"}

    # Wide terminal (140 cols): full title should be preserved, not hard-cut at 55 chars
    monkeypatch.setattr(os, "get_terminal_size", lambda *a, **kw: os.terminal_size((140, 24)))
    monkeypatch.setattr(interactive.shutil, "get_terminal_size", lambda fallback=(100, 24): os.terminal_size((140, 24)))
    wide_label = interactive._short_label(paper, 1)
    assert long_title in wide_label

    # Narrow terminal (70 cols): truncates gracefully with ellipsis
    monkeypatch.setattr(interactive.shutil, "get_terminal_size", lambda fallback=(100, 24): os.terminal_size((70, 24)))
    narrow_label = interactive._short_label(paper, 1)
    assert narrow_label.startswith("#1 ") and "…" in narrow_label


def test_interactive_result_action_loop_context_numbering_cache_and_resurface(monkeypatch, capsys):
    from researchlib.interactive import InteractiveSession

    results = [
        {"paper": {"title": "First Paper Title", "doi": "10.1000/p1", "year": 2026, "first_author": "Alice"}},
        {"paper": {"title": "Second Paper Title", "doi": "10.1000/p2", "year": 2026, "first_author": "Bob"}},
        {"paper": {"title": "Third Paper Title", "doi": "10.1000/p3", "year": 2026, "first_author": "Carol"}},
    ]
    get_calls: list[list[str]] = []

    def fake_get_papers(ids, **kwargs):
        get_calls.append(list(ids))
        return {
            "status": "ok",
            "results": [
                {
                    "requested_id": ident,
                    "sources": ["openalex"],
                    "record": {
                        "title": f"Full {ident}",
                        "doi": ident,
                        "year": 2026,
                        "abstract": f"Abstract body for {ident}",
                    },
                }
                for ident in ids
            ],
            "invalid": [],
            "not_found": [],
            "unresolved": [],
            "failures": {},
        }

    monkeypatch.setattr(facade, "get_papers", fake_get_papers)

    seen_prompts: list[tuple[str, str, list[str]]] = []

    class RecordingPrompter(ScriptedPrompter):
        def select(self, message, choices, *, default=None):
            seen_prompts.append(("select", message, [c.title for c in choices]))
            return super().select(message, choices, default=default)

        def checkbox(self, message, choices):
            seen_prompts.append(("checkbox", message, [c.title for c in choices]))
            return super().checkbox(message, choices)

    prompter = RecordingPrompter([
        "abstracts",
        [],                # user forgot Space and pressed Enter -> should warn cleanly
        "abstracts",
        ["10.1000/p3"],    # pick #3 -> should fetch & show with original #3 numbering
        "abstracts",
        ["10.1000/p3"],    # pick #3 again -> should reuse full_cache, no 2nd network call
        "show_list",       # re-display the 3-paper list
        "back",
    ])
    InteractiveSession(prompter=prompter)._result_action_loop(
        results,
        heading="Tracked Venues (2026-12-24..2026-12-30)",
    )
    out = capsys.readouterr().out

    # Prompt explicitly names the active result set and paper count, plus clear back target
    first_select_msg, first_choices = seen_prompts[0][1], seen_prompts[0][2]
    assert "Tracked Venues (2026-12-24..2026-12-30)" in first_select_msg
    assert "3 papers" in first_select_msg
    assert any("Back to main menu" in label for label in first_choices)

    # Checkbox prompts explain Space-to-select and mark already-loaded items
    assert "Space" in seen_prompts[1][1]
    assert "No papers selected" in out
    assert any("[loaded]" in label for label in seen_prompts[5][2])

    # Only 1 get_papers call (second selection reused full_cache)
    assert get_calls == [["10.1000/p3"]]
    # Abstract view preserves original #3 number and has clear section framing
    assert "3. Full 10.1000/p3" in out
    assert "Full details & abstracts" in out
    # "Show result list again" re-printed the original list
    assert "First Paper Title" in out and "Second Paper Title" in out


def test_interactive_empty_track_venues_offers_rerun(monkeypatch, capsys):
    calls: list[int] = []

    def fake_track_venues(*, days=7, **kwargs):
        calls.append(days)
        if days == 7:
            return {
                "status": "ok",
                "window_start": "2026-12-24",
                "window_end": "2026-12-30",
                "returned": 0,
                "raw_candidates": 0,
                "unique_candidates": 0,
                "has_more": False,
                "failures": {},
                "results": [],
            }
        return {
            "status": "ok",
            "window_start": "2026-12-01",
            "window_end": "2026-12-30",
            "returned": 1,
            "raw_candidates": 1,
            "unique_candidates": 1,
            "has_more": False,
            "failures": {},
            "results": [{"paper": {"title": "New Cell Paper", "doi": "10.1016/cell.1", "year": 2026}}],
        }

    monkeypatch.setattr(facade, "track_venues", fake_track_venues)
    prompter = ScriptedPrompter([
        "track_venues",
        "custom",
        "Cell",
        "",          # keyword
        "7",         # days -> returns 0 results
        "20",        # limit
        True,        # research articles only
        True,        # confirm "Modify filters & run again?"
        "custom",
        "Cell",
        "",
        "30",        # widened days -> returns 1 result
        "20",
        True,
        "back",      # exit action loop
        "exit",
    ])
    InteractiveSession(prompter=prompter).run()
    out = capsys.readouterr().out
    assert calls == [7, 30]
    assert "New Cell Paper" in out


def test_interactive_first_launch_language_picker_and_zh_flow(monkeypatch, tmp_path, capsys, mocked_api):
    from researchlib import i18n

    monkeypatch.setenv("RESEARCHLIB_CONFIG_DIR", str(tmp_path / "first_launch"))
    monkeypatch.delenv("RESEARCHLIB_LANG", raising=False)
    i18n.reset_lang()

    prompter = ScriptedPrompter([
        "zh",                    # First-launch language picker -> 中文 (简体)
        "search",                # Main menu (now in Chinese) -> 搜索论文
        "microprotein",          # query
        "",                      # author
        "now",                   # fast path
        "back",                  # back to main menu
        "language",              # switch language from main menu
        "en",                    # switch back to English
        "exit",
    ])
    InteractiveSession(prompter=prompter).run()
    out = capsys.readouterr().out

    # First prompt was the bilingual language selector
    assert prompter.prompts[0] == ("select", "Select language / 选择语言:")
    # Main menu appeared in Chinese right after picking zh
    assert any("你想做什么" in msg for _, msg in prompter.prompts)
    # Chinese search output was rendered
    assert "引用" in out
    # Switching to English persisted RESEARCHLIB_LANG=en
    env_text = (tmp_path / "first_launch" / ".env").read_text(encoding="utf-8")
    assert "RESEARCHLIB_LANG=en" in env_text
    assert "Goodbye." in out


def test_interactive_explicit_lang_skips_picker(monkeypatch, tmp_path, capsys):
    from researchlib import i18n

    monkeypatch.setenv("RESEARCHLIB_CONFIG_DIR", str(tmp_path / "explicit_lang"))
    monkeypatch.delenv("RESEARCHLIB_LANG", raising=False)
    i18n.reset_lang()

    prompter = ScriptedPrompter(["exit"])
    InteractiveSession(prompter=prompter, lang="zh").run()
    out = capsys.readouterr().out

    assert all("Select language" not in msg for _, msg in prompter.prompts)
    assert "再见。" in out


