"""이슈 #6 — 초안함 대화형 수정(`draft_revisions` / `revise`) 테스트.

배포 미니앱(sqlite)과 같은 스키마 의미를 저장소 파일(`state/drafts.json`,
`state/draft_revisions.jsonl`)에서 검증한다. 모델 호출은 가짜 생성기로 바꿔 끼운다.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from src.agent.writer import save_draft
from src.drafts import (
    KIND_DRAFT,
    KIND_INSTRUCTION,
    KIND_RESPONSE,
    DraftError,
    append_revisions,
    format_history_rows,
    get_draft,
    latest_text,
    list_drafts,
    migrate_draft_revisions,
    read_revisions,
    restore_version,
    revise_draft,
    split_revision,
    versions_of,
)
from src.rubric import evaluate_text, load_config, state_for_genre

GOOD = """AI 도구를 허용한 숙련 개발자의 작업 시간은 오히려 19% 늘었다.

METR 연구진(Joel Becker·Nate Rush)이 2025년 2월부터 6월까지 16명의 개발자에게 246개 과제를 배정한 무작위 대조 실험에서, AI를 쓴 조건의 완료 시간이 평균 19% 늘었다(95% CI 1~41%).

그러나 개발자들은 실험 전 24% 단축을 예상했고, 실험 뒤에도 20% 줄었다고 믿었다. 즉 체감과 측정이 갈라졌다.

반면 표본이 16명뿐이고 과제 난이도가 고르지 않았다는 반론은 타당하다. 다만 2025년 신뢰구간 하한이 1%라는 사실은 그 반론을 지우지 못한다.

따라서 남는 판단 규칙은 하나다. 체감 대신 사전에 정한 측정값을 본다."""

BETTER = GOOD + """

