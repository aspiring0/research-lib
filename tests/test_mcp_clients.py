from __future__ import annotations

import json
import os
import tomllib
from pathlib import Path

import pytest
from typer.testing import CliRunner

from researchlib import cli, mcp_clients

runner = CliRunner()


def test_json_client_install_preserves_other_servers_and_uninstalls_cleanly(tmp_path: Path):
    fake_bin = tmp_path / "rlib-mcp"
    fake_bin.write_text("#!/bin/sh\n", encoding="utf-8")
    fake_bin.chmod(0o755)

    # Pre-populate Antigravity config with another MCP server and unrelated top-level key
    agy_cfg = mcp_clients.client_config_path("agy", home=tmp_path)
    agy_cfg.parent.mkdir(parents=True, exist_ok=True)
    agy_cfg.write_text(
        json.dumps(
            {
                "theme": "dark",
                "mcpServers": {
                    "other_tool": {"command": "/usr/local/bin/other"},
                },
            },
            indent=2,
        ),
        encoding="utf-8",
    )

    # Dry-run makes no writes
    dry = mcp_clients.install_client("agy", str(fake_bin), dry_run=True, home=tmp_path)
    assert dry["client"] == "antigravity"
    assert dry["action"] == "would_install"
    assert "researchlib" not in json.loads(agy_cfg.read_text(encoding="utf-8"))["mcpServers"]

    # Real install preserves unrelated keys and servers
    res = mcp_clients.install_client("agy", str(fake_bin), home=tmp_path)
    assert res["action"] == "installed"
    saved = json.loads(agy_cfg.read_text(encoding="utf-8"))
    assert saved["theme"] == "dark"
    assert saved["mcpServers"]["other_tool"] == {"command": "/usr/local/bin/other"}
    assert saved["mcpServers"]["researchlib"] == {"command": str(fake_bin)}

    # Status reports configured
    st = mcp_clients.inspect_client_status("antigravity", home=tmp_path)
    assert st["status"] == "configured"
    assert st["command"] == str(fake_bin)

    # Uninstall removes only researchlib
    rm = mcp_clients.uninstall_client("agy", home=tmp_path)
    assert rm["action"] == "removed"
    after = json.loads(agy_cfg.read_text(encoding="utf-8"))
    assert after["theme"] == "dark"
    assert "other_tool" in after["mcpServers"]
    assert "researchlib" not in after["mcpServers"]


def test_codex_toml_install_update_and_uninstall_preserves_comments(tmp_path: Path):
    fake_bin = tmp_path / "rlib-mcp"
    fake_bin.write_text("#!/bin/sh\n", encoding="utf-8")
    fake_bin.chmod(0o755)

    codex_cfg = mcp_clients.client_config_path("codex", home=tmp_path)
    codex_cfg.parent.mkdir(parents=True, exist_ok=True)
    codex_cfg.write_text(
        '# User Codex config\nmodel = "o3"\n\n[mcp_servers.other]\ncommand = "/bin/other"\n',
        encoding="utf-8",
    )

    res = mcp_clients.install_client("codex", str(fake_bin), home=tmp_path)
    assert res["action"] == "installed"
    text = codex_cfg.read_text(encoding="utf-8")
    assert "# User Codex config" in text
    parsed = tomllib.loads(text)
    assert parsed["model"] == "o3"
    assert parsed["mcp_servers"]["other"]["command"] == "/bin/other"
    assert parsed["mcp_servers"]["researchlib"]["command"] == str(fake_bin)

    # Updating command replaces existing section cleanly without duplicating header
    fake_bin2 = tmp_path / "rlib-mcp-v2"
    fake_bin2.write_text("#!/bin/sh\n", encoding="utf-8")
    fake_bin2.chmod(0o755)
    upd = mcp_clients.install_client("codex", str(fake_bin2), home=tmp_path)
    assert upd["action"] == "updated"
    text2 = codex_cfg.read_text(encoding="utf-8")
    assert text2.count("[mcp_servers.researchlib]") == 1
    assert tomllib.loads(text2)["mcp_servers"]["researchlib"]["command"] == str(fake_bin2)

    # Uninstall preserves everything else
    rm = mcp_clients.uninstall_client("codex", home=tmp_path)
    assert rm["action"] == "removed"
    text3 = codex_cfg.read_text(encoding="utf-8")
    assert "# User Codex config" in text3
    parsed3 = tomllib.loads(text3)
    assert "researchlib" not in parsed3.get("mcp_servers", {})
    assert parsed3["mcp_servers"]["other"]["command"] == "/bin/other"


def test_claude_desktop_platform_paths(tmp_path: Path):
    mac_path = mcp_clients.client_config_path("claude-desktop", home=tmp_path, platform="darwin")
    linux_path = mcp_clients.client_config_path("claude-desktop", home=tmp_path, platform="linux")
    win_path = mcp_clients.client_config_path("claude-desktop", home=tmp_path, platform="win32")
    assert mac_path == tmp_path / "Library/Application Support/Claude/claude_desktop_config.json"
    assert linux_path == tmp_path / ".config/Claude/claude_desktop_config.json"
    assert win_path == tmp_path / "AppData/Roaming/Claude/claude_desktop_config.json"


def test_cli_mcp_subcommands(monkeypatch, tmp_path: Path):
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("USERPROFILE", str(tmp_path))
    exe_name = "rlib-mcp.exe" if os.name == "nt" else "rlib-mcp"
    fake_bin = tmp_path / ".local" / "bin" / exe_name
    fake_bin.parent.mkdir(parents=True, exist_ok=True)
    fake_bin.write_text("#!/bin/sh\n", encoding="utf-8")
    if os.name == "posix":
        fake_bin.chmod(0o755)

    # config
    cfg = runner.invoke(cli.app, ["mcp", "config", "codex"])
    assert cfg.exit_code == 0
    assert "[mcp_servers.researchlib]" in cfg.stdout

    # prompt
    prompt = runner.invoke(cli.app, ["mcp", "prompt", "agy"])
    assert prompt.exit_code == 0
    assert "https://senmao.org/rlib.py" in prompt.stdout
    assert "rlib mcp install antigravity" in prompt.stdout

    # install --dry-run
    dry = runner.invoke(cli.app, ["mcp", "install", "claude-code", "--dry-run"])
    assert dry.exit_code == 0
    assert "[dry-run]" in dry.stdout
    assert not (tmp_path / ".claude.json").exists()

    # install + status + uninstall
    inst = runner.invoke(cli.app, ["mcp", "install", "claude-code"])
    assert inst.exit_code == 0
    assert (tmp_path / ".claude.json").exists()

    st = runner.invoke(cli.app, ["mcp", "status", "-f", "json"])
    assert st.exit_code == 0
    data = json.loads(st.stdout)
    cc = next(row for row in data["clients"] if row["client"] == "claude-code")
    assert cc["status"] == "configured"

    rm = runner.invoke(cli.app, ["mcp", "uninstall", "claude-code"])
    assert rm.exit_code == 0

    with pytest.raises(ValueError, match="unsupported MCP client"):
        mcp_clients.canonical_client_id("unknown-ide")
