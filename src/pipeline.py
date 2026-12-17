"""5단계 파이프라인 실행.

Phase 1 코드 게이트 -> Phase 2 Deep Agents 판단 -> Phase 3 팩 생성 -> Phase 4 승인 대기
-> Phase 5 run 로그. 침묵 건은 산출물을 만들지 않고 로그만 남긴다.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any

from .agent.graph import CurationError, decide_event, missing_read_tools
from .agent.provider import Provider
from .agent.schemas import AgentOutput, Decision, MaterialPack
from .config import EffectiveConfig, ROOT
from .gates.linter import lint_pack_text
from .gates.pre_filter import content_hash, run_pre_filter
from .pack import pack_id, save_pack
from .rubric import RubricConfig, RubricState, active_criteria_prompt, load_config as load_rubric_config, load_state as load_rubric_state
from .store import Store
from .tools.workspace_tools import Workspace


@dataclass
class Context:
    root: Path
    store: Store
    provider: Provider
    cfg: EffectiveConfig
    run_id: str
    rubric: RubricConfig | None = None
    rubric_state: RubricState | None = None

    @property
    def runs_path(self) -> Path:
        path = self.root / "runs"
        path.mkdir(parents=True, exist_ok=True)
        return path / f"{self.run_id}.jsonl"

    @property
    def ws(self) -> Workspace:
        return Workspace(self.root, self.store, self.cfg.name)

    def rubric_pair(self) -> tuple[RubricConfig | None, RubricState | None]:
        """루브릭 설정·셋팅(없으면 프리셋 기본 장르로 만든다)."""
        if self.rubric is None:
            try:
                self.rubric = load_rubric_config(self.root)
            except Exception:
                return None, None
        if self.rubric_state is None:
            self.rubric_state = load_rubric_state(self.root, self.rubric, self.cfg.name)
        return self.rubric, self.rubric_state

    def log(self, **record: Any) -> None:
        record.setdefault("ts", datetime.now().astimezone().isoformat(timespec="seconds"))
        record.setdefault("run_id", self.run_id)
        record.setdefault("model", self.provider.name)
        with self.runs_path.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(record, ensure_ascii=False) + "\n")
        self.records.append(record)

    records: list[dict[str, Any]] = field(default_factory=list)


@dataclass
class EventResult:
    event: dict[str, Any]
    verdict: str
    reason: str
    gate: str
    source_hash: str
    near_miss: bool = False
    pack: MaterialPack | None = None
    pack_path: str = ""
    tools_used: list[str] = field(default_factory=list)
    details: dict[str, Any] = field(default_factory=dict)
    invalidation: dict[str, Any] | None = None

    @property
    def event_id(self) -> str:
        return str(self.event.get("event_id"))


BADGES = {
    "ADOPT": "🟢 ADOPT",
    "SILENT_DUPLICATE": "⚪ SILENT",
    "SILENT_CONSTITUTION": "🚫 SILENT",
    "SILENT_REJECTED": "🚫 SILENT",
    "UPDATE": "🟢 UPDATE",
    "INVALIDATED": "🟡 INVALIDATED",
}


def badge(verdict: str) -> str:
    return BADGES.get(verdict, verdict)


def validate_pack(pack: MaterialPack, cfg: EffectiveConfig) -> list[str]:
    problems: list[str] = []
    if len(pack.angles) != 3:
        problems.append(f"각도 {len(pack.angles)}개(3개 필요)")
    if len(pack.questions) < cfg.questions_per_pack:
        problems.append(f"질문 {len(pack.questions)}개({cfg.questions_per_pack}개 필요)")
    verified = [c for c in pack.claims if c.status.value == "verified"]
    if len(verified) < cfg.min_verified_facts:
        problems.append(f"verified 주장 {len(verified)}건 < 최소 {cfg.min_verified_facts}건")
    if cfg.require_field_case and not any(f.person and f.period for f in pack.facts):
        problems.append("실명·시기 팩트 없음")
    text = "\n".join(
        [pack.title, pack.counterargument.text]
        + [a.gist for a in pack.angles]
        + pack.questions
        + [f"{f.person} {f.event_name} {f.figure}" for f in pack.facts]
    )
    problems.extend(lint_pack_text(text, cfg.banned_phrases))
    return problems


def _invalidate_previous(ctx: Context, correction: dict[str, Any], digest: str) -> dict[str, Any] | None:
    target = str(correction.get("corrects") or "")
    if not target:
        return None
    snap = ctx.store.snapshot()
    prior = snap.approved(target)
    if not prior:
        return None
    if prior.get("source_hash") == digest:
        return None
    record = ctx.store.append(
        "invalidate",
        {
            "event_id": target,
            "by_event": correction.get("event_id"),
            "reason": "정정 이벤트로 원문 해시가 바뀜",
            "old_source_hash": prior.get("source_hash"),
            "new_source_hash": digest,
            "diff": correction.get("changes") or [],
        },
    )
    ctx.store.materialize(ctx.root)
    return record


def process_event(event: dict[str, Any], ctx: Context) -> EventResult:
    event_id = str(event.get("event_id"))
    digest = content_hash(event)
    scenario = str(event.get("scenario", ""))
    snap = ctx.store.snapshot()
    rubric_cfg, rubric_state = ctx.rubric_pair()
    gate = run_pre_filter(
        event, ctx.cfg, ctx.store, snap,
        ledger=ctx.ws.ledger(),
        rubric=(rubric_cfg, rubric_state) if rubric_cfg and rubric_state else None,
    )

    if not gate.proceed:
        ctx.store.mark_seen(event_id, digest, gate.verdict)
        result = EventResult(
            event=event,
            verdict=gate.verdict,
            reason=gate.reason,
            gate="phase1",
            source_hash=digest,
            near_miss=gate.near_miss,
            details={"lint": gate.lint.summary(), **gate.details},
        )
        ctx.log(
            event_id=event_id,
            scenario=scenario,
            verdict=gate.verdict,
            gate="phase1",
            reason=gate.reason,
            source_hash=digest,
            near_miss=gate.near_miss,
        )
        return result

    try:
        rubric_block = (
            active_criteria_prompt(rubric_cfg, rubric_state, track="select")
            if rubric_cfg and rubric_state else None
        )
        output, trace, _messages = decide_event(event, ctx.ws, ctx.provider, ctx.cfg, rubric_block)
    except CurationError as exc:
        result = EventResult(
            event=event,
            verdict="ERROR",
            reason=str(exc),
            gate="phase2",
            source_hash=digest,
            details={"lint": gate.lint.summary()},
        )
        ctx.log(
            event_id=event_id,
            scenario=scenario,
            verdict="ERROR",
            gate="phase2",
            reason=str(exc),
            source_hash=digest,
        )
        return result

    invalidation = None
    if output.decision == Decision.UPDATE and event.get("type") == "correction":
        invalidation = _invalidate_previous(ctx, event, digest)

    if output.decision in (Decision.ADOPT, Decision.UPDATE) and output.pack is not None:
        output.pack.source_hash = digest
        problems = validate_pack(output.pack, ctx.cfg)
        if problems:
            verdict = "SILENT_CONSTITUTION"
            reason = "산출물 검증 실패: " + "; ".join(problems)
            ctx.store.mark_seen(event_id, digest, verdict)
            result = EventResult(
                event=event,
                verdict=verdict,
                reason=reason,
                gate="phase3",
                source_hash=digest,
                tools_used=trace,
                details={"pack_problems": problems},
            )
            ctx.log(
                event_id=event_id,
                scenario=scenario,
                verdict=verdict,
                gate="phase3",
                reason=reason,
                source_hash=digest,
                tools_used=trace,
                pack_id=pack_id(event_id),
            )
            return result

        notes = []
        if invalidation:
            notes.append("정정 반영: 기존 승인 무효화(INVALIDATED). 재승인 전에는 반영되지 않습니다.")
            notes.extend(str(c) for c in event.get("changes") or [])
        md_path, _json_path = save_pack(ctx.root, output.pack, event, notes)
        verdict = "INVALIDATED" if invalidation else output.decision.value
        result = EventResult(
            event=event,
            verdict=verdict,
            reason=output.reason,
            gate="phase2",
            source_hash=digest,
            pack=output.pack,
            pack_path=str(md_path.relative_to(ctx.root)),
            tools_used=trace,
            details={
                "lint": gate.lint.summary(),
                "missing_read_tools": missing_read_tools(trace),
                "correction_note": output.correction_note,
                "invalidation": invalidation,
            },
            invalidation=invalidation,
        )
        ctx.store.mark_seen(event_id, digest, verdict)
        ctx.log(
            event_id=event_id,
            scenario=scenario,
            verdict=verdict,
            gate="phase2",
            reason=output.reason,
            source_hash=digest,
            tools_used=trace,
            pack_id=pack_id(event_id),
            pack_path=result.pack_path,
        )
        return result

    verdict = output.decision.value
    result = EventResult(
        event=event,
        verdict=verdict,
        reason=output.reason,
        gate="phase2",
        source_hash=digest,
        tools_used=trace,
        details={
            "lint": gate.lint.summary(),
            "duplicate_of": output.duplicate_of,
            "missing_read_tools": missing_read_tools(trace),
        },
    )
    ctx.store.mark_seen(event_id, digest, verdict)
    ctx.log(
        event_id=event_id,
        scenario=scenario,
        verdict=verdict,
        gate="phase2",
        reason=output.reason,
        source_hash=digest,
        tools_used=trace,
    )
    return result


def load_events(root: Path, filename: str) -> list[dict[str, Any]]:
    path = root / "data" / filename
    if not path.exists():
        return []
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def find_event(ws: Workspace, event_id: str) -> dict[str, Any] | None:
    return ws.article(event_id)


def default_root() -> Path:
    return ROOT
