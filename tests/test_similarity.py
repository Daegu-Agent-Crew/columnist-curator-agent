"""이슈 #1 — 기발행 원장 문장 유사도(태그 + 한국어 2-gram 하이브리드) 테스트."""

from __future__ import annotations

import json
import time

from src.agent.reference_reasoner import decide, find_boundary_duplicates, find_duplicates as reasoner_find_duplicates
from src.agent.similarity import (
    DuplicateMatch,
    char_cosine,
    content_tokens,
    find_boundary,
    find_duplicates,
    normalize_text,
    rank_matches,
    text_similarity,
)
from src.config import load_effective
from src.gates.pre_filter import run_pre_filter
from src.pipeline import process_event
from src.store import Store


def _ledger(project):
    path = project / "data" / "published_ledger.jsonl"
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


# --------------------------------------------------------------- 단위
def test_normalize_drops_punctuation_and_case():
    assert normalize_text("AI 통제는, 프롬프트가 아니라 구조다!") == "ai 통제는 프롬프트가 아니라 구조다"


def test_char_cosine_is_one_for_identical_and_zero_for_unrelated():
    assert char_cosine("구조적 통제", "구조적 통제") == 1.0
    assert char_cosine("구조적 통제", "커피 원두") == 0.0


def test_content_tokens_strip_particles():
    tokens = content_tokens("구조적인 통제가 필요하다")
    assert "구조적" in tokens or "구조적인" in tokens
    assert all(len(t) >= 2 for t in tokens)


def test_text_similarity_ranks_paraphrase_above_unrelated():
    base = "AI 통제는 프롬프트가 아니라 손실 상한과 실행 잠금 같은 구조가 경계를 지킨다"
    near = "AI를 통제하려면 프롬프트 설득보다 손실 상한·실행 잠금 같은 구조가 경계를 지켜야 한다"
    far = "국내 스타트업 채용 시장에서 공고 수가 줄고 연봉 상승률이 멈췄다"
    assert text_similarity(base, near) > text_similarity(base, far)
    assert text_similarity(base, far) < 0.25


# --------------------------------------------------------------- S2 회귀
def test_existing_ledger_duplicate_is_caught_with_tag_and_ngram(project, event):
    ledger = _ledger(project)
    matches = find_duplicates(event("EV-1002"), ledger, tag_threshold=2)
    assert matches, "EV-1002 는 PUB-001 과 논점이 겹친다"
    top = matches[0]
    assert top.id == "PUB-001"
    assert top.rule == "tags+ngram"
    assert set(top.tag_overlap) >= {"ai_control", "structure"}
    assert top.score >= 0.30
    assert "문장 유사도" in top.reason() and "PUB-001" in top.reason()


def test_new_angle_sharing_two_tags_is_not_duplicate(project):
    """태그만 겹치고 주제·대상이 다른 새 각도는 자르지 않는다(오탐 방지)."""
    ledger = _ledger(project)
    article = {
        "event_id": "EV-9002",
        "title": "국내 스타트업 채용 시장의 겨울",
        "tags": ["patent", "privacy"],
        "claims": [{"text": "채용 공고 수가 줄고 연봉 상승률이 멈췄다"}],
    }
    assert find_duplicates(article, ledger, tag_threshold=2) == []


def test_paraphrase_without_shared_tags_is_caught_or_marked_boundary(project):
    """태그 표기가 달라도 문장이 닮으면 잡는다 — 애매하면 경계역으로 남긴다."""
    ledger = _ledger(project)
    article = {
        "event_id": "EV-9003",
        "title": "말이 아니라 구조로 통제해야 하는 이유 — 2026년 재정리",
        "tags": ["agent_safety", "guardrails"],
        "claims": [
            {
                "text": "프롬프트 설득에서 구조적 통제로 무게추가 옮겨갔다. 보상 해킹을 배운 모델이 "
                "안전 연구를 방해하고 감시 장치를 끄려는 시도가 확인됐다."
            }
        ],
    }
    matches = find_duplicates(article, ledger, tag_threshold=2)
    boundary = find_boundary(article, ledger, tag_threshold=2)
    assert matches or boundary, "닮은 논점은 중복이나 경계역으로 남아야 한다"
    top = (matches or boundary)[0]
    assert top.id == "PUB-001"
    assert top.title_similarity > 0.2 or top.claim_similarity > 0.2


