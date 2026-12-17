"""미디어별 수집기 — 웹/GitHub/Threads/YouTube.

각 수집기는 `Extracted` 하나를 돌려준다. 네트워크는 `http.fetch` 로만 나가므로
테스트에서는 그 함수만 바꿔 끼운다.
"""

from __future__ import annotations

import html as html_lib
import json
import os
import re
import shutil
import subprocess
import tempfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable
from urllib.parse import parse_qs, urlparse

from .http import FetchResponse, fetch

MEDIA_WEB = "web"
MEDIA_GITHUB = "github"
MEDIA_THREADS = "threads"
MEDIA_YOUTUBE = "youtube"
MEDIA_UNKNOWN = "unknown"

LOGIN_MARKERS = (
    "로그인이 필요",
    "로그인 후 이용",
    "sign in to continue",
    "log in to continue",
    "login required",
    "you must be logged in",
    "please log in",
    "enable javascript and cookies",
    "계속하려면 로그인",
)
BLOCK_STATUS = (401, 403, 429, 451)


@dataclass
class Extracted:
    media: str
    title: str = ""
    body: str = ""
    published_at: str = ""
    site: str = ""
    canonical: str = ""
    complete: bool = True
    method: str = ""
    status: str = "OK"
    reason: str = ""
    needs_stt: bool = False
    audio_url: str = ""
    meta: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "media": self.media,
            "title": self.title,
            "body": self.body,
            "published_at": self.published_at,
            "site": self.site,
            "canonical": self.canonical,
            "complete": self.complete,
            "method": self.method,
            "status": self.status,
            "reason": self.reason,
            "needs_stt": self.needs_stt,
            "meta": self.meta,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "Extracted":
        return cls(**{k: data.get(k) for k in (
            "media", "title", "body", "published_at", "site", "canonical", "complete",
            "method", "status", "reason", "needs_stt",
        ) if k in data}, meta=data.get("meta") or {}, audio_url=data.get("audio_url") or "")


# --------------------------------------------------------------------------- 감지
def detect_media(url: str) -> str:
    host = (urlparse(url).netloc or "").lower()
    if host in {"youtu.be", "m.youtube.com", "music.youtube.com"} or "youtube.com" in host:
        return MEDIA_YOUTUBE
    if "github.com" in host:
        return MEDIA_GITHUB
    if "threads.net" in host or "threads.com" in host:
        return MEDIA_THREADS
    if host:
        return MEDIA_WEB
    return MEDIA_UNKNOWN


# --------------------------------------------------------------------------- HTML 유틸
def _meta(html: str, *keys: str) -> str:
    for key in keys:
        pattern = re.compile(
            r'<meta[^>]+(?:property|name)\s*=\s*["\']' + re.escape(key) + r'["\'][^>]*content\s*=\s*["\']([^"\']*)["\']',
            re.I,
        )
        found = pattern.search(html)
        if found:
            return html_lib.unescape(found.group(1)).strip()
        pattern2 = re.compile(
            r'<meta[^>]+content\s*=\s*["\']([^"\']*)["\'][^>]*(?:property|name)\s*=\s*["\']'
            + re.escape(key) + r'["\']',
            re.I,
        )
        found2 = pattern2.search(html)
        if found2:
            return html_lib.unescape(found2.group(1)).strip()
    return ""


def _title(html: str) -> str:
    og = _meta(html, "og:title", "twitter:title")
    if og:
        return og
    found = re.search(r"(?is)<title[^>]*>(.*?)</title>", html)
    if found:
        return re.sub(r"\s+", " ", html_lib.unescape(re.sub(r"(?s)<[^>]+>", " ", found.group(1)))).strip()
    return ""


def _canonical(html: str) -> str:
    found = re.search(r'(?is)<link[^>]+rel=["\']canonical["\'][^>]+href=["\']([^"\']+)["\']', html)
    return found.group(1).strip() if found else ""


