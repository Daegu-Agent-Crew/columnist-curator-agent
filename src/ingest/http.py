"""HTTP 가져오기 — 표준 라이브러리만. 쿠키 파일(Netscape 형식)을 붙일 수 있다.

수집기는 네트워크를 직접 부르지 않고 이 모듈을 통해서만 나간다. 그래서 테스트에서는
`fetch` 하나만 바꿔 끼우면 네트워크 없이 모든 미디어 경로를 검증할 수 있다.
"""

from __future__ import annotations

import gzip
import urllib.error
import urllib.request
import zlib
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

DEFAULT_UA = (
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/124.0 Safari/537.36 ConstitutionalCurator/1.0"
)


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


def parse_cookie_file(path: str | Path) -> dict[str, str]:
    """Netscape cookies.txt → {name: value}.

    브라우저 확장으로 내려받은 쿠키 파일을 그대로 받는다. #HttpOnly_ 로 시작하는 줄도 읽는다.
    """
    cookies: dict[str, str] = {}
    p = Path(path)
    if not p.exists():
        raise FetchError(f"쿠키 파일이 없습니다: {p}")
    for raw in p.read_text(encoding="utf-8", errors="replace").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") and not line.startswith("#HttpOnly_"):
            continue
        if line.startswith("#HttpOnly_"):
            line = line[len("#HttpOnly_"):]
        parts = line.split("\t")
        if len(parts) < 7:
            continue
        name, value = parts[5].strip(), parts[6].strip()
        if name:
            cookies[name] = value
    return cookies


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
    """URL 하나를 가져온다. 실패도 FetchResponse 로 돌려주고 예외를 밖으로 던지지 않는다."""
    req_headers = {
        "User-Agent": DEFAULT_UA,
        "Accept": "text/html,application/xhtml+xml,application/json;q=0.9,*/*;q=0.8",
        "Accept-Language": "ko-KR,ko;q=0.9,en;q=0.8",
        "Accept-Encoding": "gzip, deflate",
    }
    if headers:
        req_headers.update(headers)
    if cookies:
        req_headers["Cookie"] = "; ".join(f"{k}={v}" for k, v in cookies.items())
    request = urllib.request.Request(url, headers=req_headers)
    try:
        with urllib.request.urlopen(request, timeout=timeout) as resp:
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
    except Exception as exc:  # 타임아웃·DNS·TLS 등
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
