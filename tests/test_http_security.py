"""이슈 #7 ③ — URL SSRF/`file://` 차단 · 리다이렉트 검증 · 쿠키 도메인 필터링 테스트."""

from __future__ import annotations

import urllib.request
from pathlib import Path

import pytest

from src.ingest import http as http_mod
from src.ingest.http import (
    CookieEntry,
    FetchError,
    ScopedCookies,
    _SafeRedirectHandler,
    cookie_header_for,
    fetch,
    parse_cookie_file,
    validate_url,
)


def _fake_dns(mapping: dict[str, str]):
    def fake_getaddrinfo(host, port, *args, **kwargs):
        ip = mapping.get(host, "93.184.216.34")
        return [(2, 1, 6, "", (ip, port))]

    return fake_getaddrinfo


@pytest.fixture(autouse=True)
def _public_dns(monkeypatch):
    """기본은 공인 IP 로 해석되게 하고, 필요한 테스트에서 덮어쓴다(실제 DNS 미사용)."""
    monkeypatch.setattr(http_mod.socket, "getaddrinfo", _fake_dns({}))


# --------------------------------------------------------------- 스킴·IP 차단
@pytest.mark.parametrize("url", [
    "file:///etc/passwd",
    "ftp://example.com/file.txt",
    "javascript:alert(1)",
    "data:text/html,hi",
    "",
])
def test_validate_url_rejects_non_http_schemes(url):
    with pytest.raises(FetchError) as exc:
        validate_url(url)
    assert "스킴" in str(exc.value) or "해석" in str(exc.value)


@pytest.mark.parametrize("url", [
    "http://localhost/",
    "http://localhost.:8080/",
    "http://127.0.0.1:5055/api/load",
    "http://[::1]/",
    "http://10.0.0.5/",
    "http://172.16.0.1/",
    "http://192.168.1.10/",
    "http://169.254.169.254/latest/meta-data/",
    "http://[::ffff:127.0.0.1]/",
    "http://0.0.0.0/",
])
def test_validate_url_blocks_loopback_private_linklocal(url):
    with pytest.raises(FetchError):
        validate_url(url)


def test_validate_url_blocks_hostname_resolving_to_private_ip(monkeypatch):
    monkeypatch.setattr(http_mod.socket, "getaddrinfo", _fake_dns({"rebind.example": "10.0.0.7"}))
    with pytest.raises(FetchError) as exc:
        validate_url("https://rebind.example/post")
    assert "차단" in str(exc.value)


def test_validate_url_blocks_metadata_hostname(monkeypatch):
    monkeypatch.setattr(
        http_mod.socket, "getaddrinfo",
        _fake_dns({"metadata.google.internal": "169.254.169.254"}),
    )
    with pytest.raises(FetchError):
        validate_url("http://metadata.google.internal/computeMetadata/v1/")


def test_validate_url_allows_public_host():
    assert validate_url("https://news.example.com/ai-agent-30") == "https://news.example.com/ai-agent-30"


# --------------------------------------------------------------- fetch 차단
def test_fetch_rejects_file_scheme_without_network(monkeypatch):
    def boom(*_a, **_kw):
        raise AssertionError("차단된 URL 은 네트워크로 나가면 안 된다")

    monkeypatch.setattr(http_mod, "_open_url", boom)
    resp = fetch("file:///etc/passwd")
    assert resp.status == 0 and not resp.ok
    assert "스킴" in resp.error


def test_fetch_rejects_loopback_without_network(monkeypatch):
    def boom(*_a, **_kw):
        raise AssertionError("차단된 URL 은 네트워크로 나가면 안 된다")

    monkeypatch.setattr(http_mod, "_open_url", boom)
    resp = fetch("http://127.0.0.1:5055/api/load")
    assert resp.status == 0
    assert "차단" in resp.error


# --------------------------------------------------------------- 리다이렉트 검증
def _req(url: str = "https://www.example.com/start", cookie: str = "") -> urllib.request.Request:
    headers = {"Cookie": cookie} if cookie else {}
    return urllib.request.Request(url, headers=headers)


