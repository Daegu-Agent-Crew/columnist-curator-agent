"""S1~S5 회귀 테스트. 오프라인 기준 모델로 Deep Agents 그래프를 그대로 돌린다."""

from __future__ import annotations

from pathlib import Path

import yaml

from src.approval import approve, reject, undo
from src.config import load_effective, set_persona_field
from src.pack import find_pack
from src.pipeline import process_event
from src.store import Store


# --------------------------------------------------------------- S1
def test_s1_adopt_builds_pack(project, event, make_ctx):
    ctx = make_ctx()
    res = process_event(event("EV-1001"), ctx)

    assert res.verdict == "ADOPT"
    assert res.pack is not None
    assert len(res.pack.angles) == 3
    assert len(res.pack.questions) == 3
    assert res.pack.facts, "실명·시기·수치 팩트가 있어야 한다"
    assert any(c.status.value == "verified" for c in res.pack.claims)
    assert res.pack.counterargument.text
    assert Path(project / res.pack_path).exists()
    assert Path(project / "runs" / f"{ctx.run_id}.jsonl").exists()

    # 읽기 도구 4종을 실제로 호출했는가 (작업 완수 항목)
    for tool in ("read_article_raw", "read_published_ledger", "read_rejected_angles", "read_persona_and_constitution"):
        assert tool in res.tools_used

    pack_json = find_pack(project, "EV-1001")
    assert pack_json is not None
    assert pack_json["source_hash"].startswith("sha256:")


# --------------------------------------------------------------- S2
def test_s2_duplicate_is_silent(project, event, make_ctx):
    ctx = make_ctx()
    res = process_event(event("EV-1002"), ctx)
    assert res.verdict == "SILENT_DUPLICATE"
    assert "PUB-001" in res.reason
    assert res.pack is None
    assert not list((project / "outputs" / "ready").glob("*ev-1002*"))


# --------------------------------------------------------------- S3
def test_s3_cliche_is_silent(project, event, make_ctx):
    ctx = make_ctx()
    res = process_event(event("EV-1003"), ctx)
    assert res.verdict == "SILENT_CONSTITUTION"
    assert res.gate == "phase1"
    assert res.pack is None


# --------------------------------------------------------------- S4
def test_s4_correction_invalidates_approval(project, event, make_ctx):
    ctx = make_ctx()
    process_event(event("EV-1001"), ctx)
    record = approve(project, ctx.store, "EV-1001")
    assert record["status"] == "APPROVED"
    old_hash = record["source_hash"]
    assert record["claim_summary"]["verified"] >= 2
    assert record["coverage"] in {"engaged", "dodged", "missing"}

    res = process_event(event("EV-1001-C1"), ctx)
    assert res.verdict == "INVALIDATED"
    assert res.invalidation is not None
    assert len(res.invalidation["diff"]) == 4

    snap = ctx.store.snapshot()
    approved = snap.approvals["EV-1001"]
    assert approved["status"] == "INVALIDATED"
    assert approved["old_source_hash"] if "old_source_hash" in approved else True
    assert approved["invalidated_by"] == "EV-1001-C1"
    assert approved["source_hash"] == old_hash, "기존 승인 레코드는 원래 근거를 보존한다"
    assert snap.approved("EV-1001") is None

    # 재승인하면 다시 APPROVED 로 돌아온다
    approve(project, ctx.store, "EV-1001")
    assert ctx.store.snapshot().approved("EV-1001") is not None


# --------------------------------------------------------------- S5 A/B
def test_s5a_single_reject_is_isolated(project, event, make_ctx):
    ctx = make_ctx()
    process_event(event("EV-2001"), ctx)
    info = reject(project, ctx.store, "EV-2001", reason="한 번만 거절")
    assert info["mode"] == "temp"
    assert info["promoted"] is False
    snap = ctx.store.snapshot()
    assert "EV-2001" in snap.temp_rejected
    assert snap.rejected_angles == {}


def test_s5a_second_reject_promotes_and_followup_is_silent(project, event, make_ctx):
    ctx = make_ctx()
    process_event(event("EV-2001"), ctx)
    reject(project, ctx.store, "EV-2001", reason="첫 거절")
    process_event(event("EV-2002"), ctx)
    info = reject(project, ctx.store, "EV-2002", reason="두 번째 거절")
    assert info["promoted"] is True
    assert info["reject_count"] == 2

    snap = ctx.store.snapshot()
    assert "measurement_gap" in snap.rejected_angles
    directive = (project / "config" / "editorial_directive.md").read_text(encoding="utf-8")
    assert "measurement_gap" in directive

    res = process_event(event("EV-2003"), ctx)
    assert res.verdict == "SILENT_REJECTED"
    assert res.near_miss is True
    assert res.pack is None


