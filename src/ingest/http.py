"""HTTP 가져오기 — 표준 라이브러리만. 쿠키 파일(Netscape 형식)을 붙일 수 있다.

수집기는 네트워크를 직접 부르지 않고 이 모듈을 통해서만 나간다. 그래서 테스트에서는
`fetch` 하나만 바꿔 끼우면 네트워크 없이 모든 미디어 경로를 검증할 수 있다.

보안:
- `http`/`https` 스킴만 허용하고 `file://`·`ftp://` 등은 거부한다.
- 호스트를 DNS 로 해석해 루프백·사설·링크로컬(169.254.0.0/16 메타데이터 포함) 등
  공인(global) IP 가 아닌 주소는 차단한다. 리다이렉트 대상도 매번 같은 검사를 한다.
- 쿠키는 도메인 열을 보존해 요청 호스트와 일치(서브도메인 포함)할 때만 Cookie 헤더에 붙인다.
"""

from __future__ import annotations

import gzip
import ipaddress
import socket
import urllib.error
import urllib.request
import zlib
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

DEFAULT_UA = (
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/124.0 Safari/537.36 ConstitutionalCurator/1.0"
)

ALLOWED_SCHEMES = ("http", "https")


class FetchError(RuntimeError):
    def __init__(self, message: str, status: int = 0):
        super().__init__(message)
        self.status = status


@dataclass
class FetchResponse:
    url: str
    status: int
    text: str
    headers: dict[str, str] = field(default_factory=dict)
    final_url: str = ""
    error: str = ""

    @property
    def ok(self) -> bool:
        return 200 <= self.status < 400


# --------------------------------------------------------------------------- 쿠키(도메인 스코프)
@dataclass(frozen=True)
class CookieEntry:
    domain: str
    include_subdomains: bool
    path: str
    secure: bool
    name: str
    value: str


class ScopedCookies(dict):
    """`{name: value}` 하위호환 dict + 각 쿠키의 도메인·경로·secure 메타데이터(entries).

    기존 호출부는 `dict[str, str]` 그대로 쓸 수 있고(비교·순회 포함), `fetch` 는
    entries 를 보고 요청 호스트와 도메인이 맞는 쿠키만 Cookie 헤더에 붙인다.
    """

    def __init__(self, entries: list[CookieEntry] | None = None):
        super().__init__()
        self.entries: list[CookieEntry] = list(entries or [])
        for entry in self.entries:
            if entry.name:
                self[entry.name] = entry.value

    def pairs_for(self, url: str) -> list[tuple[str, str]]:
        parsed = urlsplit(url)
        host = (parsed.hostname or "").lower().rstrip(".")
        path = parsed.path or "/"
        scheme = (parsed.scheme or "").lower()
        pairs: list[tuple[str, str]] = []
        for entry in self.entries:
            if not entry.name:
                continue
            if not _domain_matches(entry.domain, host):
                continue
            if not _path_matches(entry.path, path):
                continue
            if entry.secure and scheme != "https":
                continue
            pairs.append((entry.name, entry.value))
        if not self.entries and self:  # 메타 없이 dict 로만 채운 경우(하위호환)
            pairs = list(self.items())
        return pairs


def _domain_matches(cookie_domain: str, host: str) -> bool:
    domain = (cookie_domain or "").strip().lower().lstrip(".").rstrip(".")
    host = (host or "").strip().lower().rstrip(".")
    if not domain or not host:
        return False
    return host == domain or host.endswith("." + domain)


def _path_matches(cookie_path: str, request_path: str) -> bool:
    cookie_path = cookie_path or "/"
    request_path = request_path or "/"
    if cookie_path == "/":
        return True
    base = cookie_path.rstrip("/")
    return request_path == base or request_path.startswith(base + "/")


