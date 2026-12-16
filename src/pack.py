"""재료 팩 저장과 마크다운 렌더링.

군더더기 없이 다섯 칸만 남긴다: 각도 3개(+직접 입력), 팩트, 반론, 질문 3개, 근거.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from .agent.schemas import MaterialPack

STATUS_LABEL = {"verified": "verified", "vague": "vague", "unsupported": "unsupported"}
COVERAGE_LABEL = {"engaged": "다룸", "dropped": "회피", "dodged": "회피", "missing": "빠뜨림"}


def pack_id(event_id: str) -> str:
    return f"PACK-{event_id}"


def pack_stem(event: dict[str, Any]) -> str:
    date = str(event.get("published_at") or "undated")
    return f"{date}-{str(event.get('event_id', 'event')).lower()}"


def render_markdown(pack: MaterialPack, event: dict[str, Any], notes: list[str] | None = None) -> str:
    lines: list[str] = []
    lines.append(f"# {pack.event_id} · {pack.title}")
    lines.append("")
    lines.append(f"출처 · {pack.source} · {event.get('published_at', '-')}")
    if pack.source_url:
        lines.append(f"원문 · {pack.source_url}")
    lines.append(f"source_hash · {pack.source_hash}")
    lines.append("")
    lines.append("## 첫 문단 각도")
    for angle in pack.angles:
        lines.append(f"{angle.id}. {angle.title} — {angle.gist}")
    lines.append("4. 내 한 줄 직접 입력")
    lines.append("")
    lines.append("## 팩트")
    for fact in pack.facts:
        head = " · ".join(part for part in (fact.period, fact.person, fact.event_name, fact.figure) if part)
        lines.append(f"- {head}")
        if fact.quote:
            lines.append(f"  \"{fact.quote}\"")
    lines.append("")
    lines.append(f"## 반론 ({COVERAGE_LABEL.get(pack.counterargument.coverage.value, pack.counterargument.coverage.value)})")
    lines.append(pack.counterargument.text)
    lines.append("")
    lines.append("## 작가에게 묻는 질문")
    for i, question in enumerate(pack.questions, start=1):
        lines.append(f"{i}. {question}")
    lines.append("")
    ledger = ", ".join(pack.ledger_refs) if pack.ledger_refs else "겹치는 원장 없음"
    lines.append(f"근거 · {ledger} · verified {sum(1 for c in pack.claims if c.status.value == 'verified')}건")
    if notes:
        lines.append("")
        for note in notes:
            lines.append(f"> {note}")
    lines.append("")
    return "\n".join(lines)


def save_pack(
    root: Path,
    pack: MaterialPack,
    event: dict[str, Any],
    notes: list[str] | None = None,
) -> tuple[Path, Path]:
    ready = root / "outputs" / "ready"
    ready.mkdir(parents=True, exist_ok=True)
    stem = pack_stem(event)
    md_path = ready / f"{stem}.md"
    json_path = ready / f"{stem}.json"
    md_path.write_text(render_markdown(pack, event, notes), encoding="utf-8")
    payload = pack.model_dump(mode="json")
    payload["pack_id"] = pack_id(pack.event_id)
    payload["pack_path"] = str(md_path.relative_to(root))
    json_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return md_path, json_path


def find_pack(root: Path, event_id: str) -> dict[str, Any] | None:
    ready = root / "outputs" / "ready"
    target = f"-{event_id.lower()}.json"
    for path in sorted(ready.glob("*.json")):
        if path.name.endswith(target):
            return json.loads(path.read_text(encoding="utf-8"))
    return None


def latest_pack_path(root: Path, event_id: str) -> str:
    pack = find_pack(root, event_id)
    return str(pack.get("pack_path", "")) if pack else ""
