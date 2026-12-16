"""프리셋: 3종 기본값 · 한 줄 오버라이드 · 한 줄로 생성/수정하는 대화형 흐름."""

from __future__ import annotations

import yaml

from src.config import activate_preset, list_presets, load_effective, read_persona, read_preset
from src.pipeline import process_event
from src.preset_wizard import create_preset, edit_preset, missing_fields, parse_brief_rules


def test_three_default_presets_exist(project):
    names = {row["name"] for row in list_presets(project)}
    assert {"columnist_builder", "newsletter_curator", "beginner_explainer"} <= names


def test_activate_and_load(project):
    activate_preset(project, "newsletter_curator")
    assert read_persona(project)["preset"] == "newsletter_curator"
    cfg = load_effective(project)
    assert cfg.name == "newsletter_curator"
    assert cfg.min_verified_facts == 1
    assert cfg.angle_styles[0] == "timeline_context"
    # 주석이 살아 있어야 한 줄 수정이 쉽다
    persona_text = (project / "config" / "persona.yaml").read_text(encoding="utf-8")
    assert "이 파일 한 줄만 바꿔도" in persona_text


def test_one_line_override(project):
    activate_preset(project, "columnist_builder")
    from src.config import set_persona_field

    set_persona_field(project, "audience", "비전공 실무자")
    cfg = load_effective(project)
    assert cfg.audience == "비전공 실무자"
    assert "audience" in cfg.overrides


# --------------------------------------------------------------- 생성
def test_sufficient_one_liner_creates_without_questions(project):
    result = create_preset(project, "과장 빼고 개발자 실무 실패담만 뽑아줘", offline=True)
    assert result["asked"] == []
    data = yaml.safe_load(result["path"].read_text(encoding="utf-8"))
    assert data["audience"] == "현업 개발자"
    assert data["tone"] == "과장 없이 사실만"
    assert data["selection_criteria"]["require_field_case"] is True
    assert data["angle_styles"][0] == "field_case"
    assert "혁신적인" in data["banned_phrases"]
    assert read_persona(project)["preset"] == result["name"], "생성 직후 활성화된다"
    assert load_effective(project).name == result["name"]


def test_created_preset_changes_run_output(project, event, make_ctx):
    result = create_preset(project, "과장 빼고 개발자 실무 실패담만 뽑아줘", offline=True)
    ctx = make_ctx(preset=result["name"])
    res = process_event(event("EV-1001"), ctx)
    assert res.verdict == "ADOPT"
    assert res.pack is not None
    assert res.pack.angles[0].key == "field_case"


def test_vague_one_liner_asks_only_missing_fields(project):
    asked: list[str] = []

    def asker(question: str) -> str:
        asked.append(question)
        return ""

    result = create_preset(project, "AI 뉴스 골라줘", offline=True, asker=asker)
    assert len(asked) == 3
    assert any("누구에게" in q for q in asked)
    assert any("톤" in q for q in asked)
    assert any("선별 기준" in q for q in asked)
    data = yaml.safe_load(result["path"].read_text(encoding="utf-8"))
    assert data["audience"] == "일반 독자"
    assert data["tone"] == "담백하게"
    assert set(result["asked"]) == {"audience", "tone", "criteria"}


def test_partial_one_liner_asks_only_what_is_missing(project):
    asked: list[str] = []

    def asker(question: str) -> str:
        asked.append(question)
        return "비전공 독자"

    parse, _ = parse_brief_rules("개발자 실패담만 뽑아줘")
    assert missing_fields(parse) == ["tone"]
    create_preset(project, "개발자 실패담만 뽑아줘", offline=True, asker=asker)
    assert len(asked) == 1
    assert "톤" in asked[0]


# --------------------------------------------------------------- 수정
def test_edit_existing_preset_with_one_line(project):
    before = read_preset(project, "newsletter_curator")
    assert before["tone"] == "차분한 브리핑"

    result = edit_preset(project, "newsletter_curator", "실패담 필수 조건 빼고 톤을 쉽게 바꿔줘", offline=True)
    data = yaml.safe_load(result["path"].read_text(encoding="utf-8"))
    assert result["asked"] == []
    assert data["selection_criteria"]["require_field_case"] is False
    assert data["tone"] == "쉬운 말로"
    assert data["audience"] == before["audience"], "언급 없는 항목은 그대로 둔다"


def test_edit_custom_preset_keeps_name_and_file(project):
    created = create_preset(project, "과장 빼고 개발자 실패담만 뽑아줘", offline=True)
    result = edit_preset(project, created["name"], "검증된 수치 2건 이상만", offline=True)
    data = yaml.safe_load(result["path"].read_text(encoding="utf-8"))
    assert result["name"] == created["name"]
    assert data["selection_criteria"]["min_verified_facts"] == 2


def test_ambiguous_edit_asks_intent(project):
    asked: list[str] = []

    def asker(question: str) -> str:
        asked.append(question)
        return "톤을 짧게"

    result = edit_preset(project, "columnist_builder", "좀 손봐줘", offline=True, asker=asker)
    assert asked and "어떤 부분" in asked[0]
    data = yaml.safe_load(result["path"].read_text(encoding="utf-8"))
    assert data["tone"] == "짧고 건조하게"


def test_edited_preset_changes_next_pack(project, event, make_ctx):
    edit_preset(project, "beginner_explainer", "반론 중심으로 바꿔줘", offline=True)
    ctx = make_ctx(preset="beginner_explainer")
    res = process_event(event("EV-9001"), ctx)
    assert res.verdict == "ADOPT"
    assert res.pack is not None
    assert res.pack.angles[0].key == "counter_view"
