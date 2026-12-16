"""Phase 1 코드 게이트·린터 단위 테스트 (API 키 없이 통과)."""

from __future__ import annotations

from src.config import load_effective
from src.gates.linter import lint, lint_pack_text
from src.gates.pre_filter import (
    SILENT_CONSTITUTION,
    SILENT_DUPLICATE,
    SILENT_REJECTED,
    content_hash,
    run_pre_filter,
)
from src.store import Store


def test_lint_flags_cliche_and_missing_evidence():
    report = lint("AI 시대가 오고 있다. 코닥처럼 되지 않으려면 혁신적인 문화가 답이다.")
    assert "코닥" in report.cliche_hits
    assert "혁신적인" in report.hype_hits
    assert report.has_evidence is False
    assert report.generic_ratio > 0


def test_lint_finds_real_evidence():
    report = lint(
        "METR가 2025년 7월 10일 발표한 실험에서 개발자 16명이 과제 246개를 처리했고 완료 시간이 19% 늘었다."
    )
    assert report.has_evidence is True
    assert report.evidence_strength >= 2
    assert any("19%" in figure for figure in report.figures)


def test_contrast_pattern_and_banned_phrase():
    report = lint("통제는 프롬프트가 아니라 구조다. 혁신적인 접근이 필요하다.", ["혁신적인"])
    assert report.contrast_count == 1
    assert report.banned_hits == ["혁신적인"]


def test_pack_lint_reports_banned_phrases():
    problems = lint_pack_text("이 구간은 혁신적인 전환이 아니라 게임체인저다.", ["혁신적인", "게임체인저"])
    assert problems
    assert any("금지 구문" in p for p in problems)


def test_content_hash_changes_with_correction():
    before = {"title": "t", "body": "19% 늘었다"}
    after = {"title": "t", "body": "18% 줄었다"}
    assert content_hash(before) != content_hash(after)
    assert content_hash(before).startswith("sha256:")


def test_gate_blocks_seen_event(project, event):
    store = Store(project / "state")
    ev = event("EV-1001")
    store.mark_seen("EV-1001", content_hash(ev), "ADOPT")
    cfg = load_effective(project)
    gate = run_pre_filter(ev, cfg, store)
    assert gate.proceed is False
    assert gate.verdict == SILENT_DUPLICATE


def test_gate_blocks_same_hash_different_id(project, event):
    store = Store(project / "state")
    ev = event("EV-1001")
    store.mark_seen("EV-9999", content_hash(ev), "ADOPT")
    cfg = load_effective(project)
    gate = run_pre_filter(ev, cfg, store)
    assert gate.verdict == SILENT_DUPLICATE
    assert gate.details["by"] == "content_hash"


def test_gate_blocks_cliche_only_text(project, event):
    store = Store(project / "state")
    cfg = load_effective(project)
    gate = run_pre_filter(event("EV-1003"), cfg, store)
    assert gate.proceed is False
    assert gate.verdict == SILENT_CONSTITUTION
    assert "실증 없음" in gate.reason


def test_gate_blocks_rejected_angle_as_near_miss(project, event):
    store = Store(project / "state")
    store.append("reject", {"event_id": "EV-1001", "angle_key": "measurement_gap", "permanent": True, "reason": "t"})
    cfg = load_effective(project)
    gate = run_pre_filter(event("EV-2003"), cfg, store)
    assert gate.verdict == SILENT_REJECTED
    assert gate.near_miss is True


def test_gate_passes_real_article(project, event):
    store = Store(project / "state")
    cfg = load_effective(project)
    gate = run_pre_filter(event("EV-1001"), cfg, store)
    assert gate.proceed is True
    assert gate.lint.has_evidence is True
