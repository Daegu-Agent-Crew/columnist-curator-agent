"""이슈 #3 — 통합 글 평가 루브릭(`2.0.0-calibrated`) 테스트."""

from __future__ import annotations

import json

import pytest

from src.agent.writer import DRAFT_RULES, build_writer_prompt, evaluate_draft, offline_draft
from src.config import load_effective
from src.gates.pre_filter import run_pre_filter
from src.rubric import (
    EVIDENCE_CAP,
    PASS_THRESHOLD,
    RubricError,
    active_criteria_prompt,
    apply_rules,
    default_state,
    effective_weights,
    evaluate_text,
    genre_for_preset,
    load_config,
    load_state,
    save_state,
    score,
    selection_weights,
    state_for_genre,
    toggle,
    toggle_fun,
    with_prompt_override,
)
from src.store import Store


@pytest.fixture
def rubric():
    return load_config()


GOOD_TEXT = """AI 도구를 허용한 숙련 개발자의 작업 시간은 오히려 19% 늘었다.

METR 연구진(Joel Becker·Nate Rush·Barnes·Rein)이 2025년 2월부터 6월까지 16명의 개발자에게 246개 과제를 배정한 무작위 대조 실험에서, AI를 쓴 조건의 완료 시간이 평균 19% 늘었다(95% CI 1~41%).

그러나 개발자들은 실험 전 24% 단축을 예상했고, 실험 뒤에도 20% 줄었다고 믿었다. 즉 체감과 측정이 갈라졌다.

반면 표본이 16명뿐이고 과제 난이도가 고르지 않았다는 반론은 타당하다. 다만 2025년 신뢰구간 하한이 1%라는 사실은 그 반론을 지우지 못한다.

따라서 남는 판단 규칙은 하나다. 체감 대신 사전에 정한 측정값을 본다."""

FLUFF_TEXT = """AI 시대가 오고 있다. 혁신적인 기업만 살아남는다.

매우 빠르게 변하는 세상에서 우리는 어쩌면 진짜로 준비해야 한다. 사실상 모든 기업이 AI를 도입해야 한다. 압도적인 변화가 온다.

우리는 전례 없는 변화 앞에 있다. 그래서 혁신적인 문화가 답이다. 정말로 혁신적인 문화가 답이다.

우리는 전례 없는 변화 앞에 있다. 그래서 혁신적인 문화가 답이다. 정말로 혁신적인 문화가 답이다.

코닥처럼 되지 않으려면 게임체인저가 되어야 한다. 압도적이다."""


# --------------------------------------------------------------- 설정
def test_config_loads_all_genres_and_criteria(rubric):
    assert rubric.version == "2.0.0-calibrated"
    assert rubric.pass_threshold == PASS_THRESHOLD == 89.0
    assert set(rubric.genres) == {"report", "blog", "essay", "marketing_copy"}
    assert len(rubric.categories) == 4
    assert len(rubric.subcriteria) == 10
    assert [f.id for f in rubric.fun_criteria] == [
        "fun_humor", "fun_gyeongsang_dialect", "fun_drip_punchline", "fun_storytelling_hook"
    ]
    assert rubric.validate() == []


def test_genre_presets_match_spec(rubric):
    assert len(rubric.genre("report").default_checked) == 10
    assert "cr_3_vocabulary_precision" not in rubric.genre("blog").default_checked
    essay = rubric.genre("essay")
    assert "ls_3_scannability" not in essay.default_checked
    assert "ep_1_concrete_evidence" not in essay.default_checked
    assert len(essay.default_checked) == 8
    assert len(rubric.genre("marketing_copy").default_checked) == 7
    assert rubric.genre("report").category_weights["evidence_persuasiveness"] == 0.30
    assert rubric.genre("marketing_copy").category_weights["logical_structure"] == 0.15


