"""One-command MCP client configuration and onboarding helpers.

Supports Claude Code, Claude Desktop, Codex, Antigravity (agy), and Cursor
with atomic config updates, dry-run previews, and copy-pasteable AI prompts.
"""
from __future__ import annotations

import json
import os
import re
import shutil
import sys
import tempfile
import tomllib
from dataclasses import dataclass
from pathlib import Path
from typing import Any

SERVER_NAME = "researchlib"


@dataclass(frozen=True)
class ClientSpec:
    id: str
    label: str
    format: str  # "json" | "toml"
    aliases: tuple[str, ...] = ()
    detect_bins: tuple[str, ...] = ()


CLIENT_SPECS: tuple[ClientSpec, ...] = (
    ClientSpec(
        id="claude-code",
        label="Claude Code",
        format="json",
        aliases=("claude",),
        detect_bins=("claude",),
    ),
    ClientSpec(
        id="codex",
        label="Codex",
        format="toml",
        aliases=("openai-codex",),
        detect_bins=("codex",),
    ),
    ClientSpec(
        id="antigravity",
        label="Antigravity (agy)",
        format="json",
        aliases=("agy",),
        detect_bins=("agy", "antigravity"),
    ),
    ClientSpec(
        id="cursor",
        label="Cursor",
        format="json",
        detect_bins=("cursor",),
    ),
    ClientSpec(
        id="claude-desktop",
        label="Claude Desktop",
        format="json",
        aliases=("desktop",),
    ),
)

_SPEC_BY_ID: dict[str, ClientSpec] = {spec.id: spec for spec in CLIENT_SPECS}
_ALIAS_MAP: dict[str, str] = {
    alias: spec.id
    for spec in CLIENT_SPECS
    for alias in (spec.id, *spec.aliases)
}


def canonical_client_id(raw: str) -> str:
    key = raw.strip().lower().replace("_", "-")
    if key not in _ALIAS_MAP:
        supported = ", ".join(spec.id for spec in CLIENT_SPECS)
        raise ValueError(f"unsupported MCP client {raw!r}; choose from: {supported} (alias: agy)")
    return _ALIAS_MAP[key]


def get_client_spec(client: str) -> ClientSpec:
    return _SPEC_BY_ID[canonical_client_id(client)]


def client_config_path(client: str, *, home: Path | None = None, platform: str | None = None) -> Path:
    cid = canonical_client_id(client)
    base = (home or Path.home()).expanduser()
    plat = platform or sys.platform
    if cid == "claude-code":
        return base / ".claude.json"
    if cid == "codex":
        return base / ".codex" / "config.toml"
    if cid == "antigravity":
        return base / ".gemini" / "antigravity" / "mcp_config.json"
    if cid == "cursor":
        return base / ".cursor" / "mcp.json"
    if cid == "claude-desktop":
        if plat == "darwin":
            return base / "Library" / "Application Support" / "Claude" / "claude_desktop_config.json"
        if plat == "win32":
            appdata = os.getenv("APPDATA")
            if appdata and home is None:
                return Path(appdata) / "Claude" / "claude_desktop_config.json"
            return base / "AppData" / "Roaming" / "Claude" / "claude_desktop_config.json"
        return base / ".config" / "Claude" / "claude_desktop_config.json"
    raise ValueError(f"unsupported client: {cid}")


def resolve_mcp_command(*, home: Path | None = None) -> str:
    """Resolve the absolute path to `rlib-mcp` for client MCP configs."""
    base = (home or Path.home()).expanduser()
    exe_dir = Path(sys.executable).resolve().parent
    if os.name == "nt":
        candidates: list[Path] = [
            base / ".local" / "bin" / "rlib-mcp.exe",
            base / ".local" / "bin" / "rlib-mcp",
            exe_dir / "rlib-mcp.exe",
            exe_dir / "Scripts" / "rlib-mcp.exe",
        ]
        found_on_path = shutil.which("rlib-mcp")
        if found_on_path:
            candidates.append(Path(found_on_path))
        for path in candidates:
            if path.is_file():
                return str(path)
        return str(exe_dir / "rlib-mcp.exe")

    candidates = [
        base / ".local" / "bin" / "rlib-mcp",
        exe_dir / "rlib-mcp",
    ]
    found_on_path = shutil.which("rlib-mcp")
    if found_on_path:
        candidates.insert(1, Path(found_on_path))
    for path in candidates:
        if path.exists() and os.access(path, os.X_OK):
            return str(path)
    return str(base / ".local" / "bin" / "rlib-mcp")


