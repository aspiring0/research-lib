"""Tests for built-in CLI/interactive bilingual i18n (en / zh)."""
from __future__ import annotations

import json
import string

import pytest
from typer.testing import CliRunner

from researchlib import app as facade
from researchlib import cli, i18n

runner = CliRunner()


def _extract_placeholders(template: str) -> set[str]:
    formatter = string.Formatter()
    return {
        field_name
        for _, field_name, _, _ in formatter.parse(template)
        if field_name is not None
    }


def test_normalize_lang():
    assert i18n.normalize_lang("en") == "en"
    assert i18n.normalize_lang("EN") == "en"
    assert i18n.normalize_lang("english") == "en"
    assert i18n.normalize_lang("zh") == "zh"
    assert i18n.normalize_lang("zh-CN") == "zh"
    assert i18n.normalize_lang("zh_CN") == "zh"
    assert i18n.normalize_lang("zh-Hans") == "zh"
    assert i18n.normalize_lang("chinese") == "zh"
    assert i18n.normalize_lang("中文") == "zh"
    assert i18n.normalize_lang("") is None
    assert i18n.normalize_lang(None) is None
    assert i18n.normalize_lang("fr") is None


def test_catalog_key_and_placeholder_parity():
    en_keys = set(i18n.CATALOG["en"].keys())
    zh_keys = set(i18n.CATALOG["zh"].keys())
    assert en_keys, "en catalog must not be empty"
    assert en_keys == zh_keys, f"Mismatched keys: only_en={en_keys - zh_keys}, only_zh={zh_keys - en_keys}"

    for key in sorted(en_keys):
        en_text = i18n.CATALOG["en"][key]
        zh_text = i18n.CATALOG["zh"][key]
        assert en_text.strip(), f"Empty en translation for {key}"
        assert zh_text.strip(), f"Empty zh translation for {key}"
        assert _extract_placeholders(en_text) == _extract_placeholders(zh_text), (
            f"Placeholder mismatch for {key}: en={_extract_placeholders(en_text)}, "
            f"zh={_extract_placeholders(zh_text)}"
        )


def test_lang_state_save_and_has_saved_lang(monkeypatch, tmp_path):
    monkeypatch.setenv("RESEARCHLIB_CONFIG_DIR", str(tmp_path / "cfg"))
    monkeypatch.delenv("RESEARCHLIB_LANG", raising=False)
    i18n.reset_lang()

    assert i18n.has_saved_lang() is False
    assert i18n.get_lang() == "en"

    saved_path = i18n.save_lang("zh")
    assert saved_path == tmp_path / "cfg" / ".env"
    assert "RESEARCHLIB_LANG=zh" in saved_path.read_text(encoding="utf-8")
    assert i18n.has_saved_lang() is True
    assert i18n.get_lang() == "zh"

    # Runtime override takes precedence over env
    i18n.set_lang("en")
    assert i18n.get_lang() == "en"
    i18n.reset_lang()
    assert i18n.get_lang() == "zh"


def test_cli_lang_command_and_global_override(monkeypatch, tmp_path):
    monkeypatch.setenv("RESEARCHLIB_CONFIG_DIR", str(tmp_path / "cfg"))
    monkeypatch.delenv("RESEARCHLIB_LANG", raising=False)
    i18n.reset_lang()

    # Inspect current default language (JSON)
    res_json = runner.invoke(cli.app, ["lang", "-f", "json"])
    assert res_json.exit_code == 0
    payload = json.loads(res_json.stdout)
    assert payload["lang"] == "en"
    assert payload["saved"] is False

    # Set default language to zh
    res_set = runner.invoke(cli.app, ["lang", "zh"])
    assert res_set.exit_code == 0
    assert "中文" in res_set.stdout
    assert "RESEARCHLIB_LANG=zh" in (tmp_path / "cfg" / ".env").read_text(encoding="utf-8")

    # Invalid language exits cleanly with non-zero code
    res_bad = runner.invoke(cli.app, ["lang", "fr"])
    assert res_bad.exit_code != 0

    # --lang zh localizes human-readable CLI output while keeping -f json unchanged
    search_payload = {
        "status": "ok",
        "query": "CRISPR",
        "sources": ["openalex"],
        "scope": "title_abstract",
        "sort": "balanced",
        "returned": 1,
        "raw_candidates": 1,
        "unique_candidates": 1,
        "has_more": False,
        "failures": {},
        "results": [{
            "id": "10.1000/crispr",
            "title": "CRISPR gene editing",
            "year": 2025,
            "first_author": "Alice Smith",
            "journal": "Nature",
            "citation_count": 42,
            "doi": "10.1000/crispr",
            "url": "https://doi.org/10.1000/crispr",
            "abstract": "Gene editing abstract.",
            "sources": ["openalex"],
            "score": 1.2,
        }],
    }
    monkeypatch.setattr(facade, "search_papers", lambda *a, **kw: search_payload)

    res_zh_text = runner.invoke(cli.app, ["--lang", "zh", "search", "CRISPR", "--abstract"])
    assert res_zh_text.exit_code == 0
    assert "引用" in res_zh_text.stdout
    assert "来源:" in res_zh_text.stdout
    assert "摘要:" in res_zh_text.stdout

    res_zh_json = runner.invoke(cli.app, ["--lang", "zh", "search", "CRISPR", "-f", "json"])
    assert res_zh_json.exit_code == 0
    parsed = json.loads(res_zh_json.stdout)
    assert parsed["status"] == "ok"
    assert parsed["results"][0]["title"] == "CRISPR gene editing"

    # Global --lang en overrides saved RESEARCHLIB_LANG=zh for a single call
    res_en_text = runner.invoke(cli.app, ["--lang", "en", "search", "CRISPR", "--abstract"])
    assert res_en_text.exit_code == 0
    assert "citations" in res_en_text.stdout
    assert "Sources:" in res_en_text.stdout
    assert "Abstract:" in res_en_text.stdout