def test_bad_config_is_rejected_by_validation():
    data = json.loads(open("config/rubric_config.json", encoding="utf-8").read())
    data["standard_categories"][0]["subcriteria"][0]["weight_in_category"] = 0.9  # 합이 1.0 이 아님
    cfg = load_config(".", data=data) if False else None
    from src.rubric import load_config as _load

    with pytest.raises(RubricError):
        _load(".", data=data)


# --------------------------------------------------------------- 재정규화
def test_unchecking_renormalizes_within_category(rubric):
    state = state_for_genre(rubric, "report")
    state = toggle(state, rubric, "ls_3_scannability")
    weights = effective_weights(rubric, state)
    structure = weights["categories"]["logical_structure"]
    assert "ls_3_scannability" in structure["excluded"]
    assert abs(sum(structure["subweights"].values()) - 1.0) < 1e-6
    assert abs(structure["subweights"]["ls_1_macro_outline"] - 0.35 / 0.65) < 1e-5
    assert abs(weights["weight_sum"] - 1.0) < 1e-6


def test_essay_default_weights_are_normalized(rubric):
    weights = effective_weights(rubric, state_for_genre(rubric, "essay"))
    for info in weights["categories"].values():
        assert abs(sum(info["subweights"].values()) - 1.0) < 1e-6
    assert abs(sum(weights["category_weights"].values()) - 1.0) < 1e-6
    assert weights["category_weights"]["clarity_readability"] == 0.30


def test_category_cannot_be_emptied(rubric):
    state = state_for_genre(rubric, "essay")
    with pytest.raises(RubricError):
        toggle(toggle(state, rubric, "ls_1_macro_outline"), rubric, "ls_2_paragraph_cohesion")


def test_category_keeps_one_item_and_renormalizes(rubric):
    state = state_for_genre(rubric, "report")
    state = toggle(state, rubric, "ep_1_concrete_evidence")
    weights = effective_weights(rubric, state)
    evidence = weights["categories"]["evidence_persuasiveness"]
    assert evidence["subweights"] == {"ep_2_claim_grounding": 1.0}
    assert abs(weights["weight_sum"] - 1.0) < 1e-6
    # 대분류의 마지막 항목은 끌 수 없다(평가 축이 사라지지 않게).
    with pytest.raises(RubricError):
        toggle(state, rubric, "ep_2_claim_grounding")


# --------------------------------------------------------------- 재미 트랙 분리
def test_fun_criteria_are_isolated_from_standard_score(rubric):
    state = state_for_genre(rubric, "blog")
    state = toggle_fun(state, rubric, "fun_humor")
    subs = {s.id: 90.0 for s in rubric.subcriteria}
    base = score(rubric, state, subs, fun_scores={"fun_humor": 10.0})
    better = score(rubric, state, subs, fun_scores={"fun_humor": 100.0})
    assert base["standard_total_score"] == better["standard_total_score"]
    assert base["fun_scores"]["fun_humor"]["score"] == 10.0
    assert base["fun_isolated"] is True


def test_bonus_weight_applies_only_when_explicit(rubric):
    state = state_for_genre(rubric, "blog")
    state.fun_checked = ["fun_humor"]
    state.bonus_weight = 0.1
    subs = {s.id: 80.0 for s in rubric.subcriteria}
    result = score(rubric, state, subs, fun_scores={"fun_humor": 100.0})
    assert result["final_total_score"] > result["standard_total_score"]
    assert result["bonus_weight"] == 0.1


def test_unchecked_fun_criteria_are_ignored(rubric):
    state = state_for_genre(rubric, "essay")
    result = score(rubric, state, {s.id: 90.0 for s in rubric.subcriteria},
                   fun_scores={"fun_humor": 100.0})
    assert result["fun_scores"] == {}


# --------------------------------------------------------------- Cap Rule / 감점
def test_non_essay_without_evidence_is_capped_at_70(rubric):
    state = state_for_genre(rubric, "report")
    subs = {s.id: 95.0 for s in rubric.subcriteria}
    result = score(rubric, state, subs, has_evidence=False)
    ep1 = result["category_scores"]["evidence_persuasiveness"]["subcriteria"]["ep_1_concrete_evidence"]
    assert ep1["score"] == EVIDENCE_CAP == 70.0
    assert any("Cap Rule" in rule for rule in result["rules_applied"])


