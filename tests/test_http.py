import gzip
import json
import zlib

import httpx

from researchlib.http import HTTPClient


def test_retry_after_and_memory_cache(http_settings):
    calls, sleeps = [], []
    def handler(request):
        calls.append(str(request.url))
        if len(calls) == 1:
            return httpx.Response(429, headers={"Retry-After": "0.01"}, request=request)
        return httpx.Response(200, json={"ok": True}, request=request)
    client = HTTPClient(http_settings, transport=httpx.MockTransport(handler), sleep=sleeps.append)
    assert client.get("source", "https://example.test", params={"q": "x"}).json() == {"ok": True}
    assert client.get("source", "https://example.test", params={"q": "x"}).json() == {"ok": True}
    assert len(calls) == 2 and sleeps == [0.01]


def test_cache_is_process_memory_only(http_settings):
    calls = 0
    def handler(request):
        nonlocal calls
        calls += 1
        return httpx.Response(200, json={"call": calls}, request=request)
    transport = httpx.MockTransport(handler)
    first = HTTPClient(http_settings, transport=transport)
    assert first.get("s", "https://example.test").json()["call"] == 1
    assert first.get("s", "https://example.test").json()["call"] == 1
    second = HTTPClient(http_settings, transport=transport)
    assert second.get("s", "https://example.test").json()["call"] == 2



def test_compressed_response_replay_does_not_double_decompress(http_settings):
    """Cached body is decoded; stale Content-Encoding must not be replayed."""
    for encoding, compressor in (("gzip", gzip.compress), ("deflate", zlib.compress)):
        calls = 0
        payload = {"message": {"DOI": "10.64898/2026.09.29.755517", "title": ["Test"]}}
        raw = compressor(json.dumps(payload).encode("utf-8"))

        def handler(request):
            nonlocal calls
            calls += 1
            return httpx.Response(
                200,
                headers={
                    "Content-Type": "application/json",
                    "Content-Encoding": encoding,
                    "Content-Length": str(len(raw)),
                },
                content=raw,
                request=request,
            )

        client = HTTPClient(http_settings, transport=httpx.MockTransport(handler))
        try:
            url = "https://api.crossref.org/works/10.64898%2F2026.09.29.755517"
            assert client.get("crossref", url).json() == payload
            cached = client.get("crossref", url)
            assert cached.json() == payload
            assert cached.headers.get("Content-Encoding") is None
            assert int(cached.headers["Content-Length"]) == len(json.dumps(payload).encode())
            assert calls == 1
        finally:
            client.close()


def test_long_retry_after_on_503_fast_fails_with_api_key_tip(http_settings, monkeypatch):
    """503/429 with Retry-After > max_retry_wait_seconds must enter cooldown immediately without sleeping."""
    monkeypatch.delenv("OPENALEX_API_KEY", raising=False)
    calls, sleeps = [], []

    def handler(request):
        calls.append(str(request.url))
        return httpx.Response(
            503,
            headers={"Retry-After": "60"},
            json={"error": "Search temporarily unavailable", "message": "Anonymous search is paused"},
            request=request,
        )

    from researchlib.http import SourceCoolingDown

    client = HTTPClient(http_settings, transport=httpx.MockTransport(handler), sleep=sleeps.append)
    try:
        try:
            client.get("openalex", "https://api.openalex.org/works")
            assert False, "expected SourceCoolingDown"
        except SourceCoolingDown as exc:
            msg = str(exc)
            assert "Anonymous search is paused" in msg
            assert "rlib setup" in msg
        assert len(calls) == 1
        assert sleeps == []
    finally:
        client.close()


def test_429_without_retry_after_respects_min_interval(http_settings):
    """arXiv-like sources with min_interval must not retry 429 faster than min_interval."""
    calls, sleeps = [], []

    def handler(request):
        calls.append(str(request.url))
        if len(calls) == 1:
            return httpx.Response(429, text="Rate exceeded.", request=request)
        return httpx.Response(200, text="ok", request=request)

    client = HTTPClient(http_settings, transport=httpx.MockTransport(handler), sleep=sleeps.append)
    try:
        resp = client.get("arxiv", "https://export.arxiv.org/api/query", min_interval=3.0)
        assert resp.status_code == 200
        assert len(calls) == 2
        assert sleeps and sleeps[0] >= 3.0
    finally:
        client.close()
