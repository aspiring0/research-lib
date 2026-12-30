from pathlib import Path

import pytest

from researchlib.config import load_settings
from researchlib.query import openalex_query
from researchlib.venues import find_venue, load_venues, normalize_issn, resolve_venues
from researchlib.watchlists import load_watchlists

ROOT = Path(__file__).parents[1]


def test_watchlists_catalog_queries_and_venues_are_valid():
    watchlists = load_watchlists(ROOT / "config/watchlists.yml")
    venues = load_venues(ROOT / "config/venues.yml")
    assert len(watchlists) >= 1
    for slug, wl in watchlists.items():
        assert wl.name, slug
        assert wl.days >= 1, slug
        assert wl.tracks_venues or wl.tracks_preprints or wl.query, slug
        for venue_name in wl.venues:
            assert venue_name.strip(), (slug, venue_name)
            assert find_venue(venues, venue_name).issns
        if wl.query:
            assert wl.query.count("(") == wl.query.count(")"), f"unbalanced parens in {slug}"
            assert wl.query.count('"') % 2 == 0, f"unclosed quote in {slug}"
            compiled = openalex_query(wl.query)
            if " OR " in wl.query:
                assert " OR " in compiled, f"OR lost in OpenAlex compilation for {slug}"


def test_verified_venue_catalog_names_aliases_and_adhoc_issn():
    venues = load_venues(ROOT / "config/venues.yml")
    assert len(venues) == 32
    assert len(resolve_venues(venues)) == 22
    assert venues["bioinformatics"].issns == ["1367-4803", "1367-4811"]
    assert find_venue(venues, "Nature Methods").slug == "nature-methods"
    assert find_venue(venues, "NAR").slug == "nucleic-acids-research"
    assert normalize_issn("1367-4811") == "1367-4811"
    assert normalize_issn("1367-4812") is None

    selected = resolve_venues(venues, venues=["Nature", "Bioinformatics"])
    assert [v.slug for v in selected] == ["nature", "bioinformatics"]

    # Ad-hoc valid ISSN not in catalog
    adhoc = find_venue(venues, "0378-5955")
    assert adhoc.issns == ["0378-5955"]

    with pytest.raises(ValueError, match="unknown or ambiguous venue"):
        find_venue(venues, "not-a-journal")


def test_config_discovery_works_outside_repo_cwd(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("RESEARCHLIB_CONFIG", raising=False)
    monkeypatch.setenv("RESEARCHLIB_CONFIG_DIR", str(tmp_path / "empty-home-cfg"))
    settings = load_settings()
    assert settings.tracking.venues_file.exists()
    assert settings.tracking.watchlists_file.exists()
    assert "arxiv" in settings.enabled_providers()
    assert set(settings.enabled_providers()) == {"openalex", "europe_pmc", "pubmed", "crossref", "arxiv"}


def test_user_watchlists_overrides_repo_default_in_repo_cwd(monkeypatch, tmp_path):
    monkeypatch.chdir(ROOT)
    monkeypatch.delenv("RESEARCHLIB_CONFIG", raising=False)
    user_dir = tmp_path / "user-cfg"
    user_dir.mkdir()
    monkeypatch.setenv("RESEARCHLIB_CONFIG_DIR", str(user_dir))
    user_file = user_dir / "watchlists.yml"
    user_file.write_text("watchlists:\n  custom: {name: Custom, venues: [Nature], days: 5}\n", encoding="utf-8")
    settings = load_settings()
    assert settings.tracking.watchlists_file == user_file


def test_manage_watchlist_seeds_defaults_protects_overwrite_and_deletes(monkeypatch, tmp_path):
    from researchlib import app as facade

    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("RESEARCHLIB_CONFIG", raising=False)
    user_dir = tmp_path / "cfg"
    monkeypatch.setenv("RESEARCHLIB_CONFIG_DIR", str(user_dir))

    created = facade.manage_watchlist(
        "save",
        "protein-design",
        name="Protein Design",
        venues=["Nature", "Journal of Example Biology"],
        query='"protein design" OR "de novo protein"',
        preprint_sources=["biorxiv"],
        days=14,
        limit=25,
    )
    assert created["status"] == "ok"
    assert created["action"] == "created"
    target = user_dir / "watchlists.yml"
    assert target.exists()
    assert created["path"] == str(target)
    assert created["venue_resolution"]["catalog_matched"] == ["Nature"]
    assert created["venue_resolution"]["dynamic_openalex"] == ["Journal of Example Biology"]

    # Bundled defaults were seeded on first write
    loaded = load_watchlists(target)
    assert "ai-agents" in loaded
    assert "protein-design" in loaded
    assert loaded["protein-design"].days == 14

    # Saving existing slug without overwrite returns conflict without mutating file
    conflict = facade.manage_watchlist(
        "save",
        "protein-design",
        venues=["Science"],
        days=3,
    )
    assert conflict["status"] == "conflict"
    assert conflict["exists"] is True
    assert conflict["existing"]["days"] == 14
    assert load_watchlists(target)["protein-design"].days == 14

    # Saving with overwrite=True updates cleanly
    updated = facade.manage_watchlist(
        "save",
        "protein-design",
        venues=["Science"],
        days=3,
        overwrite=True,
    )
    assert updated["status"] == "ok"
    assert updated["action"] == "updated"
    assert load_watchlists(target)["protein-design"].days == 3

    # Delete removes entry cleanly
    deleted = facade.manage_watchlist("delete", "protein-design")
    assert deleted["status"] == "ok"
    assert deleted["action"] == "deleted"
    assert "protein-design" not in load_watchlists(target)

    # Deleting missing slug returns not_found
    missing = facade.manage_watchlist("delete", "protein-design")
    assert missing["status"] == "not_found"


def test_manage_watchlist_validation_and_corrupt_yaml_safety(monkeypatch, tmp_path):
    from researchlib import app as facade

    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("RESEARCHLIB_CONFIG", raising=False)
    user_dir = tmp_path / "cfg"
    monkeypatch.setenv("RESEARCHLIB_CONFIG_DIR", str(user_dir))

    assert facade.manage_watchlist("save", "bad slug!", venues=["Nature"])["status"] == "invalid"
    assert facade.manage_watchlist("save", "empty-wl")["status"] == "invalid"
    assert facade.manage_watchlist("save", "bad-src", preprint_sources=["bogus"])["status"] == "invalid"
    assert facade.manage_watchlist("save", "bad-query", query='("unclosed')["status"] == "invalid"

    # Malformed existing YAML must not be silently clobbered
    user_dir.mkdir(parents=True, exist_ok=True)
    bad_file = user_dir / "watchlists.yml"
    bad_file.write_text("watchlists: [not-a-mapping]\n", encoding="utf-8")
    res = facade.manage_watchlist("save", "my-wl", venues=["Nature"])
    assert res["status"] == "invalid"
    assert bad_file.read_text(encoding="utf-8") == "watchlists: [not-a-mapping]\n"
