"""미디어별 수집기 — 웹/GitHub/Threads/YouTube.

각 수집기는 `Extracted` 하나를 돌려준다. 네트워크는 `http.fetch` 로만 나가므로
테스트에서는 그 함수만 바꿔 끼운다.
"""

from __future__ import annotations

import html as html_lib
import json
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
    """(자막 텍스트, 방식, 메타). 자막이 없으면 ("", "", 메타) 를 돌려준다."""
    resp = fetch(f"https://www.youtube.com/watch?v={video_id}&hl=ko", timeout=8.0)
    if not resp.ok:
        return "", "", {"status": resp.status, "error": resp.error}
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
    }
    tracks = (((player.get("captions") or {}).get("playerCaptionsTracklistRenderer") or {})
              .get("captionTracks") or [])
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


def extract_youtube(url: str, *, cookies: dict[str, str] | None = None, with_audio: bool = True) -> Extracted:
    video_id = _video_id(url)
    if not video_id:
        return Extracted(media=MEDIA_YOUTUBE, status="FETCH_FAILED",
                         reason="YouTube 영상 id 를 찾지 못했습니다.", method="youtube", complete=False)
    transcript, method, meta = youtube_transcript(video_id)
    if transcript:
        return Extracted(
            media=MEDIA_YOUTUBE, title=meta.get("title") or f"YouTube {video_id}",
            body=transcript, published_at=meta.get("published_at") or "",
            site="youtube.com", canonical=f"https://www.youtube.com/watch?v={video_id}",
            complete=True, method=method, meta=meta,
        )
    if with_audio:
        path, err = download_audio(url)
        if path:
            return Extracted(
                media=MEDIA_YOUTUBE, title=meta.get("title") or f"YouTube {video_id}",
                body="", published_at=meta.get("published_at") or "", site="youtube.com",
                canonical=f"https://www.youtube.com/watch?v={video_id}", complete=False,
                method="youtube_audio_stt_pending", needs_stt=True, audio_url=path,
                reason="자막이 없어 오디오를 추출했습니다. Gemini 전사(STT)로 넘깁니다.", meta=meta,
            )
        reason = "자막이 없고 오디오 전사도 불가능합니다. " + err
    else:
        reason = "자막이 없습니다."
    return Extracted(
        media=MEDIA_YOUTUBE, title=meta.get("title") or f"YouTube {video_id}",
        body="", published_at=meta.get("published_at") or "", site="youtube.com",
        canonical=f"https://www.youtube.com/watch?v={video_id}", complete=False,
        method="youtube_no_captions", reason=reason + " 본문을 붙여 넣거나 CLI 로 --stt 와 함께 다시 시도하세요.",
        meta=meta,
    )


EXTRACTORS: dict[str, Callable[..., Extracted]] = {
    MEDIA_WEB: extract_web,
    MEDIA_GITHUB: extract_github,
    MEDIA_THREADS: extract_threads,
}