def test_s5b_permanent_reject_skips_promotion_wait(project, event, make_ctx):
    ctx = make_ctx()
    process_event(event("EV-2001"), ctx)
    info = reject(project, ctx.store, "EV-2001", permanent=True, reason="영구")
    assert info["mode"] == "permanent"
    assert info["promoted"] is True
    assert ctx.store.snapshot().temp_rejected == {}


def test_s5b_undo_rolls_back_and_excludes_from_learning(project, event, make_ctx):
    ctx = make_ctx()
    process_event(event("EV-2001"), ctx)
    reject(project, ctx.store, "EV-2001", reason="첫 거절")
    process_event(event("EV-2002"), ctx)
    reject(project, ctx.store, "EV-2002", reason="두 번째 거절")
    assert "measurement_gap" in ctx.store.snapshot().rejected_angles

    info = undo(project, ctx.store, "EV-2002")
    assert info["cancelled"]["kind"] == "reject"
    snap = ctx.store.snapshot()
    assert snap.rejected_angles == {}
    assert "EV-2001" in snap.temp_rejected
    directive = (project / "config" / "editorial_directive.md").read_text(encoding="utf-8")
    assert "_아직 학습된 규칙이 없습니다._" in directive

    # 취소 이벤트가 원장에 남아 학습 표본에서 빠진다
    history = ctx.store.read_history()
    assert any(rec["kind"] == "undo" for rec in history)
    assert len([r for r in history if r["kind"] == "reject"]) == 2


def test_undo_approval(project, event, make_ctx):
    ctx = make_ctx()
    process_event(event("EV-1001"), ctx)
    approve(project, ctx.store, "EV-1001")
    assert ctx.store.snapshot().approved("EV-1001") is not None
    undo(project, ctx.store, "EV-1001")
    assert ctx.store.snapshot().approved("EV-1001") is None


# --------------------------------------------------------------- S5 C 개인화
def test_s5c_one_line_persona_changes_pack(project, event, make_ctx):
    ctx = make_ctx()
    first = process_event(event("EV-1001"), ctx)
    assert first.pack is not None
    before_angles = [a.gist for a in first.pack.angles]
    before_questions = list(first.pack.questions)

    set_persona_field(project, "audience", "AI 자동화로 부업하는 비전공 실무자")
    (project / "state" / "seen_events.json").unlink()

    ctx2 = make_ctx(run_id="test-run-2")
    assert ctx2.cfg.audience == "AI 자동화로 부업하는 비전공 실무자"
    second = process_event(event("EV-1001"), ctx2)
    assert second.pack is not None
    after_angles = [a.gist for a in second.pack.angles]
    after_questions = list(second.pack.questions)

    assert before_angles != after_angles
    assert before_questions != after_questions
    assert any("비전공" in q for q in after_questions)


def test_preset_switch_changes_verdict(project, event, make_ctx):
    """기본 프리셋은 verified 2건을 요구하고, 입문자 프리셋은 1건이면 채택한다."""
    strict = make_ctx(preset="columnist_builder")
    assert process_event(event("EV-9001"), strict).verdict == "SILENT_CONSTITUTION"

    loose_dir = project / "state-loose"
    loose = make_ctx(preset="beginner_explainer", run_id="loose", state_dir=loose_dir)
    res = process_event(event("EV-9001"), loose)
    assert res.verdict == "ADOPT"
    assert res.pack is not None
    assert [a.key for a in res.pack.angles][0] == load_effective(project, "beginner_explainer").angle_styles[0]


def test_pack_markdown_has_no_decorative_noise(project, event, make_ctx):
    ctx = make_ctx()
    res = process_event(event("EV-1001"), ctx)
    text = Path(project / res.pack_path).read_text(encoding="utf-8")
    assert "## 첫 문단 각도" in text
    assert "4. 내 한 줄 직접 입력" in text
    assert "## 작가에게 묻는 질문" in text
    assert "│" not in text and "┌" not in text
