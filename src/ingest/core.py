"""수집 오케스트레이션 — 캐시 저장·오프라인 재현·표준 이벤트 변환·오디오 전사."""

from __future__ import annotations

import base64
import hashlib
import json
import os
import re
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

from . import adapters
from .adapters import Extracted, detect_media
from .http import FetchError, fetch, parse_cookie_file

OK = "OK"
FETCH_BLOCKED = "FETCH_BLOCKED"
FETCH_FAILED = "FETCH_FAILED"
NEEDS_STT = "NEEDS_STT"
OFFLINE_CACHE_MISS = "OFFLINE_CACHE_MISS"

# 오디오 전사에 쓰는 Gemini 모델(실측: 2026-12-17, mini-app/app.py 체인과 같은 순서)
STT_MODELS = ("gemini-flash-lite-latest", "gemini-3.1-flash-lite", "gemini-3-flash-preview")

TAG_HINTS: dict[str, tuple[str, ...]] = {
    "agent_productivity": ("생산성", "개발자", "코딩", "developer", "productivity"),
    "ai_control": ("통제", "안전", "정렬", "alignment", "safety", "guardrail"),
    "measurement": ("측정", "실험", "rct", "벤치마크", "지표", "metric"),
    "ai_evolution": ("진화", "능력", "벤치마크", "capability", "model release"),
    "labor_order": ("일자리", "고용", "노동", "job", "employment", "layoff"),
    "patent": ("특허", "청구항", "patent", "claim"),
    "privacy": ("프라이버시", "개인정보", "privacy", "gdpr"),
    "startup": ("스타트업", "투자", "펀딩", "startup", "funding"),
    "policy": ("규제", "법안", "정책", "regulation", "policy", "bill"),
}


class IngestError(RuntimeError):
    pass


def _now() -> str:
    return datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")