def test_essay_is_not_capped(rubric):
    state = state_for_genre(rubric, "essay")
    scores, applied = apply_rules(rubric, state, {"ep_1_concrete_evidence": 95.0}, has_evidence=False)
    assert scores["ep_1_concrete_evidence"] == 95.0
    assert applied == []


def test_report_tone_mix_costs_fifteen_points(rubric):
    state = state_for_genre(rubric, "report")
    scores, applied = apply_rules(rubric, state, {"ac_1_tone_consistency": 92.0}, tone_mixed=True)
    assert scores["ac_1_tone_consistency"] == 77.0
    assert any("문체 혼용" in rule for rule in applied)


# --------------------------------------------------------------- 판정·gap·priority
def test_fail_reports_gap_and_top_three_priority_fixes(rubric):
    state = state_for_genre(rubric, "blog")
    subs = {s.id: 60.0 for s in rubric.subcriteria}
    result = score(rubric, state, subs)
    assert result["verdict"] == "FAIL"
    assert result["gap_to_pass"] == pytest.approx(89.0 - result["final_total_score"], abs=0.02)
    assert 1 <= len(result["priority_fixes"]) <= 3
    assert all(":" in fix for fix in result["priority_fixes"])


def test_pass_has_no_priority_fixes(rubric):
    state = state_for_genre(rubric, "essay")
    result = score(rubric, state, {s.id: 93.0 for s in rubric.subcriteria})
    assert result["verdict"] == "PASS"
    assert result["gap_to_pass"] == 0.0
    assert result["priority_fixes"] == []


def test_evaluate_text_is_deterministic_and_discriminates(rubric):
    state = state_for_genre(rubric, "essay")
    good_a = evaluate_text(rubric, state, GOOD_TEXT)
    good_b = evaluate_text(rubric, state, GOOD_TEXT)
    fluff = evaluate_text(rubric, state, FLUFF_TEXT)
    assert good_a["final_total_score"] == good_b["final_total_score"]
    assert good_a["verdict"] == "PASS"
    assert fluff["verdict"] == "FAIL"
    assert fluff["gap_to_pass"] > 10
    assert fluff["signals"]["tone_mixed"] in (True, False)


def test_blog_fluff_triggers_cap_rule_end_to_end(rubric):
    state = state_for_genre(rubric, "blog")
    result = evaluate_text(rubric, state, FLUFF_TEXT)
    assert result["verdict"] == "FAIL"
    ep1 = result["category_scores"]["evidence_persuasiveness"]["subcriteria"]["ep_1_concrete_evidence"]
    assert ep1["score"] <= EVIDENCE_CAP


# --------------------------------------------------------------- 프롬프트
def test_prompt_contains_only_checked_criteria_and_anchors(rubric):
    state = state_for_genre(rubric, "essay")
    text = active_criteria_prompt(rubric, state)
    assert "90_100" in text
    assert "cr_1_core_message" in text
    assert "ls_3_scannability" not in text  # 에세이 기본 해제
    assert "ep_1_concrete_evidence" not in text
    assert "89.0" in text


def test_prompt_includes_item_level_override(rubric):
    state = with_prompt_override(state_for_genre(rubric, "essay"), "cr_1_core_message", "첫 문장에 숫자를 넣어라")
    text = active_criteria_prompt(rubric, state)
    assert "첫 문장에 숫자를 넣어라" in text
    assert "사용자 지정" in text


def test_report_prompt_carries_cap_and_tone_rules(rubric):
    text = active_criteria_prompt(rubric, state_for_genre(rubric, "report"))
    assert "최대 70점" in text
    assert "15점" in text


def test_selection_weights_map_curator_axes(rubric):
    weights = selection_weights(rubric, state_for_genre(rubric, "report"))
    assert set(weights) == {"cr_1_core_message", "ep_1_concrete_evidence", "ep_2_claim_grounding"}
    assert abs(sum(weights.values()) - (0.25 * 0.35 + 0.30 * 0.55 + 0.30 * 0.45)) < 1e-3