def is_client_detected(client: str, *, home: Path | None = None, platform: str | None = None) -> bool:
    spec = get_client_spec(client)
    cfg_path = client_config_path(spec.id, home=home, platform=platform)
    if cfg_path.exists():
        return True
    if spec.id != "claude-code" and cfg_path.parent.exists():
        return True
    return any(shutil.which(binary) is not None for binary in spec.detect_bins)


def detect_clients(*, home: Path | None = None, platform: str | None = None) -> list[ClientSpec]:
    return [spec for spec in CLIENT_SPECS if is_client_detected(spec.id, home=home, platform=platform)]


def _atomic_write_text(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(prefix=f".{path.name}.", dir=path.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(content)
        os.replace(tmp_name, path)
    except Exception:
        try:
            os.unlink(tmp_name)
        except OSError:
            pass
        raise


def _read_json_config(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {}
    raw = path.read_text(encoding="utf-8").strip()
    if not raw:
        return {}
    data = json.loads(raw)
    if not isinstance(data, dict):
        raise ValueError(f"{path} must contain a JSON object at top level")
    return data


def _toml_quote(value: str) -> str:
    escaped = value.replace("\\", "\\\\").replace('"', '\\"')
    return f'"{escaped}"'


_TOML_HEADER_RE = re.compile(r"^\s*\[([^\]]+)\]\s*(?:#.*)?$")


def _update_toml_server_section(raw_text: str, command: str | None) -> tuple[str, bool]:
    """Insert, replace, or remove `[mcp_servers.researchlib]` while preserving all other TOML."""
    if raw_text.strip():
        tomllib.loads(raw_text)

    lines = raw_text.splitlines()
    target_header = f"mcp_servers.{SERVER_NAME}"
    out: list[str] = []
    i = 0
    found = False

    while i < len(lines):
        match = _TOML_HEADER_RE.match(lines[i])
        if match and match.group(1).strip() == target_header:
            found = True
            i += 1
            while i < len(lines) and not _TOML_HEADER_RE.match(lines[i]):
                i += 1
            if command is not None:
                out.append(f"[{target_header}]")
                out.append(f"command = {_toml_quote(command)}")
                if i < len(lines):
                    out.append("")
            else:
                # Trim extra blank line left behind after removing section
                while out and not out[-1].strip() and i < len(lines) and not lines[i].strip():
                    out.pop()
            continue
        out.append(lines[i])
        i += 1

    if not found and command is not None:
        while out and not out[-1].strip():
            out.pop()
        if out:
            out.append("")
        out.append(f"[{target_header}]")
        out.append(f"command = {_toml_quote(command)}")

    new_text = "\n".join(out).rstrip() + ("\n" if out else "")
    if new_text.strip():
        tomllib.loads(new_text)
    changed = (new_text != raw_text)
    return new_text, changed


def inspect_client_status(
    client: str,
    *,
    home: Path | None = None,
    platform: str | None = None,
) -> dict[str, Any]:
    spec = get_client_spec(client)
    cfg_path = client_config_path(spec.id, home=home, platform=platform)
    detected = is_client_detected(spec.id, home=home, platform=platform)
    configured_command: str | None = None
    error: str | None = None

    if cfg_path.exists():
        try:
            if spec.format == "json":
                data = _read_json_config(cfg_path)
                servers = data.get("mcpServers")
                if isinstance(servers, dict) and isinstance(servers.get(SERVER_NAME), dict):
                    cmd = servers[SERVER_NAME].get("command")
                    if isinstance(cmd, str) and cmd.strip():
                        configured_command = cmd.strip()
            else:
                data = tomllib.loads(cfg_path.read_text(encoding="utf-8"))
                servers = data.get("mcp_servers")
                if isinstance(servers, dict) and isinstance(servers.get(SERVER_NAME), dict):
                    cmd = servers[SERVER_NAME].get("command")
                    if isinstance(cmd, str) and cmd.strip():
                        configured_command = cmd.strip()
        except Exception as exc:
            error = f"{type(exc).__name__}: {exc}"

    if error:
        status = "error"
    elif configured_command:
        cmd_path = Path(configured_command).expanduser()
        valid = cmd_path.exists() or shutil.which(configured_command) is not None
        status = "configured" if valid else "invalid_path"
    else:
        status = "not_configured"

    return {
        "client": spec.id,
        "label": spec.label,
        "config_path": str(cfg_path),
        "detected": detected,
        "status": status,
        "command": configured_command,
        "error": error,
    }


def render_client_snippet(client: str, command_path: str | None = None) -> str:
    spec = get_client_spec(client)
    cmd = command_path or resolve_mcp_command()
    if spec.format == "toml":
        return f"[mcp_servers.{SERVER_NAME}]\ncommand = {_toml_quote(cmd)}\n"
    payload = {
        "mcpServers": {
            SERVER_NAME: {
                "command": cmd,
            }
        }
    }
    return json.dumps(payload, indent=2) + "\n"


def install_client(
    client: str,
    command_path: str | None = None,
    *,
    dry_run: bool = False,
    home: Path | None = None,
    platform: str | None = None,
) -> dict[str, Any]:
    spec = get_client_spec(client)
    cfg_path = client_config_path(spec.id, home=home, platform=platform)
    cmd = command_path or resolve_mcp_command(home=home)

    if spec.format == "json":
        data = _read_json_config(cfg_path)
        servers = data.get("mcpServers")
        if servers is None:
            servers = {}
            data["mcpServers"] = servers
        if not isinstance(servers, dict):
            raise ValueError(f"'mcpServers' in {cfg_path} must be a JSON object")
        existing = servers.get(SERVER_NAME)
        existed = isinstance(existing, dict)
        entry = dict(existing) if existed else {}
        entry["command"] = cmd
        changed = existing != entry
        servers[SERVER_NAME] = entry
        content = json.dumps(data, indent=2) + "\n"
        if not dry_run and (changed or not cfg_path.exists()):
            _atomic_write_text(cfg_path, content)
    else:
        raw_text = cfg_path.read_text(encoding="utf-8") if cfg_path.exists() else ""
        existed = f"[mcp_servers.{SERVER_NAME}]" in raw_text
        content, changed = _update_toml_server_section(raw_text, cmd)
        if not dry_run and (changed or not cfg_path.exists()):
            _atomic_write_text(cfg_path, content)

    action = "would_update" if (dry_run and existed) else (
        "would_install" if dry_run else (
            "unchanged" if not changed else ("updated" if existed else "installed")
        )
    )
    return {
        "client": spec.id,
        "label": spec.label,
        "config_path": str(cfg_path),
        "command": cmd,
        "action": action,
        "dry_run": dry_run,
        "snippet": render_client_snippet(spec.id, cmd),
    }


def uninstall_client(
    client: str,
    *,
    dry_run: bool = False,
    home: Path | None = None,
    platform: str | None = None,
) -> dict[str, Any]:
    spec = get_client_spec(client)
    cfg_path = client_config_path(spec.id, home=home, platform=platform)
    if not cfg_path.exists():
        return {
            "client": spec.id,
            "label": spec.label,
            "config_path": str(cfg_path),
            "action": "not_configured",
            "dry_run": dry_run,
        }

    if spec.format == "json":
        data = _read_json_config(cfg_path)
        servers = data.get("mcpServers")
        if not isinstance(servers, dict) or SERVER_NAME not in servers:
            return {
                "client": spec.id,
                "label": spec.label,
                "config_path": str(cfg_path),
                "action": "not_configured",
                "dry_run": dry_run,
            }
        del servers[SERVER_NAME]
        if not dry_run:
            _atomic_write_text(cfg_path, json.dumps(data, indent=2) + "\n")
    else:
        raw_text = cfg_path.read_text(encoding="utf-8")
        content, changed = _update_toml_server_section(raw_text, None)
        if not changed:
            return {
                "client": spec.id,
                "label": spec.label,
                "config_path": str(cfg_path),
                "action": "not_configured",
                "dry_run": dry_run,
            }
        if not dry_run:
            _atomic_write_text(cfg_path, content)

    return {
        "client": spec.id,
        "label": spec.label,
        "config_path": str(cfg_path),
        "action": "would_remove" if dry_run else "removed",
        "dry_run": dry_run,
    }


def render_agent_prompt(client: str | None = None) -> str:
    """Return a copy-pasteable prompt so an AI coding assistant can install & connect ResearchLib."""
    target = canonical_client_id(client) if client else None
    install_line = (
        f"rlib mcp install {target}"
        if target
        else "rlib mcp install --all   # or specify: claude-code | codex | antigravity | cursor | claude-desktop"
    )
    return (
        "Please install and connect ResearchLib (a stateless scholarly literature search MCP server & CLI) for me:\n"
        "1. If `rlib` is not installed yet, run:\n"
        "   curl -fsSL https://senmao.org/rlib.py | python3 -\n"
        "   and ensure `$HOME/.local/bin` is on PATH.\n"
        "2. Connect the ResearchLib MCP server to my AI client by running:\n"
        f"   {install_line}\n"
        "3. Run `rlib doctor` and `rlib mcp status` to verify the installation and report the result.\n"
        "4. Remind me to run `rlib setup` in my terminal to add free OPENALEX_API_KEY, CONTACT_EMAIL, and NCBI_API_KEY "
        "so searches stay fast and avoid anonymous rate limits.\n"
    )