def test_redirect_handler_blocks_private_target():
    handler = _SafeRedirectHandler(None)
    with pytest.raises(FetchError):
        handler.redirect_request(_req(), None, 302, "Found", {}, "http://169.254.169.254/latest/meta-data/")
    with pytest.raises(FetchError):
        handler.redirect_request(_req(), None, 302, "Found", {}, "http://127.0.0.1:5055/api/load")


def test_redirect_handler_blocks_file_target():
    handler = _SafeRedirectHandler(None)
    with pytest.raises(FetchError):
        handler.redirect_request(_req(), None, 302, "Found", {}, "file:///etc/passwd")


def test_redirect_handler_validates_public_redirect_and_drops_foreign_cookie():
    jar = ScopedCookies([
        CookieEntry(domain=".example.com", include_subdomains=True, path="/", secure=False,
                    name="sid", value="SECRET"),
    ])
    handler = _SafeRedirectHandler(jar)

    same = handler.redirect_request(_req(cookie="sid=SECRET"), None, 302, "Found", {},
                                    "https://news.example.com/next")
    assert dict(same.header_items()).get("Cookie") == "sid=SECRET"

    foreign = handler.redirect_request(_req(cookie="sid=SECRET"), None, 302, "Found", {},
                                       "https://www.other.com/next")
    assert not dict(foreign.header_items()).get("Cookie")


# --------------------------------------------------------------- 쿠키 도메인 필터
def test_parse_cookie_file_preserves_domain_and_filters_by_host(tmp_path: Path):
    cookie_file = tmp_path / "cookies.txt"
    cookie_file.write_text(
        "# Netscape HTTP Cookie File\n"
        ".example.com\tTRUE\t/\tFALSE\t0\texample_sid\tSECRET123\n"
        "#HttpOnly_.other.com\tTRUE\t/\tTRUE\t0\tother_sid\tOTHER456\n",
        encoding="utf-8",
    )
    parsed = parse_cookie_file(cookie_file)
    # 기존 dict 반환 호환
    assert isinstance(parsed, dict)
    assert parsed == {"example_sid": "SECRET123", "other_sid": "OTHER456"}

    assert cookie_header_for(parsed, "https://news.example.com/post") == "example_sid=SECRET123"
    assert cookie_header_for(parsed, "https://example.com/post") == "example_sid=SECRET123"
    assert cookie_header_for(parsed, "https://api.other.com/post") == "other_sid=OTHER456"
    assert cookie_header_for(parsed, "https://notexample.com/post") == ""
    assert cookie_header_for(parsed, "https://example.com.evil.com/post") == ""
    # secure 쿠키는 http 로 내려갈 때 붙이지 않는다
    assert cookie_header_for(parsed, "http://api.other.com/post") == ""


def test_fetch_attaches_only_domain_matching_cookie(monkeypatch):
    jar = ScopedCookies([
        CookieEntry(domain=".example.com", include_subdomains=True, path="/", secure=False,
                    name="example_sid", value="SECRET123"),
        CookieEntry(domain=".other.com", include_subdomains=True, path="/", secure=False,
                    name="other_sid", value="OTHER456"),
    ])
    seen: dict[str, str] = {}

    class FakeHeaders(dict):
        def get_content_charset(self):
            return "utf-8"

    class FakeResp:
        status = 200
        headers = FakeHeaders()

        def read(self, _n):
            return b"<html>ok</html>"

        def geturl(self):
            return seen.get("url", "")

        def __enter__(self):
            return self

        def __exit__(self, *_a):
            return False

    def fake_open(request, timeout, cookies=None):
        seen["url"] = request.full_url
        seen["cookie"] = request.get_header("Cookie") or ""
        return FakeResp()

    monkeypatch.setattr(http_mod, "_open_url", fake_open)
    resp = fetch("https://news.example.com/ai-agent-30", cookies=jar)
    assert resp.status == 200
    assert "example_sid=SECRET123" in seen["cookie"]
    assert "other_sid" not in seen["cookie"]

    resp2 = fetch("https://api.other.com/x", cookies=jar)
    assert resp2.status == 200
    assert "other_sid=OTHER456" in seen["cookie"]
    assert "example_sid" not in seen["cookie"]