# --------------------------------------------------------------- Writer
def test_writer_prompt_injects_rubric_and_rules(project, event):
    from src.agent.schemas import MaterialPack
    from src.agent.reference_reasoner import build_pack, classify_claims
    from src.gates.pre_filter import content_hash

    cfg = load_effective(project, "columnist_builder")
    rubric_cfg = load_config(project)
    state = state_for_genre(rubric_cfg, "essay")
    article = event("EV-1001")
    pack = build_pack(article, classify_claims(article), cfg, content_hash(article))
    prompt = build_writer_prompt(pack, cfg, rubric_cfg, state, angle_id=1)
    assert "90_100" in prompt
    assert DRAFT_RULES[0] in prompt
    assert "ep_1_concrete_evidence" not in prompt  # 에세이 기본 해제
    assert "19%" in prompt


def test_offline_draft_is_deterministic(project, event):
    from src.agent.reference_reasoner import build_pack, classify_claims
    from src.gates.pre_filter import content_hash

    cfg = load_effective(project, "columnist_builder")
    article = event("EV-1001")
    pack = build_pack(article, classify_claims(article), cfg, content_hash(article))
    a = offline_draft(pack, cfg, 1)
    b = offline_draft(pack, cfg, 1)
    assert a == b
    assert "19%" in a
    assert "아니라" not in a


def test_offline_draft_passes_rubric(project, event):
    from src.agent.reference_reasoner import build_pack, classify_claims
    from src.gates.pre_filter import content_hash

    cfg = load_effective(project, "columnist_builder")
    rubric_cfg = load_config(project)
    state = state_for_genre(rubric_cfg, "essay")
    article = event("EV-1001")
    pack = build_pack(article, classify_claims(article), cfg, content_hash(article))
    result = evaluate_draft(offline_draft(pack, cfg, 1), rubric_cfg, state)
    assert result["verdict"] == "PASS", result


# --------------------------------------------------------------- 저장·마이그레이션
def test_state_roundtrip_and_preset_mapping(project, rubric):
    state = state_for_genre(rubric, "blog")
    state = toggle(state, rubric, "cr_1_core_message")
    state = with_prompt_override(state, "ac_1_tone_consistency", "존댓말 하나로 통일")
    path = save_state(project, state)
    assert path.exists()
    loaded = load_state(project, rubric, "columnist_builder")
    assert loaded.genre == "blog"
    assert "cr_1_core_message" not in loaded.checked
    assert loaded.prompt_overrides["ac_1_tone_consistency"] == "존댓말 하나로 통일"


def test_preset_to_genre_migration(rubric):
    assert genre_for_preset("columnist_builder") == "essay"
    assert genre_for_preset("newsletter_curator") == "blog"
    assert genre_for_preset("beginner_explainer") == "blog"
    assert genre_for_preset("무엇이든") == "essay"
    assert default_state(rubric, "newsletter_curator").genre == "blog"


# --------------------------------------------------------------- Curator 연결
def test_pre_filter_reports_rubric_selection_weights(project, event):
    cfg = load_effective(project, "columnist_builder")
    rubric_cfg = load_config(project)
    state = state_for_genre(rubric_cfg, "essay")
    store = Store(project / "state_rubric")
    gate = run_pre_filter(event("EV-1001"), cfg, store, rubric=(rubric_cfg, state))
    assert gate.proceed is True
    assert gate.details["rubric"]["genre"] == "essay"
    assert "cr_1_core_message" in gate.details["rubric"]["selection_weights"]


