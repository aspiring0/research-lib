import asyncio
import os
import shutil
import sys
from pathlib import Path

import pytest

pytest.importorskip("mcp", reason="Official MCP Python SDK is required for the real-client test")
from mcp import Client
from mcp.client.stdio import StdioServerParameters

from researchlib import app as facade
from researchlib.mcp_server import mcp

EXPECTED_TOOLS = {
    "search_papers",
    "get_papers",
    "get_related_papers",
    "track_venues",
    "track_preprints",
    "track_watchlist",
    "manage_watchlist",
    "list_config",
}


def test_mcp_tools_list_and_structured_call():
    async def run():
        async with Client(mcp) as client:
            listing = await client.list_tools()
            names = {tool.name for tool in listing.tools}
            assert names == EXPECTED_TOOLS
            search_tool = next(t for t in listing.tools if t.name == "search_papers")
            props = search_tool.input_schema.get("properties", {})
            assert "preprint_policy" in props
            assert "sort" in props
            cfg = await client.call_tool("list_config", {"section": "all"})
            assert "venues" in cfg.structured_content
            assert "watchlists" in cfg.structured_content
            invalid_id = await client.call_tool("get_papers", {"identifiers": ["not an id"]})
            assert invalid_id.structured_content["status"] == "invalid"
            bad_src = await client.call_tool("search_papers", {"query": "protein", "sources": ["bogus"]})
            assert "unsupported search source" in bad_src.structured_content["error"]
            related = await client.call_tool("get_related_papers", {"identifier": "not an id"})
            assert related.structured_content["status"] == "invalid"
            assert related.structured_content["complete"] is False
    asyncio.run(run())


def test_related_papers_real_sdk_mocked_openalex(monkeypatch, http_settings):
    import httpx
    from researchlib.http import HTTPClient

    def handler(req):
        if req.url.path != "/works":
            return httpx.Response(200, json={"id": "https://openalex.org/W1", "doi": "10.1000/fixture", "title": "SDK fixture"})
        return httpx.Response(200, json={"meta": {"count": 1}, "results": [{
            "id": "https://openalex.org/W2", "title": "Linked fixture", "cited_by_count": 17,
        }]})

    http = HTTPClient(http_settings, transport=httpx.MockTransport(handler), sleep=lambda _: None)
    monkeypatch.setattr(facade, "_shared_http", lambda: http)

    async def run():
        async with Client(mcp) as client:
            response = await client.call_tool("get_related_papers", {"identifier": "10.1000/fixture", "limit": 1})
            data = response.structured_content
            assert data["status"] == "ok" and data["complete"] is True
            assert data["references"]["results"][0]["citation_count"] == 17
            assert data["citations"]["results"][0]["sources"] == ["openalex"]
    try:
        asyncio.run(run())
    finally:
        http.close()


def _find_rlib_mcp_entrypoint() -> Path | None:
    exe_dir = Path(sys.executable).parent
    candidates = (
        [exe_dir / "rlib-mcp.exe", exe_dir / "Scripts" / "rlib-mcp.exe", exe_dir / "rlib-mcp"]
        if os.name == "nt"
        else [exe_dir / "rlib-mcp"]
    )
    for candidate in candidates:
        if candidate.is_file():
            return candidate
    found = shutil.which("rlib-mcp")
    return Path(found) if found else None


def test_console_entrypoint_stdio_all_eight_tools_without_external_apis(tmp_path):
    entrypoint = _find_rlib_mcp_entrypoint()
    if entrypoint is None:
        pytest.skip("Installed rlib-mcp entrypoint unavailable; stdio launch unverified")

    async def run():
        params = StdioServerParameters(
            command=str(entrypoint),
            cwd=Path(__file__).resolve().parents[1],
            env={
                **os.environ,
                "PYTHONDONTWRITEBYTECODE": "1",
                "RESEARCHLIB_CONFIG_DIR": str(tmp_path / "mcp-cfg"),
            },
        )
        async with Client(params) as client:
            calls = {
                "search_papers": {"query": "protein", "sources": ["invalid-source"]},
                "get_papers": {"identifiers": ["invalid identifier"]},
                "get_related_papers": {"identifier": "invalid ID"},
                "track_venues": {"from_date": "invalid-date"},
                "track_preprints": {"sources": ["invalid-source"]},
                "track_watchlist": {"name": "invalid-watchlist"},
                "manage_watchlist": {"action": "save", "slug": "bad slug!"},
                "list_config": {},
            }
            listing = await client.list_tools()
            assert {tool.name for tool in listing.tools} == set(calls)
            for name, arguments in calls.items():
                response = await client.call_tool(name, arguments)
                assert not response.is_error, name
                assert response.structured_content, name
                if name in {"get_related_papers", "manage_watchlist"}:
                    assert response.structured_content["status"] == "invalid"
            # Verify manage_watchlist create -> conflict -> delete via stdio MCP
            created = await client.call_tool(
                "manage_watchlist",
                {"action": "save", "slug": "stdio-test", "venues": ["Nature"], "days": 7},
            )
            assert not created.is_error and created.structured_content["status"] == "ok"
            conflict = await client.call_tool(
                "manage_watchlist",
                {"action": "save", "slug": "stdio-test", "venues": ["Science"]},
            )
            assert not conflict.is_error and conflict.structured_content["status"] == "conflict"
            deleted = await client.call_tool(
                "manage_watchlist",
                {"action": "delete", "slug": "stdio-test"},
            )
            assert not deleted.is_error and deleted.structured_content["status"] == "ok"
            # Also verify new preprint_policy and sort='balanced' parameters via stdio MCP
            bad_pp = await client.call_tool(
                "search_papers",
                {"query": "protein", "sort": "balanced", "preprint_policy": "unrestricted", "sources": ["invalid-source"]},
            )
            assert not bad_pp.is_error
            assert bad_pp.structured_content["status"] == "invalid"
    asyncio.run(run())
