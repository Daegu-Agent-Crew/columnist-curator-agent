"""글감 출처 자동 수집 — `curator collect`.

`config/sources.yaml` 에 켜 둔 출처(RSS·Atom·웹 목록·GitHub)에서 새 항목만 골라
표준 이벤트(`data/README.md`)로 `data/events_collected.jsonl` 에 적재한다.

비용 원칙
- 기본(그리고 API 키가 없을 때)은 **무료 경로**다. 피드·본문 수집 + 1차 코드 검사(린트·중복)까지만
  하고 `미판정(UNJUDGED)` 으로 남긴다. Gemini 무료 티어(20건/일)를 쓰지 않는다.
- `--ai` 와 GOOGLE_API_KEY 가 있을 때만 상위 N건을 Gemini 로 판정해 `ADOPT`/`SILENT` 를 붙인다.

중복 제거
- `data/` 의 모든 JSONL 이벤트·원장(`source_url`, 제목, `source_hash`)과
  `state/collect_seen.json`(지난 수집 기록)을 합쳐 URL·제목·본문 해시로 비교한다.
- CI 는 `data/events_collected.jsonl` 을 커밋하므로 실행 사이의 중복도 이 파일로 유지된다.

네트워크는 `src.ingest.http.fetch` 로만 나간다. 테스트는 `fetch_items`/`judge` 인자를 바꿔 끼운다.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from pathlib import Path
from typing import Any, Callable, Iterable
from urllib.parse import parse_qsl, urlencode, urljoin, urlparse, urlunparse

import yaml

from . import adapters
from .core import IngestResult, append_event, derive_tags, ingest_url, to_event
from .http import fetch

SOURCES_FILE = "config/sources.yaml"
COLLECTED_FILE = "events_collected.jsonl"
SEEN_FILE = "collect_seen.json"
LAST_RUN_FILE = "collect_last.json"

UNJUDGED = "UNJUDGED"
ADOPT = "ADOPT"
SILENT = "SILENT"

DEFAULT_LIMIT = 5
DEFAULT_TIMEOUT = 12.0

# 무료 한도 보호 — 한 실행에서 AI 로 판정하는 최대 건수(--ai 일 때도 상한)
AI_MAX_PER_RUN = 10
AI_MODELS = ("gemini-flash-lite-latest", "gemini-3.1-flash-lite", "gemini-3-flash-preview")
AI_PROMPT = (
    "너는 한국어 주간 칼럼의 글감을 고르는 편집자다. 아래 글감을 읽고, 칼럼 한 편의 재료로 "
    "쓸 만한지 판정하라. 기준은 (1) 검증 가능한 사실·수치·실명이 있는가, (2) 이미 흔한 이야기를 "
    "반복하지 않는가, (3) 독자에게 판단의 근거가 되는가.\n"
    'JSON 한 줄로만 답하라: {"verdict":"ADOPT 또는 SILENT","reason":"한국어 한 문장"}'
)

_TRACKING_PREFIXES = ("utm_", "fbclid", "gclid", "ref", "source")
_TITLE_STRIP = re.compile(r"[\s\W_]+")


class SourcesError(RuntimeError):
    pass


# --------------------------------------------------------------------------- 설정
def sources_path(root: Path | str) -> Path:
    return Path(root) / SOURCES_FILE


def _now() -> str:
    return datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")


def _normalize_source(raw: dict[str, Any], defaults: dict[str, Any]) -> dict[str, Any]:
    source = dict(raw or {})
    source_id = str(source.get("id") or source.get("name") or "").strip()
    if not source_id:
        raise SourcesError("출처에 id 가 없습니다.")
    source["id"] = source_id
    source["name"] = str(source.get("name") or source_id)
    source["type"] = str(source.get("type") or "rss").strip().lower()
    source["url"] = str(source.get("url") or "").strip()
    source["site"] = str(source.get("site") or urlparse(source["url"]).netloc or source_id)
    source["enabled"] = bool(source.get("enabled", True))
    try:
        source["limit"] = int(source.get("limit") or defaults.get("limit") or DEFAULT_LIMIT)
    except (TypeError, ValueError):
        source["limit"] = DEFAULT_LIMIT
    source["schedule"] = str(source.get("schedule") or defaults.get("schedule") or "")
    return source


def load_config(root: Path | str) -> dict[str, Any]:
    """sources.yaml 을 읽어 {defaults, sources[]} 로 정규화한다. 파일이 없으면 빈 목록."""
    path = sources_path(root)
    if not path.exists():
        return {"defaults": {"limit": DEFAULT_LIMIT, "schedule": "", "timeout": DEFAULT_TIMEOUT},
                "sources": [], "path": str(path), "exists": False}
    data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    if not isinstance(data, dict):
        raise SourcesError(f"{SOURCES_FILE} 형식이 잘못되었습니다(맵이어야 합니다).")
    defaults = dict(data.get("defaults") or {})
    defaults.setdefault("limit", DEFAULT_LIMIT)
    defaults.setdefault("schedule", "")
    defaults.setdefault("timeout", DEFAULT_TIMEOUT)
    sources = [_normalize_source(s, defaults) for s in (data.get("sources") or []) if isinstance(s, dict)]
    return {"defaults": defaults, "sources": sources, "path": str(path), "exists": True}


def enabled_sources(root: Path | str) -> list[dict[str, Any]]:
    return [s for s in load_config(root)["sources"] if s["enabled"]]


_ID_BLOCK = re.compile(r"(?ms)^(?P<indent>[ \t]*)-\s*id:\s*(?P<id>[^\s#]+)[ \t]*$")


def set_enabled(root: Path | str, source_id: str, enabled: bool) -> dict[str, Any]:
    """`enabled` 한 줄만 바꾼다(주석·순서 보존). 바뀐 출처 설정을 돌려준다."""
    cfg = load_config(root)
    known = {s["id"]: s for s in cfg["sources"]}
    if source_id not in known:
        raise SourcesError(f"출처 '{source_id}' 가 {SOURCES_FILE} 에 없습니다.")
    path = sources_path(root)
    text = path.read_text(encoding="utf-8")
    value = "true" if enabled else "false"
    changed = False
    for match in _ID_BLOCK.finditer(text):
        if match.group("id") != source_id:
            continue
        start = match.end()
        next_block = _ID_BLOCK.search(text, start)
        end = next_block.start() if next_block else len(text)
        block = text[start:end]
        if re.search(r"(?m)^[ \t]*enabled\s*:", block):
            block = re.sub(r"(?m)^([ \t]*enabled\s*:)[ \t]*\S*[ \t]*$", rf"\1 {value}", block, count=1)
        else:
            block = f"\n{match.group('indent')}  enabled: {value}" + block
        text = text[:start] + block + text[end:]
        changed = True
        break
    if not changed:
        raise SourcesError(f"출처 '{source_id}' 블록을 찾지 못했습니다.")
    parsed = yaml.safe_load(text) or {}
    path.write_text(text, encoding="utf-8")
    defaults = dict(parsed.get("defaults") or {})
    for raw in parsed.get("sources") or []:
        if isinstance(raw, dict) and str(raw.get("id")) == source_id:
            return _normalize_source(raw, defaults)
    return {**known[source_id], "enabled": enabled}


def format_schedule_kst(schedule: str, defaults_schedule: str = "") -> str:
    """sources.yaml 의 cron 표기를 사람이 읽는 문장으로. 이 파일의 표기는 KST 기준이다.

    (`.github/workflows/collect.yml` 은 같은 시각을 UTC 로 옮겨 `0 22 * * *` 로 돌린다.)
    해석 못 하면 원문 그대로.
    """
    expr = (schedule or defaults_schedule or "").strip()
    parts = expr.split()
    if len(parts) != 5:
        return expr or "(없음)"
    minute, hour = parts[0], parts[1]
    if not (minute.isdigit() and hour.isdigit()):
        return expr
    return f"매일 {int(hour):02d}:{int(minute):02d} KST"


# --------------------------------------------------------------------------- 피드 파싱
def _strip_ns(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def _text_of(el: ET.Element | None) -> str:
    if el is None:
        return ""
    return re.sub(r"\s+", " ", "".join(el.itertext())).strip()


def _link_of(el: ET.Element) -> str:
    fallback = ""
    for child in list(el):
        name = _strip_ns(child.tag)
        if name != "link":
            continue
        href = (child.get("href") or "").strip()
        rel = (child.get("rel") or "alternate").strip()
        if href and rel == "alternate":
            return href
        if href and not fallback:
            fallback = href
        text = (child.text or "").strip()
        if text.startswith("http"):
            return text
    return fallback


def _date_of(el: ET.Element) -> str:
    for child in list(el):
        if _strip_ns(child.tag) in {"pubDate", "published", "updated", "date", "created"}:
            raw = _text_of(child)
            if not raw:
                continue
            iso = re.match(r"(\d{4})-(\d{2})-(\d{2})", raw)
            if iso:
                return iso.group(0)
            try:
                return parsedate_to_datetime(raw).date().isoformat()
            except Exception:
                continue
    return ""


def _summary_of(el: ET.Element) -> str:
    for child in list(el):
        if _strip_ns(child.tag) in {"description", "summary", "content", "encoded"}:
            text = _text_of(child)
            if text:
                return adapters.strip_html(text) if "<" in text else text
    return ""


def parse_feed(xml_text: str, *, base_url: str = "", limit: int | None = None) -> list[dict[str, Any]]:
    """RSS 2.0 / Atom 피드 → [{id,title,url,summary,published_at}]. 형식이 아니면 빈 목록."""
    text = (xml_text or "").strip()
    if not text:
        return []
    try:
        root = ET.fromstring(text)
    except ET.ParseError:
        return []
    items: list[dict[str, Any]] = []
    seen: set[str] = set()
    for el in root.iter():
        if _strip_ns(el.tag) not in {"item", "entry"}:
            continue
        title = _text_of(next((c for c in list(el) if _strip_ns(c.tag) == "title"), None))
        link = _link_of(el)
        if link and base_url:
            link = urljoin(base_url, link)
        guid_el = next((c for c in list(el) if _strip_ns(c.tag) in {"guid", "id"}), None)
        item_id = _text_of(guid_el) or link or title
        if not title and not link:
            continue
        key = (link or title).strip()
        if key in seen:
            continue
        seen.add(key)
        items.append({
            "id": item_id,
            "title": title,
            "url": link,
            "summary": _summary_of(el),
            "published_at": _date_of(el),
        })
        if limit and len(items) >= limit:
            break
    return items


_A_RE = re.compile(r'(?is)<a\s[^>]*href=["\']([^"\'#]+)["\'][^>]*>(.*?)</a>')


def parse_html_list(html: str, *, base_url: str = "", limit: int | None = None) -> list[dict[str, Any]]:
    """목록 페이지 → 링크 제목 목록. 제목이 짧은 내비게이션 링크는 뺀다."""
    host = urlparse(base_url).netloc
    items: list[dict[str, Any]] = []
    seen: set[str] = set()
    for href, inner in _A_RE.findall(html or ""):
        title = adapters.strip_html(inner)
        title = re.sub(r"\s+", " ", title).strip()
        if len(title) < 12:
            continue
        url = urljoin(base_url, href.strip())
        if not url.startswith("http"):
            continue
        if host and urlparse(url).netloc and urlparse(url).netloc != host:
            continue
        if url in seen:
            continue
        seen.add(url)
        items.append({"id": url, "title": title, "url": url, "summary": "", "published_at": ""})
        if limit and len(items) >= limit:
            break
    return items


def feed_cache_path(root: Path | str, source: dict[str, Any]) -> Path:
    return Path(root) / "data" / "ingest_cache" / "feeds" / f"{source['id']}.xml"


def _github_feed(source: dict[str, Any], timeout: float) -> tuple[list[dict[str, Any]], str]:
    match = re.search(r"github\.com/([\w.-]+)/([\w.-]+)", source.get("url") or "")
    if not match:
        return [], "GitHub 출처 주소에서 owner/repo 를 찾지 못했습니다."
    owner, repo = match.group(1), match.group(2)
    api = f"https://api.github.com/repos/{owner}/{repo}/issues?state=all&per_page=20"
    resp = fetch(api, timeout=timeout, headers={"Accept": "application/vnd.github+json"})
    if not resp.ok:
        return [], f"GitHub API 실패(HTTP {resp.status}). 잠시 뒤 다시 시도하세요."
    try:
        rows = json.loads(resp.text)
    except Exception:
        return [], "GitHub 응답을 해석하지 못했습니다."
    items: list[dict[str, Any]] = []
    for row in rows if isinstance(rows, list) else []:
        if not isinstance(row, dict):
            continue
        items.append({
            "id": str(row.get("id") or row.get("html_url") or ""),
            "title": str(row.get("title") or ""),
            "url": str(row.get("html_url") or ""),
            "summary": str(row.get("body") or "")[:2000],
            "published_at": str(row.get("created_at") or "")[:10],
        })
    return items, ""


def fetch_feed(
    source: dict[str, Any],
    *,
    offline: bool = False,
    root: Path | str | None = None,
    timeout: float | None = None,
) -> tuple[list[dict[str, Any]], str]:
    """출처 하나 → (항목 목록, 오류문). 실패해도 예외를 던지지 않는다."""
    limit = int(source.get("limit") or DEFAULT_LIMIT)
    stype = str(source.get("type") or "rss").lower()
    cache = feed_cache_path(root, source) if root else None
    if offline:
        if cache and cache.exists():
            text = cache.read_text(encoding="utf-8", errors="replace")
            items = parse_feed(text, base_url=source["url"], limit=limit) or parse_html_list(
                text, base_url=source["url"], limit=limit
            )
            return items, ""
        return [], "오프라인인데 저장된 피드가 없습니다(온라인에서 한 번 받아 두세요)."
    want = float(timeout or DEFAULT_TIMEOUT)
    if stype == "github":
        return _github_feed(source, want)
    resp = fetch(
        source["url"],
        timeout=want,
        headers={"Accept": "application/rss+xml, application/atom+xml, application/xml;q=0.9, text/html;q=0.8"},
    )
    if not resp.ok:
        return [], f"피드를 가져오지 못했습니다(HTTP {resp.status or '-'} {resp.error}).".strip()
    text = resp.text or ""
    if cache:
        cache.parent.mkdir(parents=True, exist_ok=True)
        cache.write_text(text, encoding="utf-8")
    items = parse_feed(text, base_url=source["url"], limit=limit)
    if not items:
        items = parse_html_list(text, base_url=source["url"], limit=limit)
    if not items:
        return [], "피드에서 항목을 찾지 못했습니다(형식 확인 필요)."
    return items, ""


# --------------------------------------------------------------------------- 중복
def normalize_url(url: str) -> str:
    parsed = urlparse((url or "").strip())
    query = [(k, v) for k, v in parse_qsl(parsed.query, keep_blank_values=True)
             if not k.lower().startswith(_TRACKING_PREFIXES)]
    path = parsed.path.rstrip("/") or "/"
    return urlunparse((parsed.scheme.lower(), parsed.netloc.lower(), path, "", urlencode(query), ""))


def normalize_title(title: str) -> str:
    return _TITLE_STRIP.sub("", (title or "").lower())[:120]


def _content_hash(title: str, body: str) -> str:
    raw = f"{(title or '').strip()}\n{(body or '').strip()}"
    return "sha256:" + hashlib.sha256(raw.encode("utf-8")).hexdigest()[:32]


def _read_jsonl(path: Path) -> Iterable[dict[str, Any]]:
    if not path.exists():
        return []
    rows = []
    for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            row = json.loads(line)
        except json.JSONDecodeError:
            continue
        if isinstance(row, dict):
            rows.append(row)
    return rows


def known_index(root: Path | str) -> dict[str, str]:
    """이미 본 글감의 지문 → 어디서 봤는지. 키: `url:`·`title:`·`hash:`."""
    index: dict[str, str] = {}
    data_dir = Path(root) / "data"
    for path in sorted(data_dir.glob("*.jsonl")):
        for row in _read_jsonl(path):
            label = f"{path.name}"
            url = str(row.get("source_url") or "")
            if url:
                index.setdefault("url:" + normalize_url(url), label)
            title = normalize_title(str(row.get("title") or ""))
            if title:
                index.setdefault("title:" + title, label)
            digest = str(row.get("source_hash") or "")
            if digest:
                index.setdefault("hash:" + digest, label)
    seen_path = Path(root) / "state" / SEEN_FILE
    if seen_path.exists():
        try:
            seen = json.loads(seen_path.read_text(encoding="utf-8")) or {}
        except json.JSONDecodeError:
            seen = {}
        for key, value in seen.items():
            index.setdefault(key, "지난 수집")
            if isinstance(value, dict) and value.get("title"):
                index.setdefault("title:" + normalize_title(str(value["title"])), "지난 수집")
    return index


def duplicate_of(item: dict[str, Any], index: dict[str, str], body: str = "") -> str:
    for key in (
        "url:" + normalize_url(item.get("url") or ""),
        "title:" + normalize_title(item.get("title") or ""),
        "hash:" + _content_hash(item.get("title") or "", body or item.get("summary") or ""),
    ):
        if len(key.split(":", 1)[1]) and key in index:
            return index[key]
    return ""


def _save_seen(root: Path | str, entries: dict[str, dict[str, Any]]) -> None:
    if not entries:
        return
    path = Path(root) / "state" / SEEN_FILE
    path.parent.mkdir(parents=True, exist_ok=True)
    try:
        current = json.loads(path.read_text(encoding="utf-8")) or {}
    except (FileNotFoundError, json.JSONDecodeError):
        current = {}
    current.update(entries)
    path.write_text(json.dumps(current, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def last_run(root: Path | str) -> dict[str, Any]:
    path = Path(root) / "state" / LAST_RUN_FILE
    if not path.exists():
        return {}
    try:
        return json.loads(path.read_text(encoding="utf-8")) or {}
    except json.JSONDecodeError:
        return {}


def _save_last_run(root: Path | str, report: dict[str, Any]) -> None:
    path = Path(root) / "state" / LAST_RUN_FILE
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


# --------------------------------------------------------------------------- AI 판정
def judge_with_gemini(event: dict[str, Any], api_key: str | None = None,
                      *, timeout: float = 20.0) -> tuple[str, str, str]:
    """(판정, 사유, 사용 모델). 키가 없거나 실패하면 ("", "", ""). 네트워크 경계 — 테스트는 이 함수를 바꾼다."""
    import urllib.error
    import urllib.request

    key = (api_key or os.getenv("GOOGLE_API_KEY") or "").strip()
    if not key:
        return "", "", ""
    excerpt = (event.get("body") or "")[:4000]
    prompt = f"{AI_PROMPT}\n\n제목: {event.get('title', '')}\n출처: {event.get('source', '')}\n본문:\n{excerpt}"
    body = {
        "contents": [{"role": "user", "parts": [{"text": prompt}]}],
        "generationConfig": {"temperature": 0.0, "maxOutputTokens": 512},
    }
    for model in AI_MODELS:
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={key}"
        request = urllib.request.Request(
            url, data=json.dumps(body).encode("utf-8"), headers={"Content-Type": "application/json"}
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
        match = re.search(r"\{.*\}", text, re.S)
        if not match:
            continue
        try:
            out = json.loads(match.group(0))
        except json.JSONDecodeError:
            continue
        verdict = str(out.get("verdict") or "").strip().upper()
        reason = str(out.get("reason") or "").strip()
        if verdict in {ADOPT, SILENT}:
            return verdict, reason, model
    return "", "", ""


# --------------------------------------------------------------------------- 수집
def _feed_result(source: dict[str, Any], item: dict[str, Any], reason: str) -> IngestResult:
    return IngestResult(
        url=item.get("url") or "",
        media=adapters.detect_media(item.get("url") or "") if item.get("url") else adapters.MEDIA_WEB,
        status="FETCH_FAILED",
        title=item.get("title") or "",
        body=item.get("summary") or "",
        published_at=item.get("published_at") or "",
        source=source.get("site") or urlparse(item.get("url") or "").netloc,
        complete=False,
        method="feed_summary",
        reason=reason,
        fetched_at=_now(),
    )


def _lint_gate(text: str) -> dict[str, Any]:
    from ..gates.linter import lint

    report = lint(text, ())
    return {
        "phase": "phase1",
        "has_evidence": report.has_evidence,
        "evidence_strength": report.evidence_strength,
        "years": len(report.years),
        "figures": len(report.figures),
        "orgs": len(report.orgs),
        "cliche_hits": report.cliche_hits,
        "hype_hits": report.hype_hits,
        "banned_hits": report.banned_hits,
        "contrast_count": report.contrast_count,
    }


def _collect_one(
    root: Path | str,
    source: dict[str, Any],
    item: dict[str, Any],
    *,
    offline: bool,
    timeout: float,
) -> dict[str, Any]:
    url = normalize_url((item.get("url") or "").strip()) or (item.get("url") or "").strip()
    reason = ""
    ing: IngestResult
    if url:
        try:
            ing = ingest_url(root, url, offline=offline, with_audio=False, stt=False,
                             use_cache=True, file_data_timeout=min(20.0, timeout))
        except Exception as exc:  # 수집 실패는 글감을 버리지 않고 피드 요약으로 대신한다
            ing = _feed_result(source, item, f"본문 수집 실패({type(exc).__name__}). 피드 요약으로 적재합니다.")
    else:
        ing = _feed_result(source, item, "원문 주소가 없습니다. 피드 요약으로 적재합니다.")
    if not ing.ok and (item.get("summary") or item.get("title")):
        body = item.get("summary") or ing.body
        if not body:
            body = ""
        reason = ing.reason or "본문을 가져오지 못해 피드 요약으로 적재했습니다."
        ing = IngestResult(
            url=url or ing.url, media=ing.media, status=ing.status, title=ing.title or item.get("title") or "",
            body=body, published_at=ing.published_at or item.get("published_at") or "",
            source=ing.source or source.get("site") or "", complete=False,
            method=ing.method or "feed_summary", reason=reason, fetched_at=ing.fetched_at or _now(),
        )
    event = to_event(ing, event_id="EV-COL-" + hashlib.sha1(
        (normalize_url(url) or item.get("id") or item.get("title") or "").encode("utf-8")
    ).hexdigest()[:8], tags=derive_tags(f"{ing.title}\n{ing.body}"), request_line="")
    if ing.meta.get("original_url"):
        event["original_url"] = ing.meta["original_url"]
        event["topic_url"] = url
        event["topic_summary"] = ing.meta.get("topic_body", "")
        if ing.method == "geeknews_original":
            event["source_url"] = ing.meta["original_url"]
    text = f"{event.get('title', '')}\n{event.get('body', '')}"
    gate = _lint_gate(text)
    event.update({
        "collect": {
            "source_id": source["id"],
            "source_name": source["name"],
            "source_type": source["type"],
            "schedule": source.get("schedule", ""),
            "item_id": str(item.get("id") or ""),
            "collected_at": _now(),
            "offline": bool(offline),
            "summary_only": not ing.ok,
        },
        "gate": gate,
        "body_chars": len(event.get("body") or ""),
        "verdict": UNJUDGED,
        "verdict_detail": UNJUDGED,
        "reason": (
            "무료 경로: 수집 + 1차 코드 검사까지만 마쳤습니다(미판정). "
            "AI 판정은 `curator collect --ai` 로 실행하세요."
        ),
    })
    return event


def collect(
    root: Path | str,
    *,
    offline: bool = False,
    ai: bool = False,
    limit: int | None = None,
    api_key: str | None = None,
    only: list[str] | None = None,
    config: dict[str, Any] | None = None,
    fetch_items: Callable[..., tuple[list[dict[str, Any]], str]] | None = None,
    judge: Callable[..., tuple[str, str, str]] | None = None,
    write: bool = True,
) -> dict[str, Any]:
    """켜 둔 출처에서 새 글감을 모아 적재한다. 결과 보고를 dict 로 돌려준다."""
    cfg = config or load_config(root)
    sources = [s for s in cfg["sources"] if s["enabled"] and (not only or s["id"] in only)]
    fetcher = fetch_items or fetch_feed
    judge_fn = judge or judge_with_gemini
    timeout = float(cfg["defaults"].get("timeout") or DEFAULT_TIMEOUT)

    report: dict[str, Any] = {
        "ok": True,
        "at": _now(),
        "offline": bool(offline),
        "ai": bool(ai),
        "sources": [],
        "new": [],
        "duplicates": [],
        "errors": [],
        "written": 0,
        "ai_judged": 0,
        "path": str(Path(root) / "data" / COLLECTED_FILE),
    }
    if not sources:
        report["ok"] = False
        report["message"] = "켜진 출처가 없습니다. config/sources.yaml 또는 설정 → 글감 출처에서 켜세요."
        return report

    index = known_index(root)
    seen_update: dict[str, dict[str, Any]] = {}
    ai_budget = AI_MAX_PER_RUN if ai else 0
    key_available = bool((api_key or os.getenv("GOOGLE_API_KEY") or "").strip())

    for source in sources:
        cap = int(limit or source.get("limit") or cfg["defaults"].get("limit") or DEFAULT_LIMIT)
        items, error = fetcher(source, offline=offline, root=root, timeout=timeout)
        row = {"id": source["id"], "name": source["name"], "fetched": len(items), "new": 0, "duplicates": 0,
               "summary_only": 0, "error": error, "skipped": ""}
        if error:
            report["errors"].append({"source": source["id"], "name": source["name"], "error": error})
            row["skipped"] = error
            report["sources"].append(row)
            continue
        fresh = 0
        for item in items:
            if fresh >= cap:
                break
            body_hint = item.get("summary") or ""
            where = duplicate_of(item, index, body_hint)
            if where:
                row["duplicates"] += 1
                report["duplicates"].append({"source": source["id"], "title": item.get("title"),
                                             "url": item.get("url"), "seen_in": where})
                continue
            event = _collect_one(root, source, item, offline=offline, timeout=timeout)
            if ai and ai_budget > 0 and key_available:
                verdict, why, model = judge_fn(event, api_key)
                if verdict:
                    event["verdict"] = verdict
                    event["verdict_detail"] = verdict
                    event["reason"] = why or ("AI 판정: " + verdict)
                    event["model_used"] = model
                    event["ai_judged"] = True
                    report["ai_judged"] += 1
                    ai_budget -= 1
            if write:
                append_event(root, event, COLLECTED_FILE)
                report["written"] += 1
            summary_only = bool((event.get("collect") or {}).get("summary_only"))
            report["new"].append({
                "event_id": event["event_id"], "title": event["title"], "url": event.get("source_url", ""),
                "source": source["id"], "verdict": event["verdict"], "body_chars": event.get("body_chars", 0),
                "fetch_status": event.get("fetch_status", ""), "summary_only": summary_only,
            })
            fresh += 1
            row["new"] += 1
            if summary_only:
                row["summary_only"] += 1
            index["url:" + normalize_url(item.get("url") or "")] = "이번 수집"
            index["title:" + normalize_title(item.get("title") or "")] = "이번 수집"
            index["hash:" + str(event.get("source_hash") or "")] = "이번 수집"
            seen_update["url:" + normalize_url(item.get("url") or "")] = {
                "title": event["title"],
                "source": source["id"],
                "at": (event.get("collect") or {}).get("collected_at") or report["at"],
            }
        if ai and not key_available:
            row["skipped"] = "GOOGLE_API_KEY 가 없어 AI 판정은 건너뛰었습니다(무료 경로)."
        report["sources"].append(row)

    if write:
        _save_seen(root, seen_update)
    report["summary"] = {
        "sources": len(report["sources"]),
        "fetched": sum(r["fetched"] for r in report["sources"]),
        "new": len(report["new"]),
        "summary_only": sum(1 for n in report["new"] if n.get("summary_only")),
        "duplicates": len(report["duplicates"]),
        "errors": len(report["errors"]),
        "ai_judged": report["ai_judged"],
    }
    if write:
        _save_last_run(root, {k: v for k, v in report.items() if k != "new"})
    return report