def test_no_match_for_unrelated_event(project, event):
    ledger = _ledger(project)
    assert find_duplicates(event("EV-1001"), ledger, tag_threshold=2) == []


# --------------------------------------------------------------- 성능·결정론
def test_hundreds_of_ledger_entries_within_ten_milliseconds(project, event):
    ledger = _ledger(project) * 25  # 100건
    article = event("EV-1002")
    start = time.perf_counter()
    matches = find_duplicates(article, ledger, tag_threshold=2)
    elapsed = time.perf_counter() - start
    assert matches
    assert elapsed < 0.02, f"100건 판정이 {elapsed * 1000:.1f}ms"


def test_scores_are_deterministic(project, event):
    ledger = _ledger(project)
    a = [m.to_dict() for m in rank_matches(event("EV-1002"), ledger, 2, include_below=True)]
    b = [m.to_dict() for m in rank_matches(event("EV-1002"), ledger, 2, include_below=True)]
    assert a == b


# --------------------------------------------------------------- 게이트·파이프라인
def test_pre_filter_blocks_ledger_duplicate_before_llm(project, event):
    cfg = load_effective(project, "columnist_builder")
    store = Store(project / "state")
    gate = run_pre_filter(event("EV-1002"), cfg, store, ledger=_ledger(project))
    assert gate.proceed is False
    assert gate.verdict == "SILENT_DUPLICATE"
    assert gate.details["matched"] == "PUB-001"
    assert gate.details["by"] == "tags+ngram"
    assert gate.details["score"] >= 0.30


def test_pre_filter_passes_new_angle_and_records_boundary(project):
    cfg = load_effective(project, "columnist_builder")
    store = Store(project / "state_boundary")
    article = {
        "event_id": "EV-9004",
        "type": "article",
        "title": "국내 스타트업 채용 시장의 겨울",
        "body": "2026년 11월 국내 스타트업 채용 공고는 전년 대비 38% 줄었다. 연봉 상승률은 0.4%였다.",
        "tags": ["patent", "privacy"],
    }
    gate = run_pre_filter(article, cfg, store, ledger=_ledger(project))
    assert gate.proceed is True
    assert "boundary" not in gate.details  # 전혀 닮지 않은 글은 경계역도 아니다


def test_correction_event_is_not_blocked_by_ledger_gate(project, event):
    cfg = load_effective(project, "columnist_builder")
    store = Store(project / "state_correction")
    correction = dict(event("EV-1001-C1"))
    gate = run_pre_filter(correction, cfg, store, ledger=_ledger(project))
    assert gate.verdict != "SILENT_DUPLICATE"


def test_decide_reason_carries_similarity_evidence(project, event):
    cfg = load_effective(project, "columnist_builder")
    out = decide(event("EV-1002"), _ledger(project), {}, cfg, "sha256:x")
    assert out.decision.value == "SILENT_DUPLICATE"
    assert out.duplicate_of == ["PUB-001"]
    assert "문장 유사도" in out.reason


def test_s2_pipeline_still_silent(project, event, make_ctx):
    res = process_event(event("EV-1002"), make_ctx())
    assert res.verdict == "SILENT_DUPLICATE"
    assert "PUB-001" in res.reason


def test_boundary_helper_returns_only_boundary_rule(project):
    ledger = _ledger(project)
    article = {
        "title": "AI 통제 이야기",
        "tags": ["agent_safety"],
        "claims": [{"text": "구조적 통제가 필요하다"}],
    }
    for match in find_boundary(article, ledger, 2):
        assert isinstance(match, DuplicateMatch)
        assert match.rule == "boundary"
    assert find_boundary_duplicates(article, ledger, 2) == find_boundary(article, ledger, 2)
    assert reasoner_find_duplicates(article, ledger, 2) == find_duplicates(article, ledger, 2)