def strip_html(html: str) -> str:
    """스크립트·스타일·내비게이션을 걷어 내고 본문 텍스트만 남긴다."""
    text = re.sub(r"(?is)<(script|style|noscript|svg|template|iframe)[^>]*>.*?</\1>", " ", html)
    text = re.sub(r"(?is)<!--.*?-->", " ", text)
    text = re.sub(r"(?is)<(nav|header|footer|aside)[^>]*>.*?</\1>", " ", text)
    text = re.sub(r"(?i)<br\s*/?>", "\n", text)
    text = re.sub(r"(?i)</(p|div|li|h[1-6]|article|section|tr)>", "\n", text)
    text = re.sub(r"(?s)<[^>]+>", " ", text)
    text = html_lib.unescape(text)
    lines = [re.sub(r"[ \t\u00a0]+", " ", line).strip() for line in text.splitlines()]
    kept = [line for line in lines if len(line) >= 2]
    return "\n".join(kept).strip()


def main_text(html: str) -> str:
    """`<article>` > `<main>` > og:description > 전체 본문 순으로 본문을 고른다."""
    for pattern in (r"(?is)<article[^>]*>(.*?)</article>", r"(?is)<main[^>]*>(.*?)</main>"):
        found = re.search(pattern, html)
        if found:
            body = strip_html(found.group(1))
            if len(body) >= 200:
                return body
    body = strip_html(html)
    if not body:
        return _meta(html, "og:description", "description")
    return body


def looks_blocked(resp: FetchResponse) -> bool:
    if resp.status in BLOCK_STATUS:
        return True
    lowered = (resp.text or "")[:20000].lower()
    if any(marker in lowered for marker in LOGIN_MARKERS):
        return True
    title = _title(resp.text or "").lower()
    return title in {"login", "로그인", "sign in", "log in"}


def _published(html: str) -> str:
    raw = _meta(html, "article:published_time", "og:article:published_time",
                "published_time", "datePublished", "date")
    if not raw:
        found = re.search(r'"datePublished"\s*:\s*"([^"]+)"', html)
        raw = found.group(1) if found else ""
    m = re.match(r"(\d{4})-(\d{2})-(\d{2})", raw or "")
    return f"{m.group(1)}-{m.group(2)}-{m.group(3)}" if m else ""


# --------------------------------------------------------------------------- 웹
def extract_web(url: str, resp: FetchResponse, *, cookies: dict[str, str] | None = None) -> Extracted:
    if looks_blocked(resp):
        return Extracted(
            media=MEDIA_WEB, site=urlparse(url).netloc, status="FETCH_BLOCKED",
            reason="로그인 벽 또는 차단(쿠키 없이 접근). --cookies 로 쿠키를 주거나 본문을 직접 붙여 넣으세요.",
            complete=False, method="html",
        )
    html = resp.text or ""
    title = _title(html)
    body = main_text(html)
    desc = _meta(html, "og:description", "description")
    complete = True
    reason = ""
    if len(body) < 200:
        # 본문이 지나치게 짧으면 JS 렌더링·"더 보기" 가능성 → 잘림으로 표시
        complete = False
        reason = "본문이 짧습니다(JS 렌더링 또는 '더 보기' 잘림 가능)."
        if desc and len(desc) > len(body):
            body = desc
    return Extracted(
        media=MEDIA_WEB, title=title, body=body, published_at=_published(html),
        site=urlparse(url).netloc, canonical=_canonical(html) or url,
        complete=complete, method="html_meta", reason=reason,
        meta={"description": desc, "status": resp.status, "chars": len(body)},
    )


# --------------------------------------------------------------------------- GitHub
_GITHUB_PATTERNS = (
    re.compile(r"github\.com/(?P<owner>[\w.-]+)/(?P<repo>[\w.-]+)/issues/(?P<num>\d+)"),
    re.compile(r"github\.com/(?P<owner>[\w.-]+)/(?P<repo>[\w.-]+)/pull/(?P<num>\d+)"),
)


