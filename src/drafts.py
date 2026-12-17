"""초안함 + 초안 대화 이력(`draft_revisions`).

배포 미니앱(전속 칼럼니스트 데스크)이 SQLite 로 쓰는 두 표를 저장소에서는 파일로 쓴다.
스키마 의미는 같다 — 필드 이름과 `kind` 값을 맞춰 두었다.

- `state/drafts.json` — 초안함. `seq`·`draft_id`(`DR-n`)·`event_id`·`title`·`angle_label`·
  `content`(최신 본문)·`model_used`·`created_at`·`path`(outputs/drafts/*.md).
- `state/draft_revisions.jsonl` — 초안별 대화 기록, append-only.
  `seq`(전역 증가)·`rev_id`(`RV-n`)·`draft_id`·`kind`(`draft` 새 버전 / `instruction` 사용자 지시 /
  `response` AI 처리 응답)·`content`·`comment`(변경 요약)·`model_used`·`score_json`·`created_at`.

이력은 "왜 이렇게 됐나"를 되짚는 근거라서 고치거나 지우지 않고 덧붙이기만 한다. 초안 하나를 고치다
실패하면(키 없음·빈 본문·모델 오류) 아무 줄도 쓰지 않아 기존 이력이 오염되지 않는다.
"""

from __future__ import annotations

import json
import os
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

from .rubric import (
    DEFAULT_TRACK,
    RubricConfig,
    RubricState,
    evaluate_text,
)

KIND_DRAFT = "draft"
KIND_INSTRUCTION = "instruction"
KIND_RESPONSE = "response"
KINDS = (KIND_DRAFT, KIND_INSTRUCTION, KIND_RESPONSE)

MAX_DRAFT_CHARS = 8000
MIN_DRAFT_CHARS = 40
MAX_INSTRUCTION_CHARS = 400

REVISE_RULES = (
    "1) 지시받은 부분만 고친다. 지시와 무관한 문장·문단을 새로 쓰거나 지우지 않는다.\n"
    "2) 현재 초안과 재료에 없는 사실·수치·인물·인용을 만들지 않는다.\n"
    "3) 완성된 글 한 편으로 낸다. 제목 줄·머리말·설명·불릿 없이 문단만 쓴다.\n"
    "4) '~가 아니라' 대비 구문, 과장 형용사, 질문형 결말은 쓰지 않는다.\n"
    "5) 분량은 현재 초안과 비슷하게 유지한다(±20%).\n"
)


class DraftError(RuntimeError):
    """초안·이력 처리 실패(이력은 그대로 둔다)."""


def _now() -> str:
    return datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")


# --------------------------------------------------------------------------- 경로·파일
def drafts_path(root: Path | str) -> Path:
    return Path(root) / "state" / "drafts.json"


def revisions_path(root: Path | str) -> Path:
    return Path(root) / "state" / "draft_revisions.jsonl"


def _read_json(path: Path, default: Any) -> Any:
    if not path.exists():
        return default
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return default


def _atomic_write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(text, encoding="utf-8")
    os.replace(tmp, path)


def _save_drafts(root: Path | str, drafts: list[dict[str, Any]]) -> Path:
    path = drafts_path(root)
    _atomic_write(path, json.dumps(drafts, ensure_ascii=False, indent=2) + "\n")
    return path


# --------------------------------------------------------------------------- 초안함
_DRAFT_MD_RE = re.compile(r"(?s)^# 초안 · (?P<title>.*?)\n\n- 이벤트: (?P<event_id>[^ ·]+) · 각도: (?P<angle>.*?) · 모델: (?P<model>.*?)\n")