@dataclass
class IngestResult:
    url: str
    media: str
    status: str
    title: str = ""
    body: str = ""
    published_at: str = ""
    source: str = ""
    complete: bool = False
    method: str = ""
    reason: str = ""
    fetched_at: str = ""
    from_cache: bool = False
    cache_path: str = ""
    meta: dict[str, Any] = field(default_factory=dict)

    @property
    def ok(self) -> bool:
        return self.status == OK and bool(self.body.strip())

    def to_dict(self) -> dict[str, Any]:
        return {
            "url": self.url, "media": self.media, "status": self.status, "title": self.title,
            "body": self.body, "published_at": self.published_at, "source": self.source,
            "complete": self.complete, "method": self.method, "reason": self.reason,
            "fetched_at": self.fetched_at, "from_cache": self.from_cache,
            "cache_path": self.cache_path, "meta": self.meta,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "IngestResult":
        data = dict(data or {})
        data.pop("ok", None)
        meta = data.pop("meta", {}) or {}
        known = {k: v for k, v in data.items() if k in cls.__dataclass_fields__}
        return cls(**known, meta=meta)


# --------------------------------------------------------------------------- 캐시
def cache_key(url: str) -> str:
    return hashlib.sha1(url.strip().encode("utf-8")).hexdigest()[:16]


def cache_dir(root: Path | str) -> Path:
    path = Path(root) / "data" / "ingest_cache"
    path.mkdir(parents=True, exist_ok=True)
    return path


def cache_path(root: Path | str, url: str) -> Path:
    return cache_dir(root) / f"{cache_key(url)}.json"


def save_cache(root: Path | str, result: IngestResult) -> Path:
    path = cache_path(root, result.url)
    payload = {
        "url": result.url,
        "cached_at": _now(),
        "media": result.media,
        "fetched_at": result.fetched_at,
        "status": result.status,
        "method": result.method,
        "complete": result.complete,
        "from_cache": False,
        "cache_path": str(path),
        "title": result.title,
        "body": result.body,
        "published_at": result.published_at,
        "source": result.source,
        "reason": result.reason,
        "meta": result.meta,
    }
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return path


def load_cache(root: Path | str, url: str) -> IngestResult | None:
    path = cache_path(root, url)
    if not path.exists():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return None
    result = IngestResult.from_dict(data)
    result.from_cache = True
    result.cache_path = str(path)
    return result


# --------------------------------------------------------------------------- 태그
def derive_tags(text: str, limit: int = 4) -> list[str]:
    lowered = (text or "").lower()
    scores: dict[str, int] = {}
    for tag, words in TAG_HINTS.items():
        hits = sum(lowered.count(word.lower()) for word in words)
        if hits:
            scores[tag] = hits
    ranked = sorted(scores.items(), key=lambda kv: (-kv[1], kv[0]))
    tags = [tag for tag, _ in ranked[:limit]]
    return tags or ["ai_general"]


# --------------------------------------------------------------------------- 오디오 전사
def transcribe_audio(audio_path: str, api_key: str | None = None, timeout: float = 60.0) -> tuple[str, str]:
    """Gemini 멀티모달 오디오 전사. (전사문, 사용 모델). 키가 없으면 ("", "")."""
    import urllib.error
    import urllib.request

    key = (api_key or os.getenv("GOOGLE_API_KEY") or "").strip()
    if not key:
        return "", ""
    path = Path(audio_path)
    if not path.exists():
        return "", ""
    raw = base64.b64encode(path.read_bytes()).decode("ascii")
    mime = "audio/mpeg" if path.suffix.lower() in {".mp3", ".m4a"} else "audio/ogg"
    prompt = (
        "이 오디오는 한국어 유튜브 영상의 소리다. 들리는 말을 받아쓰기 하듯 그대로 옮겨라. "
        "화자 구분 없이 문단으로 정리하고, 들리지 않는 부분은 [불명]으로 적어라. 요약하지 말고 전사만 하라."
    )
    body = {
        "contents": [{"role": "user", "parts": [
            {"text": prompt},
            {"inline_data": {"mime_type": mime, "data": raw}},
        ]}],
        "generationConfig": {"temperature": 0.0, "maxOutputTokens": 8192},
    }
    for model in STT_MODELS:
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={key}"
        request = urllib.request.Request(
            url, data=json.dumps(body).encode(), headers={"Content-Type": "application/json"}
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
        text = "".join(str(p.get("text", "")) for p in ((candidate.get("content") or {}).get("parts") or [])).strip()
        if text:
            return text, model
    return "", ""


# --------------------------------------------------------------------------- 수집
def _extract(
    url: str,
    media: str,
    *,
    cookies: dict[str, str] | None = None,
    with_audio: bool = True,
    api_key: str | None = None,
    file_data_timeout: float = 120.0,
) -> Extracted:
    if media == adapters.MEDIA_YOUTUBE:
        return adapters.extract_youtube(
            url, cookies=cookies, with_audio=with_audio,
            file_data_key=api_key, file_data_timeout=file_data_timeout,
        )
    resp = fetch(url, cookies=cookies)
    from .geeknews import is_topic, extract_topic
    if is_topic(url):
        return extract_topic(url, resp)
    if media == adapters.MEDIA_GITHUB:
        return adapters.extract_github(url, resp, cookies=cookies)
    if media == adapters.MEDIA_THREADS:
        return adapters.extract_threads(url, resp, cookies=cookies)
    if not resp.ok and resp.status == 0:
        return Extracted(
            media=media, site=urlparse(url).netloc, status=FETCH_FAILED,
            reason=f"가져오지 못했습니다({resp.error}). 주소를 확인하거나 본문을 붙여 넣으세요.",
        )
    return adapters.extract_web(url, resp, cookies=cookies)


def ingest_url(
    root: Path | str,
    url: str,
    *,
    offline: bool = False,
    cookies_path: str | None = None,
    with_audio: bool = True,
    stt: bool = False,
    api_key: str | None = None,
    use_cache: bool = True,
    file_data_timeout: float = 120.0,
) -> IngestResult:
    """URL 한 줄 → 수집 결과(캐시 포함). 네트워크·로그인 벽 실패도 상태값으로 돌려준다."""
    url = (url or "").strip()
    if not re.match(r"^https?://", url):
        raise IngestError("http(s):// 로 시작하는 URL 이 필요합니다.")
    media = detect_media(url)

    if offline:
        cached = load_cache(root, url)
        if cached is None:
            return IngestResult(
                url=url, media=media, status=OFFLINE_CACHE_MISS,
                reason="오프라인 모드인데 이 URL 의 캐시가 없습니다. 먼저 온라인으로 한 번 수집하세요.",
                fetched_at=_now(), method="cache", complete=False,
            )
        return cached

    if use_cache:
        cached = load_cache(root, url)
        if cached is not None and cached.status == OK:
            return cached

    cookies: dict[str, str] | None = None
    if cookies_path:
        try:
            cookies = parse_cookie_file(cookies_path)
        except FetchError as exc:
            return IngestResult(url=url, media=media, status=FETCH_BLOCKED,
                                reason=str(exc), fetched_at=_now(), method="cookies", complete=False)

    extracted = _extract(
        url, media, cookies=cookies, with_audio=with_audio,
        api_key=api_key, file_data_timeout=file_data_timeout,
    )

    if extracted.needs_stt and extracted.audio_url:
        transcript, model = transcribe_audio(extracted.audio_url, api_key) if stt else ("", "")
        if transcript:
            extracted.body = transcript
            extracted.complete = True
            extracted.method = f"youtube_audio_stt({model})"
            extracted.reason = "자막이 없어 오디오를 Gemini 로 전사했습니다."
            extracted.needs_stt = False
        else:
            extracted.status = NEEDS_STT
            diag = extracted.meta.get("diagnostics") if isinstance(extracted.meta, dict) else None
            step_note = ""
            if diag:
                step_note = " 단계: " + " · ".join(
                    f"{d.get('step')}={'O' if d.get('ok') else 'X'}" for d in diag if isinstance(d, dict)
                )
            extracted.reason = (
                "자막이 없어 오디오만 추출했습니다(--stt 를 켜고 GOOGLE_API_KEY 로 전사하거나 본문을 붙여 넣으세요)."
                if not stt else "오디오 전사(STT)에 실패했습니다. 본문을 붙여 넣으세요."
            ) + step_note

    status = extracted.status if extracted.status in {
        OK, FETCH_BLOCKED, FETCH_FAILED, NEEDS_STT
    } else (OK if extracted.body.strip() else FETCH_FAILED)
    if status == OK and not extracted.body.strip():
        status = FETCH_FAILED
        extracted.reason = extracted.reason or "본문을 얻지 못했습니다(자막·본문 없음)."

    result = IngestResult(
        url=url,
        media=extracted.media or media,
        status=status,
        title=extracted.title,
        body=extracted.body,
        published_at=extracted.published_at,
        source=extracted.site or urlparse(url).netloc,
        complete=bool(extracted.complete and extracted.body.strip()),
        method=extracted.method,
        reason=extracted.reason,
        fetched_at=_now(),
        meta={**extracted.meta, "canonical": extracted.canonical},
    )
    if result.status in (OK, NEEDS_STT) and result.body.strip():
        result.cache_path = str(save_cache(root, result))
    return result


# --------------------------------------------------------------------------- 이벤트 변환
def to_event(
    result: IngestResult,
    *,
    event_id: str | None = None,
    tags: list[str] | None = None,
    request_line: str = "",
    type_: str = "article",
) -> dict[str, Any]:
    """수집 결과 → `data/README.md` 의 표준 이벤트 JSON."""
    body = result.body.strip()
    title = result.title.strip() or (body[:70].strip() + ("…" if len(body) > 70 else ""))
    if not event_id:
        slug = re.sub(r"[^a-z0-9]+", "-", urlparse(result.url).netloc.lower()).strip("-") or "url"
        event_id = f"EV-ING-{cache_key(result.url)[:8]}"
    return {
        "event_id": event_id,
        "type": type_,
        "title": title[:200],
        "source": result.source or urlparse(result.url).netloc,
        "source_url": result.url,
        "published_at": result.published_at or datetime.now().date().isoformat(),
        "body": body,
        "tags": tags or derive_tags(f"{title}\n{body}"),
        "claims": [],
        "facts": [],
        "counterargument": {"text": "", "coverage": "missing"},
        "synthetic": False,
        # 수집 메타 — 재현·심사에서 "어떻게 가져왔는지"를 남긴다
        "fetch_status": result.status,
        "fetch_method": result.method,
        "complete": bool(result.complete),
        "fetched_at": result.fetched_at,
        "fetch_from_cache": bool(result.from_cache),
        "fetch_media": result.media,
        "fetch_note": result.reason,
        "fetch_diagnostics": result.meta.get("diagnostics") or [],
        "source_hash": "sha256:" + hashlib.sha256(f"{title}\n{body}".encode("utf-8")).hexdigest()[:32],
    }


def append_event(root: Path | str, event: dict[str, Any], filename: str = "events_ingested.jsonl") -> Path:
    path = Path(root) / "data" / filename
    with path.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(event, ensure_ascii=False) + "\n")
    return path


def summary(result: IngestResult) -> str:
    label = {
        OK: "OK", FETCH_BLOCKED: "FETCH_BLOCKED", FETCH_FAILED: "FETCH_FAILED",
        NEEDS_STT: "NEEDS_STT", OFFLINE_CACHE_MISS: "OFFLINE_CACHE_MISS",
    }.get(result.status, result.status)
    bits = [f"{label}", f"{result.media}", result.method or "-"]
    if result.from_cache:
        bits.append("cache")
    if not result.complete:
        bits.append("complete=false")
    line = " · ".join(bits)
    if result.reason:
        line += f" — {result.reason}"
    return line