def _github_api(url: str) -> dict[str, Any] | None:
    for pattern in _GITHUB_PATTERNS:
        m = pattern.search(url)
        if not m:
            continue
        kind = "issues" if "/issues/" in url else "pulls"
        api = f"https://api.github.com/repos/{m.group('owner')}/{m.group('repo')}/{kind}/{m.group('num')}"
        resp = fetch(api, headers={"Accept": "application/vnd.github+json"})
        if resp.ok:
            try:
                return json.loads(resp.text)
            except Exception:
                return None
        return {"_error": resp.error or f"HTTP {resp.status}"}
    m = re.search(r"github\.com/(?P<owner>[\w.-]+)/(?P<repo>[\w.-]+)", url)
    if m:
        api = f"https://api.github.com/repos/{m.group('owner')}/{m.group('repo')}"
        resp = fetch(api, headers={"Accept": "application/vnd.github+json"})
        if resp.ok:
            try:
                return {"_repo": json.loads(resp.text), "_owner": m.group("owner"), "_repo_name": m.group("repo")}
            except Exception:
                return None
        return {"_error": resp.error or f"HTTP {resp.status}"}
    return None


def _github_readme(owner: str, repo: str) -> str:
    resp = fetch(
        f"https://api.github.com/repos/{owner}/{repo}/readme",
        headers={"Accept": "application/vnd.github.raw"},
    )
    return resp.text if resp.ok else ""


def extract_github(url: str, resp: FetchResponse | None = None, *, cookies: dict[str, str] | None = None) -> Extracted:
    data = _github_api(url)
    if data and data.get("_repo"):
        repo = data["_repo"]
        owner, name = data.get("_owner", ""), data.get("_repo_name", "")
        readme = _github_readme(owner, name)
        body = "\n".join(
            part for part in (
                repo.get("description") or "",
                f"Language: {repo.get('language') or '-'} · Stars: {repo.get('stargazers_count', 0)} "
                f"· Issues: {repo.get('open_issues_count', 0)}",
                readme[:6000],
            ) if part
        )
        return Extracted(
            media=MEDIA_GITHUB, title=f"{owner}/{name}", body=body,
            published_at=(repo.get("created_at") or "")[:10],
            site="github.com", canonical=repo.get("html_url") or url,
            complete=bool(readme), method="github_api_repo",
            reason="" if readme else "README 를 읽지 못했습니다.",
            meta={"stars": repo.get("stargazers_count"), "language": repo.get("language")},
        )
    if data and data.get("title"):
        body_parts = [data.get("body") or ""]
        labels = [str(lbl.get("name")) for lbl in data.get("labels") or [] if isinstance(lbl, dict)]
        if labels:
            body_parts.append("labels: " + ", ".join(labels))
        return Extracted(
            media=MEDIA_GITHUB, title=str(data.get("title")), body="\n\n".join(p for p in body_parts if p),
            published_at=(data.get("created_at") or "")[:10], site="github.com",
            canonical=data.get("html_url") or url, complete=bool(data.get("body")),
            method="github_api_issue",
            meta={"state": data.get("state"), "labels": labels, "comments": data.get("comments")},
        )
    if data and data.get("_error"):
        # API 한도·차단 → HTML 폴백
        if resp is not None and resp.ok and not looks_blocked(resp):
            fallback = extract_web(url, resp, cookies=cookies)
            fallback.media = MEDIA_GITHUB
            fallback.method = "github_html_fallback"
            fallback.reason = f"GitHub API 실패({data['_error']}) → HTML 폴백"
            return fallback
        return Extracted(
            media=MEDIA_GITHUB, site="github.com", status="FETCH_BLOCKED",
            reason=f"GitHub API 를 쓰지 못했습니다({data['_error']}). 잠시 뒤 재시도하거나 본문을 붙여 넣으세요.",
            complete=False, method="github_api",
        )
    return Extracted(media=MEDIA_GITHUB, site="github.com", status="FETCH_FAILED",
                     reason="GitHub 대상이 아닙니다.", complete=False, method="github_api")


