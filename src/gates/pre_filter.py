"""Phase 1 코드 하드 게이트.

LLM을 부르기 전에 결정론적으로 자른다.
중복 ID/해시 -> 거절 각도 재유입 -> 실증 부재 -> 클리셰/금지 구문 남용.
NEAR_MISS는 출력하지 않고 로그에만 남긴다.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field
from typing import Any

from ..config import EffectiveConfig
from ..store import Snapshot, Store
from .linter import LintReport, lint

PROCEED = "PROCEED"
SILENT_DUPLICATE = "SILENT_DUPLICATE"
SILENT_CONSTITUTION = "SILENT_CONSTITUTION"
SILENT_REJECTED = "SILENT_REJECTED"


@dataclass
class GateResult:
    proceed: bool
    verdict: str
    reason: str
    lint: LintReport
    near_miss: bool = False
    details: dict[str, Any] = field(default_factory=dict)


def content_hash(event: dict[str, Any]) -> str:
    raw = f"{event.get('title', '')}\n{event.get('body', '')}".strip()
    return "sha256:" + hashlib.sha256(raw.encode("utf-8")).hexdigest()[:32]


def primary_angle_key(cfg: EffectiveConfig) -> str:
    return cfg.angle_styles[0] if cfg.angle_styles else "core_claim"


def run_pre_filter(
    event: dict[str, Any],
    cfg: EffectiveConfig,
    store: Store,
    snap: Snapshot | None = None,
) -> GateResult:
    text = f"{event.get('title', '')}\n{event.get('body', '')}"
    report = lint(text, cfg.banned_phrases)
    snap = snap or store.snapshot()
    seen = store.seen()
    event_id = str(event.get("event_id"))
    digest = content_hash(event)

    # 1) 이미 처리한 이벤트 / 같은 내용
    if event_id in seen:
        return GateResult(
            False,
            SILENT_DUPLICATE,
            f"이미 처리한 이벤트({seen[event_id].get('verdict', '-')})",
            report,
            details={"matched": event_id, "by": "event_id"},
        )
    for other_id, info in seen.items():
        if info.get("content_hash") == digest:
            return GateResult(
                False,
                SILENT_DUPLICATE,
                f"같은 원문 해시의 이벤트({other_id})",
                report,
                details={"matched": other_id, "by": "content_hash"},
            )

    # 2) 거절 각도 재유입 (NEAR_MISS: 로그만, 출력 없음)
    angle_key = primary_angle_key(cfg)
    if angle_key in snap.rejected_angles:
        info = snap.rejected_angles[angle_key]
        return GateResult(
            False,
            SILENT_REJECTED,
            f"영구 거절 각도 '{angle_key}' 재유입({info['count']}회 거절)",
            report,
            near_miss=True,
            details={"angle_key": angle_key, "rejected_events": info["events"]},
        )

    # 3) 실증 부재 -> 헌법 게이트
    if not report.has_evidence:
        missing = []
        if not report.figures:
            missing.append("수치")
        if not report.years:
            missing.append("시기")
        if not report.orgs:
            missing.append("실명 기관")
        return GateResult(
            False,
            SILENT_CONSTITUTION,
            "실증 없음(" + "·".join(missing) + " 없음)",
            report,
            details={"missing": missing},
        )

    # 4) 클리셰·과장만 있고 실증이 약함
    if len(report.cliche_hits) >= 2 and report.evidence_strength < 2:
        return GateResult(
            False,
            SILENT_CONSTITUTION,
            "클리셰 남용(" + ", ".join(report.cliche_hits) + ")",
            report,
            details={"cliche_hits": report.cliche_hits},
        )

    # 5) 금지 구문 남용
    if len(report.banned_hits) + (1 if report.contrast_count > 2 else 0) >= 2:
        return GateResult(
            False,
            SILENT_CONSTITUTION,
            "금지 구문 남용(" + ", ".join(report.banned_hits) + ")",
            report,
            details={"banned_hits": report.banned_hits, "contrast": report.contrast_count},
        )

    return GateResult(True, PROCEED, "코드 게이트 통과", report)


def near_miss_record(event: dict[str, Any], gate: GateResult, run_id: str) -> str:
    row = {
        "run_id": run_id,
        "event_id": event.get("event_id"),
        "verdict": gate.verdict,
        "reason": gate.reason,
        "near_miss": True,
        "detail": gate.details,
    }
    return json.dumps(row, ensure_ascii=False)