def test_pre_filter_report_genre_mentions_cap_rule(project):
    cfg = load_effective(project, "columnist_builder")
    rubric_cfg = load_config(project)
    state = state_for_genre(rubric_cfg, "report")
    store = Store(project / "state_rubric2")
    fluff = {
        "event_id": "EV-9100",
        "type": "article",
        "title": "AI 시대의 혁신",
        "body": "AI 시대가 오고 있다. 혁신적인 기업만 살아남는다. 우리는 준비해야 한다.",
        "tags": ["ai_general"],
    }
    gate = run_pre_filter(fluff, cfg, store, rubric=(rubric_cfg, state))
    assert gate.verdict == "SILENT_CONSTITUTION"
    assert "Cap Rule" in gate.reason
    assert gate.details["rubric"]["evidence_cap"] == EVIDENCE_CAP


# --------------------------------------------------------------- 이슈 #6 — 선별/작성 두 트랙
from src.rubric import RubricState, with_memo  # noqa: E402


def test_two_tracks_hold_separate_lists_and_share_one_item(rubric):
    state = state_for_genre(rubric, "report")
    assert state.select == state.write  # 장르 기본값은 두 트랙 동일

    state = toggle(state, rubric, "cr_3_vocabulary_precision", track="write")
    assert "cr_3_vocabulary_precision" not in state.write
    assert "cr_3_vocabulary_precision" in state.select  # 선별 트랙은 그대로
    assert "cr_3_vocabulary_precision" in state.checked  # 합집합

    state = toggle(state, rubric, "cr_3_vocabulary_precision", track="select")
    assert "cr_3_vocabulary_precision" not in state.select
    assert "cr_3_vocabulary_precision" not in state.write

    state = toggle(state, rubric, "cr_3_vocabulary_precision", track="select")
    state = toggle(state, rubric, "cr_3_vocabulary_precision", track="write")
    # 한 항목이 두 트랙에 동시에 켜져 있을 수 있다
    assert "cr_3_vocabulary_precision" in state.select
    assert "cr_3_vocabulary_precision" in state.write


def test_track_toggle_renormalizes_only_that_track(rubric):
    state = state_for_genre(rubric, "report")
    state = toggle(state, rubric, "ls_3_scannability", track="select")

    sel = effective_weights(rubric, state, "select")["categories"]["logical_structure"]
    wrt = effective_weights(rubric, state, "write")["categories"]["logical_structure"]
    assert "ls_3_scannability" in sel["excluded"]
    assert abs(sum(sel["subweights"].values()) - 1.0) < 1e-6
    assert wrt["subweights"]["ls_3_scannability"] == 0.35  # 작성 트랙은 손대지 않는다

    # 트랙 안의 대분류 마지막 항목은 끌 수 없다 — 그 트랙에서만 막힌다
    state2 = toggle(state, rubric, "ls_1_macro_outline", track="select")
    with pytest.raises(RubricError):
        toggle(state2, rubric, "ls_2_paragraph_cohesion", track="select")
    # 같은 항목을 작성 트랙에서 끄는 것은 막히지 않는다
    state3 = toggle(state2, rubric, "ls_2_paragraph_cohesion", track="write")
    assert "ls_2_paragraph_cohesion" not in state3.write


def test_legacy_single_checked_list_migrates_to_both_tracks(project, rubric):
    legacy = {"genre": "blog", "checked_subcriteria": ["cr_1_core_message", "ep_2_claim_grounding"]}
    state = RubricState.from_dict(legacy, rubric)
    assert state.select == state.write == ["cr_1_core_message", "ep_2_claim_grounding"]

    (project / "state").mkdir(parents=True, exist_ok=True)
    (project / "state" / "rubric_state.json").write_text(json.dumps(legacy), encoding="utf-8")
    loaded = load_state(project, rubric, "columnist_builder")
    assert loaded.genre == "blog"
    assert loaded.select == loaded.write == legacy["checked_subcriteria"]

    # 저장은 두 트랙을 따로 쓰고, 구버전 키도 함께 남긴다(미니앱·구버전 호환)
    saved = json.loads(save_state(project, loaded).read_text(encoding="utf-8"))
    assert saved["select_subcriteria"] == saved["write_subcriteria"] == legacy["checked_subcriteria"]
    assert saved["checked_subcriteria"] == legacy["checked_subcriteria"]