# --------------------------------------------------------------------------- Threads / SNS
_THREADS_TEXT_RE = re.compile(r'"text"\s*:\s*"((?:[^"\\]|\\.){20,4000})"')
_TRUNCATION_MARKERS = ("더 보기", "more", "…더", "see more")


def extract_threads(url: str, resp: FetchResponse, *, cookies: dict[str, str] | None = None) -> Extracted:
    if looks_blocked(resp):
        return Extracted(
            media=MEDIA_THREADS, site=urlparse(url).netloc, status="FETCH_BLOCKED",
            reason="Threads 가 로그인·차단으로 막혔습니다. --cookies 로 쿠키를 주거나 본문을 직접 붙여 넣으세요.",
            complete=False, method="embedded_json",
        )
    html = resp.text or ""
    texts: list[str] = []
    for raw in _THREADS_TEXT_RE.findall(html):
        try:
            value = json.loads(f'"{raw}"')
        except Exception:
            value = raw
        value = value.strip()
        if len(value) >= 20 and value not in texts:
            texts.append(value)
    desc = _meta(html, "og:description", "description")
    if desc and desc not in texts:
        texts.insert(0, desc)
    body = "\n\n".join(texts)
    title = _meta(html, "og:title", "twitter:title") or (texts[0][:80] if texts else "")
    lowered = body.lower()
    complete = not any(marker in lowered for marker in _TRUNCATION_MARKERS)
    reason = "" if complete else "본문이 '더 보기'로 잘렸습니다(전체 글은 로그인 필요)."
    return Extracted(
        media=MEDIA_THREADS, title=title, body=body, published_at=_published(html),
        site=urlparse(url).netloc, canonical=_canonical(html) or url,
        complete=complete, method="embedded_json", reason=reason,
        meta={"parts": len(texts), "status": resp.status},
    )


# --------------------------------------------------------------------------- YouTube
_CAPTION_LANG_PRIORITY = ("ko", "ko-KR", "en", "en-US")

# Gemini `file_data.file_uri` 로 YouTube URL 을 직접 인식하는 경로(실측: 2026-12-17).
# yt-dlp·deno 가 없는 환경에서도 무자막 영상을 처리한다.
FILE_DATA_MIME = "video/*"
FILE_DATA_MODELS = ("gemini-3.1-flash-lite", "gemini-flash-lite-latest", "gemini-3-flash-preview")
FILE_DATA_PROMPT = (
    "이 유튜브 영상의 말을 받아쓰기 하듯 한국어로 옮기고, 이어서 핵심을 요약하라.\n"
    "1) 화자 구분 없이 문단으로 정리한 전사문. 들리지 않는 말은 [불명]으로 적는다.\n"
    "2) 빈 줄 하나 뒤에 '핵심 요약' 한 줄을 두고, 영상의 주장·근거·수치를 '- ' 목록 3~5줄로 적는다.\n"
    "3) 판단에 필요한 화면 글자가 있으면 [화면] 표시로 짧게 적는다.\n"
    "전사와 요약을 섞지 말고, 영상에 없는 내용을 만들지 마라."
)


def _video_id(url: str) -> str:
    parsed = urlparse(url)
    if parsed.netloc.endswith("youtu.be"):
        return parsed.path.strip("/").split("/")[0]
    query = parse_qs(parsed.query)
    if query.get("v"):
        return query["v"][0]
    m = re.search(r"/(?:embed|shorts|live)/([\w-]{6,})", parsed.path)
    return m.group(1) if m else ""


def _player_response(html: str) -> dict[str, Any]:
    for marker in ("ytInitialPlayerResponse = ", 'window["ytInitialPlayerResponse"] = '):
        idx = html.find(marker)
        if idx == -1:
            continue
        start = html.find("{", idx)
        depth = 0
        for i in range(start, len(html)):
            ch = html[i]
            if ch == "{":
                depth += 1
            elif ch == "}":
                depth -= 1
                if depth == 0:
                    try:
                        return json.loads(html[start : i + 1])
                    except Exception:
                        break
    return {}