def cookie_header_for(cookies: dict[str, str] | None, url: str) -> str:
    """요청 URL 에 붙일 Cookie 헤더 값. 도메인이 맞지 않는 쿠키는 뺀다."""
    if not cookies:
        return ""
    if isinstance(cookies, ScopedCookies):
        pairs = cookies.pairs_for(url)
    else:
        pairs = list(cookies.items())
    deduped: dict[str, str] = {}
    for name, value in pairs:
        deduped.setdefault(str(name), str(value))
    return "; ".join(f"{name}={value}" for name, value in deduped.items())


def parse_cookie_file(path: str | Path) -> dict[str, str]:
    """Netscape cookies.txt → 도메인 정보를 보존한 `{name: value}` 매핑(ScopedCookies).

    브라우저 확장으로 내려받은 쿠키 파일을 그대로 받는다. #HttpOnly_ 로 시작하는 줄도 읽는다.
    반환값은 dict 하위 클래스라 `== {"session": "..."}` 같은 기존 비교와 순회가 그대로 동작한다.
    """
    p = Path(path)
    if not p.exists():
        raise FetchError(f"쿠키 파일이 없습니다: {p}")
    entries: list[CookieEntry] = []
    for raw in p.read_text(encoding="utf-8", errors="replace").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") and not line.startswith("#HttpOnly_"):
            continue
        if line.startswith("#HttpOnly_"):
            line = line[len("#HttpOnly_"):]
        parts = line.split("\t")
        if len(parts) < 7:
            continue
        domain = parts[0].strip()
        include_subdomains = parts[1].strip().upper() == "TRUE" or domain.startswith(".")
        path_col = parts[2].strip() or "/"
        secure = parts[3].strip().upper() == "TRUE"
        name, value = parts[5].strip(), parts[6].strip()
        if name:
            entries.append(CookieEntry(
                domain=domain, include_subdomains=include_subdomains,
                path=path_col, secure=secure, name=name, value=value,
            ))
    return ScopedCookies(entries)


# --------------------------------------------------------------------------- URL 검증(SSRF 방어)
def _blocked_ip(ip: ipaddress._BaseAddress) -> bool:
    check = getattr(ip, "ipv4_mapped", None) or ip
    return not check.is_global


def resolve_host_ips(host: str, port: int) -> list[ipaddress._BaseAddress]:
    """호스트를 IP로 해석한다(IP 리터럴이면 그대로). 해석 결과가 없으면 FetchError."""
    literal = (host or "").strip().strip("[]").split("%")[0]
    try:
        return [ipaddress.ip_address(literal)]
    except ValueError:
        pass
    try:
        infos = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
    except OSError as exc:
        raise FetchError(f"호스트를 확인하지 못했습니다: {host} ({exc})") from exc
    ips: list[ipaddress._BaseAddress] = []
    for info in infos:
        addr = str(info[4][0]).split("%")[0]
        try:
            ips.append(ipaddress.ip_address(addr))
        except ValueError:
            continue
    if not ips:
        raise FetchError(f"호스트를 확인하지 못했습니다: {host}")
    return ips


def validate_url(url: str) -> str:
    """SSRF 방어 — http/https 이고 공인(global) IP 로만 해석되는 URL 인지 확인한다.

    통과하면 URL 을 그대로 돌려준다. 거부하면 FetchError 를 던진다.
    """
    raw = (url or "").strip()
    try:
        parsed = urlsplit(raw)
    except ValueError as exc:
        raise FetchError(f"URL 을 해석할 수 없습니다: {exc}") from exc
    scheme = (parsed.scheme or "").lower()
    if scheme not in ALLOWED_SCHEMES:
        raise FetchError(f"허용되지 않는 URL 스킴입니다: {scheme or '(없음)'} (http/https 만 허용)")
    host = (parsed.hostname or "").strip().lower().rstrip(".")
    if not host:
        raise FetchError("URL 에 호스트가 없습니다.")
    if host == "localhost" or host.endswith(".localhost"):
        raise FetchError(f"내부·사설 주소로 해석되는 호스트는 차단합니다: {host}")
    try:
        port = parsed.port or (443 if scheme == "https" else 80)
    except ValueError as exc:
        raise FetchError(f"URL 포트가 잘못되었습니다: {raw}") from exc
    for ip in resolve_host_ips(host, port):
        if _blocked_ip(ip):
            raise FetchError(f"내부·사설 주소로 해석되는 호스트는 차단합니다: {host} ({ip})")
    return raw


