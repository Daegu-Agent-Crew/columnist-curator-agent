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
from ..agent.similarity import find_boundary, find_duplicates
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
    ledger: list[dict[str, Any]] | None = None,
    rubric: tuple[Any, Any] | None = None,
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

    # 2) 기발행 원장 중복 — 태그 일치 + 한국어 문자 n-gram 하이브리드
    #    (정정 이벤트는 기존 글을 고치는 것이므로 중복 판정에서 빼고 Phase 2 로 넘긴다)
    boundary_note: dict[str, Any] = {}
    if ledger and str(event.get("type")) != "correction":
        duplicate = find_duplicates(event, ledger, cfg.duplicate_tag_threshold)
        if duplicate:
            top = duplicate[0]
            return GateResult(
                False,
                SILENT_DUPLICATE,
                top.reason(),
                report,
                details={"matched": top.id, "by": top.rule, **top.to_dict()},
            )
        boundary = find_boundary(event, ledger, cfg.duplicate_tag_threshold)
        if boundary:
            boundary_note = {
                "boundary": [m.to_dict() for m in boundary[:3]],
                "note": "경계역 — 중복 아님으로 통과, 2차 논점 대조 후보로 남김",
            }

    # 3) 거절 각도 재유입 (NEAR_MISS: 로그만, 출력 없음)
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

    # 4) 실증 부재 -> 헌법 게이트 (루브릭 Cap Rule 과 같은 규칙)
    rubric_detail = _rubric_detail(rubric)
    if not report.has_evidence:
        missing = []
        if not report.figures:
            missing.append("수치")
        if not report.years:
            missing.append("시기")
        if not report.orgs:
            missing.append("실명 기관")
        reason = "실증 없음(" + "·".join(missing) + " 없음)"
        if rubric_detail.get("evidence_cap"):
            reason += f" · 루브릭 Cap Rule: 비에세이 무근거 → ep_1 상한 {rubric_detail['evidence_cap']:.0f}점"
        return GateResult(
            False,
            SILENT_CONSTITUTION,
            reason,
            report,
            details={"missing": missing, "rubric": rubric_detail},
        )

    # 5) 클리셰·과장만 있고 실증이 약함
    if len(report.cliche_hits) >= 2 and report.evidence_strength < 2:
        return GateResult(
            False,
            SILENT_CONSTITUTION,
            "클리셰 남용(" + ", ".join(report.cliche_hits) + ")",
            report,
            details={"cliche_hits": report.cliche_hits},
        )

    # 6) 금지 구문 남용
    if len(report.banned_hits) + (1 if report.contrast_count > 2 else 0) >= 2:
        return GateResult(
            False,
            SILENT_CONSTITUTION,
            "금지 구문 남용(" + ", ".join(report.banned_hits) + ")",
            report,
            details={"banned_hits": report.banned_hits, "contrast": report.contrast_count},
        )

    details = dict(boundary_note)
    if rubric_detail:
        details["rubric"] = rubric_detail
    return GateResult(True, PROCEED, "코드 게이트 통과", report, details=details)


def _rubric_detail(rubric: tuple[Any, Any] | None) -> dict[str, Any]:
    """선별 게이트에 걸리는 루브릭 정보 — `select`(선별) 트랙만 반영한다.

    작성 전용 항목과 작성 전용 프롬프트는 선별 판단에 섮이지 않는다(반대도 마찬가지).
    """
    if not rubric:
        return {}
    from ..rubric import EVIDENCE_CAP, NON_ESSAY_GENRES, effective_weights, selection_weights

    cfg, state = rubric
    if not cfg or not state:
        return {}
    weights = effective_weights(cfg, state, "select")
    return {
        "genre": state.genre,
        "genre_label": weights["genre_label"],
        "selection_weights": selection_weights(cfg, state, "select"),
        "category_weights": weights["category_weights"],
        "checked_subcriteria": weights["checked_subcriteria"],
        "write_subcriteria": list(state.write),
        "memo": state.memo,
        "evidence_cap": EVIDENCE_CAP if state.genre in NON_ESSAY_GENRES else 0.0,
    }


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