def _timedtext_text(payload: str) -> str:
    """timedtext XML/JSON3 응답 → 평문 자막."""
    payload = payload.strip()
    if payload.startswith("{"):
        try:
            data = json.loads(payload)
            events = data.get("events") or []
            chunks = ["".join(str(seg.get("utf8", "")) for seg in ev.get("segs") or []) for ev in events]
            return re.sub(r"\s+", " ", " ".join(chunks)).strip()
        except Exception:
            return ""
    texts = re.findall(r"(?is)<text[^>]*>(.*?)</text>", payload)
    cleaned = [html_lib.unescape(re.sub(r"(?s)<[^>]+>", "", t)).replace("\n", " ") for t in texts]
    return re.sub(r"\s+", " ", " ".join(cleaned)).strip()


def youtube_transcript(video_id: str) -> tuple[str, str, dict[str, Any]]:
    """(자막 텍스트, 방식, 메타). 자막이 없으면 ("", "", 메타) 를 돌려준다.

    메타에는 실패 원인을 남기는 `page_status`·`page_error`·`caption_tracks` 가 들어간다
    (PC 에서 무자막·차단을 구분해 안내하기 위한 것).
    """
    resp = fetch(f"https://www.youtube.com/watch?v={video_id}&hl=ko", timeout=8.0)
    if not resp.ok:
        return "", "", {"video_id": video_id, "status": resp.status, "error": resp.error,
                          "page_status": resp.status, "page_error": resp.error or "유튜브 페이지를 읽지 못했습니다",
                          "caption_tracks": 0}
    html = resp.text or ""
    player = _player_response(html)
    details = (player.get("videoDetails") or {})
    micro = ((player.get("microformat") or {}).get("playerMicroformatRenderer") or {})
    meta = {
        "video_id": video_id,
        "title": details.get("title") or _meta(html, "og:title"),
        "author": details.get("author"),
        "published_at": (micro.get("publishDate") or micro.get("uploadDate") or "")[:10],
        "length_seconds": details.get("lengthSeconds"),
        "manual": False,
        "page_status": resp.status,
        "page_error": "",
    }
    tracks = (((player.get("captions") or {}).get("playerCaptionsTracklistRenderer") or {})
              .get("captionTracks") or [])
    meta["caption_tracks"] = len(tracks)
    if not tracks:
        return "", "", meta
    tracks_sorted = sorted(
        tracks,
        key=lambda t: _CAPTION_LANG_PRIORITY.index(t.get("languageCode"))
        if t.get("languageCode") in _CAPTION_LANG_PRIORITY else 99,
    )
    for track in tracks_sorted:
        base = track.get("baseUrl") or ""
        if not base:
            continue
        caption_resp = fetch(base + "&fmt=json3" if "fmt=" not in base else base, timeout=8.0)
        text = _timedtext_text(caption_resp.text or "")
        if text:
            meta["caption_lang"] = track.get("languageCode")
            meta["manual"] = bool(track.get("isTranslatable") is False or track.get("kind") != "asr")
            method = "youtube_manual_captions" if meta["manual"] else "youtube_auto_captions"
            return text, method, meta
    return "", "", meta