def _parse_draft_md(path: Path) -> dict[str, Any] | None:
    """`save_draft` 가 쓴 마크다운에서 본문·메타를 되살린다(이관 경로)."""
    try:
        text = path.read_text(encoding="utf-8")
    except OSError:
        return None
    head = _DRAFT_MD_RE.match(text)
    if not head:
        return None
    body = text[head.end():]
    body = body.split("\n---\n\n## 루브릭 채점", 1)[0]
    body = body.strip()
    if body.startswith("---"):
        body = body[3:].strip()
    return {
        "event_id": head.group("event_id").strip(),
        "title": head.group("title").strip(),
        "angle_label": head.group("angle").strip(),
        "model_used": head.group("model").strip(),
        "created_at": datetime.fromtimestamp(path.stat().st_mtime, timezone.utc).astimezone().isoformat(timespec="seconds"),
        "content": body,
        "path": str(path),
    }


def list_drafts(root: Path | str) -> list[dict[str, Any]]:
    """초안함 목록(seq 내림차순). `outputs/drafts/` 의 옛 초안은 처음 볼 때 등록한다."""
    drafts = _read_json(drafts_path(root), [])
    if not isinstance(drafts, list):
        drafts = []
    known = {str(d.get("path") or "") for d in drafts}
    out_dir = Path(root) / "outputs" / "drafts"
    added: list[dict[str, Any]] = []
    if out_dir.exists():
        for path in sorted(out_dir.glob("*.md")):
            if str(path) in known:
                continue
            parsed = _parse_draft_md(path)
            if not parsed:
                continue
            seq = len(drafts) + len(added) + 1
            parsed.update({"seq": seq, "draft_id": f"DR-{seq}"})
            added.append(parsed)
    if added:
        drafts.extend(added)
        _save_drafts(root, drafts)
    return sorted(drafts, key=lambda d: int(d.get("seq") or 0), reverse=True)


def get_draft(root: Path | str, draft_id: str) -> dict[str, Any] | None:
    for draft in list_drafts(root):
        if str(draft.get("draft_id")) == str(draft_id):
            return draft
    return None


def register_draft(root: Path | str, draft: dict[str, Any]) -> dict[str, Any]:
    """초안을 초안함에 등록한다. 같은 파일(`path`)이 이미 있으면 그 항목을 갱신한다."""
    drafts = list_drafts(root)
    record = dict(draft)
    existing = None
    if record.get("draft_id"):
        existing = next((d for d in drafts if str(d.get("draft_id")) == str(record["draft_id"])), None)
    if existing is None and record.get("path"):
        existing = next((d for d in drafts if str(d.get("path")) == str(record["path"])), None)
    if existing is not None:
        record["draft_id"] = existing.get("draft_id")
        record["seq"] = existing.get("seq")
        record.setdefault("created_at", existing.get("created_at"))
    else:
        record["seq"] = max([int(d.get("seq") or 0) for d in drafts] + [0]) + 1
        record.setdefault("draft_id", f"DR-{record['seq']}")
    record.setdefault("created_at", _now())
    drafts = [d for d in drafts if str(d.get("draft_id")) != str(record["draft_id"])]
    drafts.append(record)
    _save_drafts(root, drafts)
    return record


def _update_draft_content(root: Path | str, draft_id: str, content: str, model_used: str = "") -> None:
    drafts = list_drafts(root)
    for draft in drafts:
        if str(draft.get("draft_id")) == str(draft_id):
            draft["content"] = content
            if model_used:
                draft["model_used"] = model_used
    _save_drafts(root, drafts)


# --------------------------------------------------------------------------- 이력
def read_revisions(root: Path | str, draft_id: str | None = None) -> list[dict[str, Any]]:
    path = revisions_path(root)
    if not path.exists():
        return []
    rows: list[dict[str, Any]] = []
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            row = json.loads(line)
        except json.JSONDecodeError:
            continue
        raw = row.get("score_json")
        if raw and not isinstance(row.get("score"), dict):
            try:
                row["score"] = json.loads(raw)
            except json.JSONDecodeError:
                row["score"] = None
        if draft_id is None or str(row.get("draft_id")) == str(draft_id):
            rows.append(row)
    return rows