현장 기록은 2026년 3월 사내 파일럿으로 다시 확인됐다. 42명이 같은 과제를 받았고 완료 시간은 12% 늘었다."""


@pytest.fixture
def rubric():
    return load_config()


@pytest.fixture
def state(rubric):
    return state_for_genre(rubric, "essay")


def _make_draft(project: Path, rubric, state, text: str = GOOD, model: str = "offline:draft-template") -> str:
    result = evaluate_text(rubric, state, text)
    save_draft(project, "EV-1001", text, result, {
        "title": "METR 실험", "angle_label": "1 · measurement_gap", "model": model,
    })
    return str(list_drafts(project)[0]["draft_id"])


def _fake_generate(text: str, model: str = "fake:model"):
    calls = {"n": 0, "prompt": ""}

    def generate(prompt: str) -> tuple[str, str]:
        calls["n"] += 1
        calls["prompt"] = prompt
        return text, model

    return generate, calls


# --------------------------------------------------------------- 기존 초안 이관
def test_existing_markdown_draft_is_migrated_to_v1(project, rubric, state):
    """`outputs/drafts/` 의 옛 초안은 처음 볼 때 kind=draft 1번 버전으로 옮겨진다."""
    out_dir = project / "outputs" / "drafts"
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "ev-1001-1.md").write_text(
        "# 초안 · METR 실험\n\n- 이벤트: EV-1001 · 각도: 1 · measurement_gap · 모델: offline:draft-template\n"
        f"- 루브릭: v2.0.0-calibrated · 장르 essay · PASS 91.25/89.0\n\n---\n\n{GOOD}\n\n---\n\n"
        "## 루브릭 채점\n\n```\nPASS\n```\n",
        encoding="utf-8",
    )
    drafts = list_drafts(project)
    assert len(drafts) == 1
    assert drafts[0]["draft_id"] == "DR-1"
    assert "19%" in drafts[0]["content"]
    assert read_revisions(project, "DR-1") == []

    moved = migrate_draft_revisions(project, rubric, state)
    assert moved == 1
    rows = read_revisions(project, "DR-1")
    assert [r["kind"] for r in rows] == [KIND_DRAFT]
    assert rows[0]["rev_id"] == "RV-1" and rows[0]["seq"] == 1
    assert "19%" in rows[0]["content"]
    assert rows[0]["score"]["total"] is not None
    # 두 번째 호출은 아무것도 더하지 않는다
    assert migrate_draft_revisions(project, rubric, state) == 0


# --------------------------------------------------------------- 수정 3줄 순서
def test_revise_appends_instruction_response_draft_in_order(project, rubric, state):
    draft_id = _make_draft(project, rubric, state)
    generate, calls = _fake_generate("[코멘트] 첫 문단을 세 문장으로 줄였습니다.\n[본문]\n" + BETTER)

    info = revise_draft(
        project, draft_id, "첫 문단을 3문장으로 줄여라",
        generate=generate, cfg=rubric, state=state, rubric_block="[루브릭] 테스트",
    )

    rows = read_revisions(project, draft_id)
    assert [r["kind"] for r in rows] == [KIND_DRAFT, KIND_INSTRUCTION, KIND_RESPONSE, KIND_DRAFT]
    assert [r["rev_id"] for r in rows] == ["RV-1", "RV-2", "RV-3", "RV-4"]
    assert rows[1]["content"] == "첫 문단을 3문장으로 줄여라"
    assert "줄였습니다" in rows[2]["comment"] and "루브릭" in rows[2]["comment"]
    assert rows[3]["model_used"] == "fake:model"
    assert info["version"] == 2
    assert latest_text(project, get_draft(project, draft_id))[0] == BETTER.strip()
    assert get_draft(project, draft_id)["content"] == BETTER.strip()
    # 지시와 새 본문, 그 직전 점수가 프롬프트에 들어간다
    assert "첫 문단을 3문장으로 줄여라" in calls["prompt"]
    assert "19% 늘었다" in calls["prompt"]
    assert "현재 자체 채점" in calls["prompt"]


def test_revise_uses_latest_version_as_basis(project, rubric, state):
    draft_id = _make_draft(project, rubric, state)
    first, _ = _fake_generate("[코멘트] a\n[본문]\n" + BETTER)
    revise_draft(project, draft_id, "보강", generate=first, cfg=rubric, state=state)

    second, calls = _fake_generate("[코멘트] b\n[본문]\n" + BETTER + "\n\n한 문단을 더 붙였다.")
    revise_draft(project, draft_id, "한 문단 더", generate=second, cfg=rubric, state=state)
    assert "42명이 같은 과제를 받았고" in calls["prompt"]  # 두 번째 버전 본문이 기준
    assert [r["kind"] for r in read_revisions(project, draft_id)][-1] == KIND_DRAFT
    assert len(versions_of(read_revisions(project, draft_id))) == 3


# --------------------------------------------------------------- 점수 변화
def test_revise_reports_score_delta(project, rubric, state):
    draft_id = _make_draft(project, rubric, state)
    before = versions_of(read_revisions(project, draft_id))[-1]["score"]["total"]
    generate, _ = _fake_generate("[코멘트] 근거 보강\n[본문]\n" + BETTER)
    info = revise_draft(project, draft_id, "근거를 보강해라", generate=generate, cfg=rubric, state=state)

    assert info["prev_total"] == pytest.approx(before, abs=0.01)
    assert info["total"] == info["rubric"]["standard_total_score"]
    assert info["delta"] == pytest.approx(info["total"] - before, abs=0.02)
    assert "→" in info["response_comment"]
    assert info["rubric"]["verdict"] in {"PASS", "FAIL"}


# --------------------------------------------------------------- 실패 = 이력 불변
def test_generate_failure_leaves_history_untouched(project, rubric, state):
    draft_id = _make_draft(project, rubric, state)
    before = read_revisions(project, draft_id)

    def boom(_prompt: str):
        raise RuntimeError("Gemini 호출 실패")

    with pytest.raises(RuntimeError):
        revise_draft(project, draft_id, "고쳐라", generate=boom, cfg=rubric, state=state)
    assert read_revisions(project, draft_id) == before


def test_empty_result_is_rejected_without_writing(project, rubric, state):
    draft_id = _make_draft(project, rubric, state)
    before = read_revisions(project, draft_id)
    generate, _ = _fake_generate("[코멘트] 비었음\n[본문]\n짧음")
    with pytest.raises(DraftError):
        revise_draft(project, draft_id, "고쳐라", generate=generate, cfg=rubric, state=state)
    assert read_revisions(project, draft_id) == before
    assert get_draft(project, draft_id)["content"] == GOOD.strip()


def test_blank_instruction_and_unknown_draft_are_rejected(project, rubric, state):
    draft_id = _make_draft(project, rubric, state)
    before = read_revisions(project, draft_id)
    generate, calls = _fake_generate("[본문]\n" + BETTER)
    with pytest.raises(DraftError):
        revise_draft(project, draft_id, "   ", generate=generate, cfg=rubric, state=state)
    with pytest.raises(DraftError):
        revise_draft(project, "DR-99", "고쳐라", generate=generate, cfg=rubric, state=state)
    assert calls["n"] == 0
    assert read_revisions(project, draft_id) == before


# --------------------------------------------------------------- 과거 버전 조회·복사
def test_restore_version_brings_old_body_back(project, rubric, state):
    draft_id = _make_draft(project, rubric, state)
    generate, _ = _fake_generate("[코멘트] 줄임\n[본문]\n" + BETTER)
    revise_draft(project, draft_id, "늘려라", generate=generate, cfg=rubric, state=state)

    info = restore_version(project, draft_id, 1)
    assert info["copied"] == 1 and info["version"] == 3
    assert latest_text(project, get_draft(project, draft_id))[0] == GOOD.strip()
    rows = read_revisions(project, draft_id)
    assert rows[-1]["comment"] == "v1 복사"
    with pytest.raises(DraftError):
        restore_version(project, draft_id, 9)


# --------------------------------------------------------------- 형식·이력 출력
def test_split_revision_reads_comment_and_body():
    comment, body = split_revision("[코멘트] 문단을 줄였다\n[본문]\n한 문단.\n\n두 문단.")
    assert comment == "문단을 줄였다"
    assert body == "한 문단.\n\n두 문단."
    assert split_revision("본문만 있음")[1] == "본문만 있음"


def test_history_rows_render_versions_and_instructions(project, rubric, state):
    draft_id = _make_draft(project, rubric, state)
    generate, _ = _fake_generate("[코멘트] b\n[본문]\n" + BETTER)
    revise_draft(project, draft_id, "보강", generate=generate, cfg=rubric, state=state)

    lines = format_history_rows(read_revisions(project, draft_id))
    assert len(lines) == 4
    assert lines[0].startswith("RV-1") and "v1" in lines[0] and "본문" in lines[0]
    assert "지시" in lines[1] and "보강" in lines[1]
    assert "응답" in lines[2]
    assert "v2" in lines[3]


def test_revision_file_is_append_only_jsonl(project, rubric, state):
    draft_id = _make_draft(project, rubric, state)
    append_revisions(project, draft_id, [{"kind": KIND_INSTRUCTION, "content": "지시"}])
    path = project / "state" / "draft_revisions.jsonl"
    rows = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]
    assert rows[-1]["kind"] == KIND_INSTRUCTION and rows[-1]["seq"] == 2
    assert all("score_json" in row for row in rows)