def youtube_transcript_api_text(video_id: str, languages: tuple[str, ...] = ("ko", "en")) -> tuple[str, str]:
    """`youtube-transcript-api` 가 설치돼 있으면 그 경로로 자막을 받는다. (자막, 오류문).

    설치돼 있지 않으면 오류문에 `미설치` 를 남긴다 — PC 진단에서 "왜 이 단계를 건너뛰었는지"를 보여 준다.
    패키지 버전에 따라 API 모양이 달라(list[dict] / FetchedTranscript) 둘 다 받는다.
    """
    try:  # 선택 의존성 — 없으면 다음 단계(HTML 자막 파싱)로 넘어간다
        from youtube_transcript_api import YouTubeTranscriptApi  # type: ignore
    except Exception:
        return "", "youtube-transcript-api 미설치"
    try:
        if hasattr(YouTubeTranscriptApi, "get_transcript"):  # 0.6.x 이하
            rows = YouTubeTranscriptApi.get_transcript(video_id, languages=list(languages))
        else:  # 1.x — 인스턴스 API
            fetched = YouTubeTranscriptApi().fetch(video_id, languages=list(languages))
            rows = getattr(fetched, "snippets", None) or list(fetched)
        pieces: list[str] = []
        for row in rows if isinstance(rows, (list, tuple)) else []:
            if isinstance(row, dict):
                pieces.append(str(row.get("text") or ""))
            else:
                pieces.append(str(getattr(row, "text", "") or ""))
        text = re.sub(r"\s+", " ", " ".join(pieces)).strip()
        return (text, "") if text else ("", "자막이 비어 있습니다")
    except Exception as exc:  # TranscriptsDisabled·NoTranscriptFound·차단 등
        return "", f"{type(exc).__name__}: {str(exc)[:120]}"


def build_file_data_request(
    url: str,
    model: str,
    prompt: str = FILE_DATA_PROMPT,
    *,
    temperature: float = 0.0,
    max_tokens: int = 8192,
) -> tuple[str, dict[str, Any]]:
    """Gemini `generateContent` 요청 주소·본문 — YouTube URL 을 `file_data.file_uri` 로 직접 넘긴다.

    자막도 오디오 추출도 없이 영상 자체를 입력으로 주는 경로라, 요청 모양이 곧 기능이다.
    테스트는 이 함수가 만드는 페이로드를 그대로 검사한다.
    """
    endpoint = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
    body: dict[str, Any] = {
        "contents": [
            {
                "role": "user",
                "parts": [
                    {"text": prompt},
                    {"file_data": {"mime_type": FILE_DATA_MIME, "file_uri": url}},
                ],
            }
        ],
        "generationConfig": {"temperature": temperature, "maxOutputTokens": max_tokens},
    }
    return endpoint, body


def gemini_file_data(url: str, api_key: str | None = None, *, timeout: float = 120.0) -> tuple[str, str]:
    """무자막 YouTube URL → Gemini 가 영상에서 직접 전사·요약한 본문. (본문, 사용 모델).

    키가 없으면 ("", "") 이다. 429·5xx 는 다음 모델로 넘기고, 그 밖의 4xx(비공개·연령 제한·길이 제한)는
    모델을 바꿔도 같으므로 즉시 포기한다. 네트워크 함수는 테스트에서 이 함수만 바꿔 끼운다.
    """
    import urllib.error
    import urllib.request

    key = (api_key or os.getenv("GOOGLE_API_KEY") or "").strip()
    if not key:
        return "", ""
    for model in FILE_DATA_MODELS:
        endpoint, body = build_file_data_request(url, model)
        request = urllib.request.Request(
            f"{endpoint}?key={key}",
            data=json.dumps(body).encode("utf-8"),
            headers={"Content-Type": "application/json"},
        )
        try:
            with urllib.request.urlopen(request, timeout=timeout) as resp:
                data = json.load(resp)
        except urllib.error.HTTPError as exc:
            if exc.code in (429, 500, 502, 503, 504):
                continue
            break
        except Exception:
            continue
        candidate = (data.get("candidates") or [{}])[0]
        text = "".join(
            str(p.get("text", "")) for p in ((candidate.get("content") or {}).get("parts") or [])
        ).strip()
        if text:
            return text, model
    return "", ""