def _make_revision(seq: int, draft_id: str, kind: str, content: str = "", comment: str = "",
                   model_used: str = "", score: dict[str, Any] | None = None,
                   created_at: str | None = None) -> dict[str, Any]:
    if kind not in KINDS:
        raise DraftError(f"알 수 없는 kind: {kind}")
    return {
        "seq": seq,
        "rev_id": f"RV-{seq}",
        "draft_id": draft_id,
        "kind": kind,
        "content": content or "",
        "comment": comment or "",
        "model_used": model_used or "",
        "score_json": json.dumps(score, ensure_ascii=False) if score else "",
        "score": score,
        "created_at": created_at or _now(),
    }


def append_revisions(root: Path | str, draft_id: str, rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """여러 줄을 **한 번에** 덧붙인다. 한 줄이라도 만들어지지 않으면 아무것도 쓰지 않는다."""
    if not rows:
        return []
    path = revisions_path(root)
    path.parent.mkdir(parents=True, exist_ok=True)
    last = max([int(r.get("seq") or 0) for r in read_revisions(root)] + [0])
    prepared = []
    for i, row in enumerate(rows, start=1):
        prepared.append(_make_revision(last + i, draft_id, row["kind"], **{
            k: row.get(k) for k in ("content", "comment", "model_used", "score", "created_at")
        }))
    payload = "".join(json.dumps({k: v for k, v in row.items() if k != "score"}, ensure_ascii=False) + "\n"
                      for row in prepared)
    with path.open("a", encoding="utf-8") as fh:
        fh.write(payload)
        fh.flush()
        os.fsync(fh.fileno())
    return prepared


def migrate_draft_revisions(root: Path | str, cfg: RubricConfig | None = None,
                            state: RubricState | None = None) -> int:
    """이력이 없는 초안(옛 마크다운 초안 포함)을 `kind=draft` 1번 버전으로 옮긴다."""
    moved = 0
    for draft in list_drafts(root):
        draft_id = str(draft.get("draft_id"))
        if read_revisions(root, draft_id):
            continue
        score = score_summary(evaluate_text(cfg, state, draft.get("content") or "")) if cfg and state else None
        append_revisions(root, draft_id, [{
            "kind": KIND_DRAFT,
            "content": draft.get("content") or "",
            "comment": "초안 작성",
            "model_used": draft.get("model_used") or "",
            "score": score,
            "created_at": draft.get("created_at"),
        }])
        moved += 1
    return moved


def versions_of(revisions: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [r for r in revisions if r.get("kind") == KIND_DRAFT]


def latest_text(root: Path | str, draft: dict[str, Any]) -> tuple[str, dict[str, Any] | None]:
    """초안의 최신 버전 본문과 그 점수."""
    versions = versions_of(read_revisions(root, str(draft.get("draft_id"))))
    if versions:
        return str(versions[-1].get("content") or ""), versions[-1].get("score")
    return str(draft.get("content") or ""), None


def score_summary(result: dict[str, Any]) -> dict[str, Any]:
    return {
        "verdict": result.get("verdict"),
        "total": result.get("standard_total_score"),
        "gap": result.get("gap_to_pass"),
        "genre": result.get("genre"),
        "priority_fixes": (result.get("priority_fixes") or [])[:3],
    }


# --------------------------------------------------------------------------- 대화형 수정
def build_revision_prompt(current: str, instruction: str, *, audience: str = "", tone: str = "",
                          banned_phrases: list[str] | tuple[str, ...] = (),
                          rubric_block: str = "", prev_total: float | None = None) -> str:
    score_line = f" (현재 자체 채점 {prev_total:.1f}점)" if prev_total is not None else ""
    return (
        "당신은 한 사람만을 위해 글을 고쳐 쓰는 '전속 칼럼니스트'다.\n"
        "아래 [현재 초안]을 [수정 지시]대로 고쳐 완성본 한 편을 내라.\n\n"
        "[편집 설정]\n"
        f"- 독자층: {audience or '(미상)'}\n- 톤: {tone or '(미상)'}\n"
        f"- 금지 구문: {', '.join(banned_phrases) or '(없음)'}\n\n"
        + (f"{rubric_block}\n\n" if rubric_block else "")
        + f"[현재 초안{score_line}]\n{(current or '')[:6000]}\n\n"
        f"[수정 지시]\n{instruction}\n\n"
        f"[고치는 규칙]\n{REVISE_RULES}\n\n"
        "출력 형식(그대로 지켜라):\n[코멘트] 무엇을 어떻게 바꿨는지 한 문장\n[본문]\n수정된 글 전문\n"
    )


def split_revision(text: str) -> tuple[str, str]:
    """`[코멘트]`/`[본문]` 형식에서 코멘트와 본문을 가른다. 형식이 없으면 전체를 본문으로 본다."""
    t = (text or "").strip()
    if t.startswith("```"):
        t = re.sub(r"^```[a-zA-Z]*\s*", "", t)
        t = re.sub(r"\s*```$", "", t)
    t = t.strip()
    if not t:
        return "", ""
    found = re.search(r"\[\s*본문\s*\]", t)
    comment = ""
    if found:
        head = t[:found.start()]
        body = t[found.end():].strip()
        cm = re.search(r"\[\s*코멘트\s*\]\s*([^\n]+)", head)
        comment = cm.group(1).strip() if cm else re.sub(r"\[\s*코멘트\s*\]", "", head).strip().split("\n")[0]
    else:
        body = re.sub(r"^\s*\[\s*코멘트\s*\]\s*", "", t, count=1)
    body = body.strip()
    body = re.sub(r"^```[a-zA-Z]*\s*", "", body)
    body = re.sub(r"\s*```$", "", body).strip()
    return comment.strip()[:300], body


def revise_draft(
    root: Path | str,
    draft_id: str,
    instruction: str,
    *,
    generate: Callable[[str], tuple[str, str]],
    cfg: RubricConfig,
    state: RubricState,
    audience: str = "",
    tone: str = "",
    banned_phrases: list[str] | tuple[str, ...] = (),
    rubric_block: str = "",
) -> dict[str, Any]:
    """최신 본문을 기준으로 한 줄 지시대로 고쳐 새 버전을 만든다.

    지시·응답·새 버전 세 줄을 순서대로 `draft_revisions` 에 남기고, 새 본문이 초안함의 최신 본문이 된다.
    모델 호출·본문 검증이 실패하면 예외를 던지고 이력에는 아무것도 쓰지 않는다.
    """
    instruction = (instruction or "").strip()[:MAX_INSTRUCTION_CHARS]
    if not instruction:
        raise DraftError("어떻게 고칠지 한 줄로 적어 주세요.")
    draft = get_draft(root, draft_id)
    if draft is None:
        raise DraftError(f"초안 {draft_id} 이(가) 초안함에 없습니다.")
    migrate_draft_revisions(root, cfg, state)
    revisions = read_revisions(root, draft_id)
    versions = versions_of(revisions)
    current = str(versions[-1]["content"]) if versions else str(draft.get("content") or "")
    prev_total = None
    if versions and isinstance(versions[-1].get("score"), dict):
        prev_total = versions[-1]["score"].get("total")

    prompt = build_revision_prompt(
        current, instruction, audience=audience, tone=tone, banned_phrases=banned_phrases,
        rubric_block=rubric_block, prev_total=float(prev_total) if prev_total is not None else None,
    )
    text, model_used = generate(prompt)
    comment, new_content = split_revision(text)
    if len(new_content) < MIN_DRAFT_CHARS:
        raise DraftError("수정된 초안이 비어 나왔습니다. 다시 시도해 주세요.")
    if len(new_content) > MAX_DRAFT_CHARS:
        new_content = new_content[:MAX_DRAFT_CHARS]

    result = evaluate_text(cfg, state, new_content, track=DEFAULT_TRACK)
    summary = score_summary(result)
    after = float(summary.get("total") or 0.0)
    if prev_total is not None:
        delta = after - float(prev_total)
        score_line = f"루브릭 {float(prev_total):.1f} → {after:.1f} ({delta:+.1f})"
    else:
        score_line = f"루브릭 {after:.1f}"
        delta = None
    response_comment = (comment or "지시대로 고쳤습니다.") + " · " + score_line

    written = append_revisions(root, draft_id, [
        {"kind": KIND_INSTRUCTION, "content": instruction},
        {"kind": KIND_RESPONSE, "comment": response_comment, "model_used": model_used, "score": summary},
        {"kind": KIND_DRAFT, "content": new_content, "model_used": model_used, "score": summary},
    ])
    _update_draft_content(root, draft_id, new_content, model_used)
    return {
        "draft_id": draft_id,
        "draft": {**draft, "content": new_content, "model_used": model_used},
        "version": len(versions) + 1,
        "instruction": instruction,
        "comment": comment,
        "response_comment": response_comment,
        "model_used": model_used,
        "prev_total": prev_total,
        "total": after,
        "delta": delta,
        "rubric": result,
        "revisions": written,
        "history": read_revisions(root, draft_id),
    }


def restore_version(root: Path | str, draft_id: str, version: int) -> dict[str, Any]:
    """n번 버전 본문을 새 버전으로 되살린다(`revise --copy n`). 이력은 덧붙이기만 한다."""
    draft = get_draft(root, draft_id)
    if draft is None:
        raise DraftError(f"초안 {draft_id} 이(가) 초안함에 없습니다.")
    versions = versions_of(read_revisions(root, draft_id))
    if not versions:
        raise DraftError(f"초안 {draft_id} 에 아직 버전 이력이 없습니다.")
    if version < 1 or version > len(versions):
        raise DraftError(f"버전 {version} 이 없습니다(1~{len(versions)}).")
    target = versions[version - 1]
    content = str(target.get("content") or "")
    score = target.get("score")
    written = append_revisions(root, draft_id, [{
        "kind": KIND_DRAFT,
        "content": content,
        "comment": f"v{version} 복사",
        "model_used": str(target.get("model_used") or ""),
        "score": score,
    }])
    _update_draft_content(root, draft_id, content, str(target.get("model_used") or ""))
    return {"draft_id": draft_id, "version": len(versions) + 1, "copied": version, "revision": written[0]}


def format_history_rows(revisions: list[dict[str, Any]]) -> list[str]:
    """`revise --history` 출력용 한 줄 목록."""
    lines: list[str] = []
    version = 0
    for row in revisions:
        stamp = str(row.get("created_at") or "")[:19].replace("T", " ")
        if row.get("kind") == KIND_DRAFT:
            version += 1
            score = row.get("score") or {}
            bits = [f"v{version}", "본문", f"{len(str(row.get('content') or ''))}자"]
            if score.get("total") is not None:
                bits.append(f"{score.get('verdict')} {float(score['total']):.1f}")
            if score.get("gap") is not None and score.get("verdict") == "FAIL":
                bits.append(f"통과까지 {float(score['gap']):.1f}점 부족")
            lines.append(f"{row.get('rev_id')} · {stamp} · " + " · ".join(bits)
                         + (f" · {row.get('comment')}" if row.get("comment") else ""))
        elif row.get("kind") == KIND_INSTRUCTION:
            lines.append(f"{row.get('rev_id')} · {stamp} · 지시 · {row.get('content')}")
        else:
            lines.append(f"{row.get('rev_id')} · {stamp} · 응답 · {row.get('comment')}"
                         + (f" · {row.get('model_used')}" if row.get("model_used") else ""))
    return lines