def test_promptout_separates_tracks(rubric):
    state = state_for_genre(rubric, "report")
    state = toggle(state, rubric, "ls_3_scannability", track="select")   # 선별에서만 해제
    state = toggle(state, rubric, "cr_3_vocabulary_precision", track="write")  # 작성에서만 해제

    sel = active_criteria_prompt(rubric, state, track="select")
    wrt = active_criteria_prompt(rubric, state, track="write")
    assert "ls_3_scannability" not in sel and "ls_3_scannability" in wrt
    assert "cr_3_vocabulary_precision" in sel and "cr_3_vocabulary_precision" not in wrt
    assert "용도: 글 선별" in sel and "용도: 초안 작성" in wrt


def test_track_specific_override_stays_in_its_track(rubric):
    state = state_for_genre(rubric, "report")
    state = with_prompt_override(state, "cr_1_core_message", "첫 문장에 숫자를 넣어라", track="write")
    assert "첫 문장에 숫자를 넣어라" in active_criteria_prompt(rubric, state, track="write")
    assert "첫 문장에 숫자를 넣어라" not in active_criteria_prompt(rubric, state, track="select")

    common = with_prompt_override(state, "ac_1_tone_consistency", "존댓말 하나로 통일")
    assert "존댓말 하나로 통일" in active_criteria_prompt(rubric, common, track="write")
    assert "존댓말 하나로 통일" in active_criteria_prompt(rubric, common, track="select")


def test_memo_enters_both_track_prompts(rubric):
    state = with_memo(state_for_genre(rubric, "essay"), "수치는 2024년 이후만 신뢰")
    for track in ("select", "write"):
        text = active_criteria_prompt(rubric, state, track=track)
        assert "전체 추가 지침" in text
        assert "수치는 2024년 이후만 신뢰" in text
    assert with_memo(state, "  ").memo == ""


def test_score_and_evaluate_use_write_track(rubric):
    state = state_for_genre(rubric, "report")
    state = toggle(state, rubric, "ep_1_concrete_evidence", track="select")  # 작성 트랙에는 남는다
    result = evaluate_text(rubric, state, GOOD_TEXT)
    assert result["track"] == "write"
    assert "ep_1_concrete_evidence" in result["category_scores"]["evidence_persuasiveness"]["subcriteria"]
    sel = evaluate_text(rubric, state, GOOD_TEXT, track="select")
    assert "ep_1_concrete_evidence" not in sel["category_scores"]["evidence_persuasiveness"]["subcriteria"]


def test_pre_filter_uses_select_track(project, event):
    cfg = load_effective(project, "columnist_builder")
    rubric_cfg = load_config(project)
    state = state_for_genre(rubric_cfg, "report")
    state = toggle(state, rubric_cfg, "cr_1_core_message", track="select")  # 선별에서만 해제
    store = Store(project / "state_rubric3")
    gate = run_pre_filter(event("EV-1001"), cfg, store, rubric=(rubric_cfg, state))
    detail = gate.details["rubric"]
    assert "cr_1_core_message" not in detail["selection_weights"]
    assert "cr_1_core_message" not in detail["checked_subcriteria"]
    assert "cr_1_core_message" in detail["write_subcriteria"]


def test_writer_prompt_uses_write_track(project, event):
    from src.agent.reference_reasoner import build_pack, classify_claims
    from src.gates.pre_filter import content_hash

    cfg = load_effective(project, "columnist_builder")
    rubric_cfg = load_config(project)
    state = state_for_genre(rubric_cfg, "report")
    state = toggle(state, rubric_cfg, "cr_1_core_message", track="write")  # 작성에서만 해제
    article = event("EV-1001")
    pack = build_pack(article, classify_claims(article), cfg, content_hash(article))
    prompt = build_writer_prompt(pack, cfg, rubric_cfg, state, angle_id=1)
    assert "cr_1_core_message" not in prompt
    assert "ls_1_macro_outline" in prompt