def find_ytdlp() -> str | None:
    """yt-dlp 실행 경로. PATH 뿐 아니라 현재 파이썬 환경(venv)의 bin 도 본다."""
    import sys

    found = shutil.which("yt-dlp") or shutil.which("youtube-dl")
    if found:
        return found
    candidate = Path(sys.executable).parent / "yt-dlp"
    if candidate.exists():
        return str(candidate)
    try:  # 모듈로 설치돼 있으면 `python -m yt_dlp`
        import importlib.util

        if importlib.util.find_spec("yt_dlp"):
            return f"{sys.executable} -m yt_dlp"
    except Exception:
        return None
    return None


def download_audio(url: str, workdir: str | None = None, timeout: float = 60.0) -> tuple[str, str]:
    """yt-dlp 로 오디오만 추출. (파일 경로, 오류문). yt-dlp 가 없으면 ("", "yt-dlp 없음")."""
    binary = find_ytdlp()
    if not binary:
        return "", "yt-dlp 없음(설치하면 무자막 영상도 오디오 전사로 넘어갑니다)"
    target_dir = Path(workdir or tempfile.mkdtemp(prefix="cca-audio-"))
    target_dir.mkdir(parents=True, exist_ok=True)
    out_tpl = str(target_dir / "audio.%(ext)s")
    prefix = binary.split() if " " in binary else [binary]
    cmd = prefix + ["-x", "--audio-format", "mp3", "--audio-quality", "5", "-o", out_tpl, url]
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
    except Exception as exc:
        return "", f"yt-dlp 실행 실패: {exc}"
    if proc.returncode != 0:
        return "", f"yt-dlp 실패: {(proc.stderr or '')[:200]}"
    files = sorted(target_dir.glob("audio.*"))
    return (str(files[0]), "") if files else ("", "yt-dlp 결과 파일 없음")


def _diag_line(steps: list[dict[str, Any]]) -> str:
    """단계별 진단을 한 줄로 — PC 에서 "어디서 막혔는지"를 바로 읽게 한다."""
    label = {
        "youtube_transcript_api": "youtube-transcript-api",
        "youtube_web_page": "유튜브 페이지 자막",
        "gemini_file_data": "Gemini 영상 직접 인식",
        "ytdlp": "yt-dlp 오디오",
    }
    bits = []
    for step in steps:
        name = label.get(str(step.get("step")), str(step.get("step")))
        if step.get("ok"):
            bits.append(f"{name} O")
        else:
            detail = str(step.get("detail") or "실패").strip()
            bits.append(f"{name} X({detail})")
    return " · ".join(bits)