class _SafeRedirectHandler(urllib.request.HTTPRedirectHandler):
    """리다이렉트할 때마다 대상 URL 을 다시 검증하고, 호스트에 맞는 쿠키만 다시 붙인다."""

    def __init__(self, cookies: dict[str, str] | None = None):
        super().__init__()
        self.cookies = cookies

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        validate_url(newurl)
        new_req = super().redirect_request(req, fp, code, msg, headers, newurl)
        if new_req is not None:
            new_req.remove_header("Cookie")
            header = cookie_header_for(self.cookies, newurl)
            if header:
                new_req.add_unredirected_header("Cookie", header)
        return new_req


def _open_url(request: urllib.request.Request, timeout: float, cookies: dict[str, str] | None = None):
    """리다이렉트 검증 핸들러를 단 opener 로 요청한다(테스트에서 바꿔 끼울 수 있는 경계)."""
    opener = urllib.request.build_opener(_SafeRedirectHandler(cookies))
    return opener.open(request, timeout=timeout)


# --------------------------------------------------------------------------- 본문
def _decompress(body: bytes, encoding: str) -> bytes:
    enc = (encoding or "").lower()
    try:
        if "gzip" in enc:
            return gzip.decompress(body)
        if "deflate" in enc:
            return zlib.decompress(body)
    except Exception:
        return body
    return body


def fetch(
    url: str,
    *,
    cookies: dict[str, str] | None = None,
    timeout: float = 8.0,
    headers: dict[str, str] | None = None,
    max_bytes: int = 1_500_000,
) -> FetchResponse:
    """URL 하나를 가져온다. 실패·차단도 FetchResponse 로 돌려주고 예외를 밖으로 던지지 않는다."""
    try:
        validate_url(url)
    except FetchError as exc:
        return FetchResponse(url=url, status=0, text="", error=str(exc))

    req_headers = {
        "User-Agent": DEFAULT_UA,
        "Accept": "text/html,application/xhtml+xml,application/json;q=0.9,*/*;q=0.8",
        "Accept-Language": "ko-KR,ko;q=0.9,en;q=0.8",
        "Accept-Encoding": "gzip, deflate",
    }
    if headers:
        req_headers.update(headers)
    cookie_header = cookie_header_for(cookies, url)
    if cookie_header:
        req_headers["Cookie"] = cookie_header
    request = urllib.request.Request(url, headers=req_headers)
    try:
        with _open_url(request, timeout, cookies) as resp:
            raw = resp.read(max_bytes)
            body = _decompress(raw, resp.headers.get("Content-Encoding", ""))
            charset = resp.headers.get_content_charset() or "utf-8"
            text = body.decode(charset, errors="replace")
            return FetchResponse(
                url=url,
                status=int(resp.status),
                text=text,
                headers={k.lower(): v for k, v in resp.headers.items()},
                final_url=resp.geturl(),
            )
    except urllib.error.HTTPError as exc:
        detail = ""
        try:
            detail = exc.read(400).decode("utf-8", errors="replace")
        except Exception:
            detail = ""
        return FetchResponse(url=url, status=int(exc.code), text=detail,
                             headers={k.lower(): v for k, v in (exc.headers or {}).items()},
                             error=f"HTTP {exc.code}")
    except Exception as exc:  # 타임아웃·DNS·TLS·리다이렉트 차단 등
        return FetchResponse(url=url, status=0, text="", error=f"{type(exc).__name__}: {exc}")


def fetch_json(url: str, **kwargs: Any) -> tuple[dict[str, Any] | None, FetchResponse]:
    import json

    resp = fetch(url, headers={"Accept": "application/vnd.github+json"}, **kwargs)
    if not resp.ok:
        return None, resp
    try:
        return json.loads(resp.text), resp
    except Exception:
        return None, resp
