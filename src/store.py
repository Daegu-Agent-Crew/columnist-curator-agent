"""상태 저장소.

`state/history.jsonl`이 유일한 원장이다. 승인/거절/무효화/취소 이벤트를 append-only로 쌓고,
현재 상태(승인 목록·단건 거절·영구 거절)는 매번 이 원장을 다시 읽어 계산한다.
그래서 `undo`는 "취소 이벤트 추가"만으로 정확히 이전 상태로 돌아가고, 학습 표본에서도 빠진다.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

PROMOTION_THRESHOLD = 2


def _now() -> str:
    return datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")


@dataclass
class Snapshot:
    approvals: dict[str, dict[str, Any]] = field(default_factory=dict)
    temp_rejected: dict[str, dict[str, Any]] = field(default_factory=dict)
    rejected_angles: dict[str, dict[str, Any]] = field(default_factory=dict)
    history_len: int = 0

    def approved(self, event_id: str) -> dict[str, Any] | None:
        rec = self.approvals.get(event_id)
        if rec and rec.get("status") == "APPROVED":
            return rec
        return None


class Store:
    def __init__(self, state_dir: Path):
        self.dir = Path(state_dir)
        self.dir.mkdir(parents=True, exist_ok=True)

    # --- 경로 ---
    @property
    def history_path(self) -> Path:
        return self.dir / "history.jsonl"

    @property
    def seen_path(self) -> Path:
        return self.dir / "seen_events.json"

    # --- 쓰기 ---
    def append(self, kind: str, payload: dict[str, Any], at: str | None = None) -> dict[str, Any]:
        record = {"seq": len(self.read_history()) + 1, "kind": kind, "at": at or _now(), **payload}
        with self.history_path.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(record, ensure_ascii=False) + "\n")
        return record

    def read_history(self) -> list[dict[str, Any]]:
        if not self.history_path.exists():
            return []
        rows = []
        for line in self.history_path.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if line:
                rows.append(json.loads(line))
        return rows

    def mark_seen(self, event_id: str, content_hash: str, verdict: str, at: str | None = None) -> None:
        seen = self.seen()
        seen[event_id] = {"content_hash": content_hash, "verdict": verdict, "at": at or _now()}
        self.seen_path.write_text(json.dumps(seen, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    def seen(self) -> dict[str, Any]:
        if not self.seen_path.exists():
            return {}
        try:
            return json.loads(self.seen_path.read_text(encoding="utf-8")) or {}
        except json.JSONDecodeError:
            return {}

    # --- 상태 계산 ---
    def snapshot(self) -> Snapshot:
        history = self.read_history()
        cancelled: set[int] = set()
        for rec in history:
            if rec["kind"] == "undo":
                cancelled.add(int(rec.get("target_seq", -1)))

        snap = Snapshot(history_len=len(history))
        rejects_by_angle: dict[str, list[dict[str, Any]]] = {}

        for rec in history:
            if int(rec.get("seq", -1)) in cancelled:
                continue
            kind = rec["kind"]
            if kind == "approve":
                snap.approvals[str(rec["event_id"])] = {
                    "status": "APPROVED",
                    "event_id": rec["event_id"],
                    "pack_id": rec.get("pack_id"),
                    "angle_id": rec.get("angle_id"),
                    "angle_key": rec.get("angle_key"),
                    "source_hash": rec.get("source_hash"),
                    "claim_summary": rec.get("claim_summary", {}),
                    "coverage": rec.get("coverage"),
                    "pack_path": rec.get("pack_path"),
                    "note": rec.get("note", ""),
                    "at": rec.get("at"),
                    "seq": rec.get("seq"),
                }
            elif kind == "invalidate":
                target = snap.approvals.get(str(rec["event_id"]))
                if target:
                    target["status"] = "INVALIDATED"
                    target["invalidated_by"] = rec.get("by_event")
                    target["invalidated_at"] = rec.get("at")
                    target["diff"] = rec.get("diff", [])
                    target["reason"] = rec.get("reason", "")
            elif kind == "reject":
                angle_key = str(rec.get("angle_key") or "unknown")
                rejects_by_angle.setdefault(angle_key, []).append(rec)
                if not rec.get("permanent"):
                    snap.temp_rejected[str(rec["event_id"])] = {
                        "event_id": rec["event_id"],
                        "angle_key": angle_key,
                        "reason": rec.get("reason", ""),
                        "at": rec.get("at"),
                        "seq": rec.get("seq"),
                    }

        for angle_key, recs in rejects_by_angle.items():
            permanent = any(r.get("permanent") for r in recs)
            if permanent or len(recs) >= PROMOTION_THRESHOLD:
                snap.rejected_angles[angle_key] = {
                    "angle_key": angle_key,
                    "count": len(recs),
                    "permanent": permanent,
                    "events": [str(r["event_id"]) for r in recs],
                    "reasons": [r.get("reason", "") for r in recs if r.get("reason")],
                    "promoted_at": recs[-1].get("at"),
                }
        # 영구 거절은 단건 목록에서 빠진다(전역 규칙으로 승격됨)
        for angle_key in snap.rejected_angles:
            snap.temp_rejected = {
                k: v for k, v in snap.temp_rejected.items() if v["angle_key"] != angle_key
            }
        return snap

    def materialize(self, root: Path) -> Snapshot:
        """계산된 상태를 JSON 파일과 editorial_directive.md에 반영한다."""
        snap = self.snapshot()
        (self.dir / "approvals.json").write_text(
            json.dumps(snap.approvals, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )
        (self.dir / "temp_rejected.json").write_text(
            json.dumps(snap.temp_rejected, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )
        (self.dir / "rejected_angles.json").write_text(
            json.dumps(snap.rejected_angles, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )
        write_directive(root, snap)
        return snap


BEGIN = "<!-- BEGIN:learned -->"
END = "<!-- END:learned -->"


def write_directive(root: Path, snap: Snapshot) -> None:
    path = root / "config" / "editorial_directive.md"
    if not path.exists():
        return
    text = path.read_text(encoding="utf-8")
    if BEGIN in text and END in text:
        head, rest = text.split(BEGIN, 1)
        _, tail = rest.split(END, 1)
    else:  # pragma: no cover - 사용자가 마커를 지운 경우
        head, tail = text, "\n"
    if snap.rejected_angles:
        lines = ["영구 제외 각도 (같은 각도의 유입은 조용히 침묵, NEAR_MISS 로그만 남김):"]
        for key, info in sorted(snap.rejected_angles.items()):
            lines.append(
                f"- `{key}` — {info['count']}회 거절 ({', '.join(info['events'])})"
                + (f": {info['reasons'][-1]}" if info["reasons"] else "")
            )
    else:
        lines = ["_아직 학습된 규칙이 없습니다._"]
    body = "\n".join(lines)
    path.write_text(f"{head}{BEGIN}\n{body}\n{END}{tail}", encoding="utf-8")


def reset(state_dir: Path) -> None:
    state_dir = Path(state_dir)
    if state_dir.exists():
        for child in state_dir.iterdir():
            if child.is_file() and child.name != ".gitkeep":
                child.unlink()
    state_dir.mkdir(parents=True, exist_ok=True)