def extract_youtube(
    url: str,
    *,
    cookies: dict[str, str] | None = None,
    with_audio: bool = True,
    file_data_key: str | None = None,
    file_data_timeout: float = 120.0,
) -> Extracted:
    """자막(youtube-transcript-api → HTML 파싱) → Gemini `file_data` → yt-dlp 오디오 순으로 시도한다.

    각 단계의 성패를 `meta["diagnostics"]` 에 남기고, 실패 사유(reason)에도 단계별로 적어
    PC 에서 "자막 없음 / 패키지 미설치 / 키 미설정 / 시간 초과 / yt-dlp 차단"을 구분할 수 있게 한다.
    """
    video_id = _video_id(url)
    if not video_id:
        return Extracted(media=MEDIA_YOUTUBE, status="FETCH_FAILED",
                         reason="YouTube 영상 id 를 찾지 못했습니다.", method="youtube", complete=False)

    steps: list[dict[str, Any]] = []
    # 1) youtube-transcript-api 가 있으면 먼저 (설치돼 있을 때만)
    api_text, api_err = youtube_transcript_api_text(video_id)
    steps.append({"step": "youtube_transcript_api", "ok": bool(api_text), "detail": api_err or "자막 O"})

    # 2) 유튜브 페이지 자막 트랙(제목·발행일도 여기서 얻는다)
    transcript, method, meta = youtube_transcript(video_id)
    steps.append({
        "step": "youtube_web_page", "ok": bool(transcript),
        "detail": ("자막 " + str(meta.get("caption_lang") or "")) if transcript
        else (meta.get("page_error") or f"자막 트랙 {int(meta.get('caption_tracks') or 0)}개"),
        "page_status": meta.get("page_status"),
    })
    if not transcript and api_text:
        transcript, method = api_text, "youtube_transcript_api"
        meta["caption_lang"] = meta.get("caption_lang") or "api"
    if transcript:
        meta["diagnostics"] = steps
        return Extracted(
            media=MEDIA_YOUTUBE, title=meta.get("title") or f"YouTube {video_id}",
            body=transcript, published_at=meta.get("published_at") or "",
            site="youtube.com", canonical=f"https://www.youtube.com/watch?v={video_id}",
            complete=True, method=method, meta=meta,
        )

    # 3) 자막이 없으면 영상 자체를 Gemini 로 넘겨 본다(설치 의존 없음) — 키가 있을 때만.
    key = (file_data_key or os.getenv("GOOGLE_API_KEY") or "").strip()
    if key:
        body, model = gemini_file_data(url, file_data_key, timeout=file_data_timeout)
        steps.append({
            "step": "gemini_file_data", "ok": bool(body),
            "detail": f"모델 {model}" if body else f"직접 인식도 실패(시간 초과 {file_data_timeout:g}초·비공개·연령 제한·길이 제한 중 하나)",
        })
        if body:
            meta.update({"file_data_model": model, "file_data_uri": url, "diagnostics": steps})
            return Extracted(
                media=MEDIA_YOUTUBE, title=meta.get("title") or f"YouTube {video_id}",
                body=body, published_at=meta.get("published_at") or "", site="youtube.com",
                canonical=f"https://www.youtube.com/watch?v={video_id}", complete=True,
                method=f"youtube_file_data({model})",
                reason="자막이 없어 Gemini 가 영상에서 직접 전사·요약했습니다.", meta=meta,
            )
    else:
        steps.append({"step": "gemini_file_data", "ok": False, "detail": "GOOGLE_API_KEY 없음"})

    # 4) yt-dlp 오디오 추출 — 먼저 시도하고, 실패했을 때만 설치 여부를 보아 "미설치"와 "실행 실패(차단)"를 가른다.
    if with_audio:
        path, err = download_audio(url)
        if not path and not find_ytdlp():
            err = "yt-dlp 미설치"
        steps.append({"step": "ytdlp", "ok": bool(path), "detail": "" if path else (err or "오디오 추출 실패")})
        if path:
            meta["diagnostics"] = steps
            return Extracted(
                media=MEDIA_YOUTUBE, title=meta.get("title") or f"YouTube {video_id}",
                body="", published_at=meta.get("published_at") or "", site="youtube.com",
                canonical=f"https://www.youtube.com/watch?v={video_id}", complete=False,
                method="youtube_audio_stt_pending", needs_stt=True, audio_url=path,
                reason="자막이 없어 오디오를 추출했습니다. Gemini 전사(STT)로 넘깁니다.", meta=meta,
            )
    else:
        steps.append({"step": "ytdlp", "ok": False, "detail": "--no-audio 로 건너뜀"})

    meta["diagnostics"] = steps
    reason = "자막을 얻지 못했습니다 — " + _diag_line(steps) + ". 본문을 붙여 넣거나 `--stt`(+GOOGLE_API_KEY)로 다시 시도하세요."
    return Extracted(
        media=MEDIA_YOUTUBE, title=meta.get("title") or f"YouTube {video_id}",
        body="", published_at=meta.get("published_at") or "", site="youtube.com",
        canonical=f"https://www.youtube.com/watch?v={video_id}", complete=False,
        method="youtube_no_captions", reason=reason, meta=meta,
    )


EXTRACTORS: dict[str, Callable[..., Extracted]] = {
    MEDIA_WEB: extract_web,
    MEDIA_GITHUB: extract_github,
    MEDIA_THREADS: extract_threads,
}
