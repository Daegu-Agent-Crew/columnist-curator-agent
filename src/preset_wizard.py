"""한 줄 의도로 프리셋을 만들고 고친다.

원칙:
- 한 줄에 필요한 정보(독자층·선별 기준·톤)가 다 들어 있으면 **질문 없이 즉시** 생성/수정한다.
- 빠진 항목이 있을 때만, 그 항목만 짧게 묻는다.
- API 키가 없으면 규칙 기반 파서가 같은 일을 결정론적으로 한다.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable

from pydantic import BaseModel

from .config import (
    ANGLE_STYLES,
    ConfigError,
    activate_preset,
    read_preset,
    slugify,
    write_preset,
)

AUDIENCE_MAP: list[tuple[str, str, str]] = [
    ("비전공", "nontech", "AI를 처음 접하는 비전공 실무자"),
    ("입문", "nontech", "AI를 처음 접하는 비전공 실무자"),
    ("개발자", "developer", "현업 개발자"),
    ("엔지니어", "developer", "현업 개발자"),
    ("기획", "planner", "서비스 기획자"),
    ("투자", "investor", "기술 투자자"),
    ("임원", "exec", "의사결정권자"),
    ("경영", "exec", "의사결정권자"),
    ("뉴스레터", "newsletter", "기술 뉴스레터 구독자"),
    ("학생", "student", "대학생"),
    ("연구", "researcher", "연구자"),
]

TONE_MAP: list[tuple[str, str, str]] = [
    ("과장 빼", "plain", "과장 없이 사실만"),
    ("과장 없", "plain", "과장 없이 사실만"),
    ("쉽게", "easy", "쉬운 말로"),
    ("짧게", "short", "짧고 건조하게"),
    ("단호", "firm", "단호하게 한 문장으로"),
    ("차분", "calm", "차분한 브리핑"),
    ("유머", "witty", "가벼운 유머를 섞어서"),
    ("담백", "plain", "담백하게"),
]

ANGLE_KEYWORDS: list[tuple[tuple[str, ...], str]] = [
    (("실패담", "실패 사례", "현장"), "field_case"),
    (("수치", "숫자", "데이터"), "data_point"),
    (("반론", "반대"), "counter_view"),
    (("타임라인", "흐름", "시간선"), "timeline_context"),
    (("실무", "적용", "업무"), "practical_implication"),
    (("쉽게", "입문", "비전공"), "core_claim"),
    (("위험", "사고"), "risk_framing"),
]

HYPE_BANS = ["혁신적인", "압도적", "게임체인저", "패러다임 전환"]
CLICHE_BANS = ["코닥", "스티브 잡스", "타이타닉", "노키아"]

DEFAULT_ANGLE_STYLES = ["measurement_gap", "field_case", "decision_rule"]


class BriefParse(BaseModel):
    """한 줄 요청에서 뽑아낸 프리셋 항목. 언급이 없으면 null."""

    audience: str | None = None
    tone: str | None = None
    require_field_case: bool | None = None
    min_verified_facts: int | None = None
    banned_phrases: list[str] | None = None
    angle_styles: list[str] | None = None


class NeedsInput(Exception):
    def __init__(self, fields: list[str], prompt: str = ""):
        self.fields = fields
        self.prompt = prompt
        super().__init__("추가 확인 필요: " + ", ".join(fields))


@dataclass
class BriefMeta:
    tokens: list[str] = field(default_factory=list)
    via: str = "rules"


def _match(text: str, table: list[tuple[str, str, str]]) -> tuple[str, str] | None:
    for keyword, key, value in table:
        if keyword in text:
            return key, value
    return None


def _negated(text: str, words: tuple[str, ...]) -> bool:
    pattern = "|".join(re.escape(w) for w in words)
    return bool(re.search(rf"(?:{pattern})[^.\n]{{0,12}}?(?:빼|제거|해제|없이|없애|하지 마)", text))


def parse_brief_rules(text: str) -> tuple[BriefParse, BriefMeta]:
    meta = BriefMeta(via="rules")
    audience = _match(text, AUDIENCE_MAP)
    tone = _match(text, TONE_MAP)

    require_case: bool | None = None
    if any(word in text for word in ("실패담", "실패 사례", "현장", "사례만")):
        require_case = not _negated(text, ("실패담", "사례", "현장", "필수"))
    if _negated(text, ("실패담", "사례", "필수")) and require_case is None:
        require_case = False

    min_facts: int | None = None
    if any(word in text for word in ("검증", "수치", "근거", "팩트")):
        min_facts = 2
        if _negated(text, ("수치", "검증", "근거")):
            min_facts = 1

    bans: list[str] = []
    if "과장" in text:
        bans.extend(HYPE_BANS)
    if "클리셰" in text or "상투" in text:
        bans.extend(CLICHE_BANS)

    styles: list[str] = []
    for keywords, style in ANGLE_KEYWORDS:
        if any(word in text for word in keywords):
            styles.append(style)

    if audience:
        meta.tokens.append(audience[0])
    if tone:
        meta.tokens.append(tone[0])
    if require_case:
        meta.tokens.append("field")
    if min_facts and min_facts >= 2:
        meta.tokens.append("evidence")
    if bans:
        meta.tokens.append("nohype")

    return (
        BriefParse(
            audience=audience[1] if audience else None,
            tone=tone[1] if tone else None,
            require_field_case=require_case,
            min_verified_facts=min_facts,
            banned_phrases=bans or None,
            angle_styles=styles or None,
        ),
        meta,
    )


def parse_brief_llm(text: str, model_spec: str | None = None) -> tuple[BriefParse, BriefMeta]:
    """라이브 모드: LLM이 한 줄 요청을 구조화한다. 실패하면 규칙 파서로 내려간다."""
    try:
        from langchain.chat_models import init_chat_model

        from .agent.provider import resolve_model_spec

        model = init_chat_model(resolve_model_spec(model_spec))
        structured = model.with_structured_output(BriefParse)
        parsed = structured.invoke(
            "다음은 한 사용자가 자기 칼럼 자료 선별 프리셋에 대해 남긴 한 줄 요청이다. "
            "프리셋 항목으로 옮길 수 있는 것만 채우고, 언급되지 않은 항목은 null 로 둔다. "
            "angle_style 후보: "
            + ", ".join(ANGLE_STYLES)
            + f"\n요청: {text}"
        )
        if isinstance(parsed, dict):
            parsed = BriefParse.model_validate(parsed)
        return parsed, BriefMeta(via="llm")
    except Exception:
        return parse_brief_rules(text)


def parse_brief(text: str, offline: bool = True, model_spec: str | None = None) -> tuple[BriefParse, BriefMeta]:
    if offline:
        return parse_brief_rules(text)
    return parse_brief_llm(text, model_spec)


def missing_fields(parse: BriefParse) -> list[str]:
    missing: list[str] = []
    if not parse.audience:
        missing.append("audience")
    if not parse.tone:
        missing.append("tone")
    if (
        parse.require_field_case is None
        and parse.min_verified_facts is None
        and not parse.banned_phrases
    ):
        missing.append("criteria")
    return missing


QUESTIONS = {
    "audience": "누구에게 읽히나요? (예: 현업 개발자 / 비전공 실무자)",
    "tone": "어떤 톤이 좋나요? (예: 과장 없이 사실만 / 쉽게)",
    "criteria": "선별 기준은 무엇을 우선할까요? (예: 실패담 필수 / 검증된 수치 2건 이상)",
    "intent": "어떤 부분을 바꿀까요? (예: 실패담 필수 조건 빼고 톤을 쉽게)",
}


def question_for(field_name: str) -> str:
    return QUESTIONS.get(field_name, f"{field_name} 값을 알려주세요.")


def apply_answer(parse: BriefParse, field_name: str, answer: str) -> BriefParse:
    if not answer.strip():
        if field_name == "audience":
            parse.audience = parse.audience or "일반 독자"
        elif field_name == "tone":
            parse.tone = parse.tone or "담백하게"
        elif field_name == "criteria":
            parse.require_field_case = True if parse.require_field_case is None else parse.require_field_case
        return parse
    extra, _meta = parse_brief_rules(answer)
    if field_name == "audience" and extra.audience:
        parse.audience = extra.audience
    if field_name == "tone" and extra.tone:
        parse.tone = extra.tone
    if field_name == "criteria":
        if extra.require_field_case is not None:
            parse.require_field_case = extra.require_field_case
        if extra.min_verified_facts is not None:
            parse.min_verified_facts = extra.min_verified_facts
        if extra.banned_phrases:
            parse.banned_phrases = (parse.banned_phrases or []) + extra.banned_phrases
        if extra.angle_styles:
            parse.angle_styles = (parse.angle_styles or []) + extra.angle_styles
    if field_name == "intent":
        merge_parse(parse, extra)
    return parse


def merge_parse(target: BriefParse, extra: BriefParse) -> BriefParse:
    if extra.audience:
        target.audience = extra.audience
    if extra.tone:
        target.tone = extra.tone
    if extra.require_field_case is not None:
        target.require_field_case = extra.require_field_case
    if extra.min_verified_facts is not None:
        target.min_verified_facts = extra.min_verified_facts
    if extra.banned_phrases:
        target.banned_phrases = (target.banned_phrases or []) + extra.banned_phrases
    if extra.angle_styles:
        target.angle_styles = (target.angle_styles or []) + extra.angle_styles
    return target


def _ordered_styles(parse: BriefParse, fallback: list[str]) -> list[str]:
    styles: list[str] = []
    for style in list(parse.angle_styles or []) + fallback:
        if style in ANGLE_STYLES and style not in styles:
            styles.append(style)
    for style in ANGLE_STYLES:
        if len(styles) >= 3:
            break
        if style not in styles:
            styles.append(style)
    return styles[:3]


def _auto_name(parse: BriefParse, meta: BriefMeta, brief: str) -> str:
    parts = meta.tokens or [slugify(brief, "brief")[:16]]
    return "custom_" + "_".join(slugify(p, "x") for p in parts[:3])


def compose_preset(
    parse: BriefParse,
    brief: str,
    name: str,
    label: str | None = None,
    base: dict[str, Any] | None = None,
) -> dict[str, Any]:
    base = base or {}
    sel = base.get("selection_criteria") or {}
    require_case = parse.require_field_case
    if require_case is None:
        require_case = bool(sel.get("require_field_case", True))
    min_facts = parse.min_verified_facts
    if min_facts is None:
        min_facts = int(sel.get("min_verified_facts", 2))
    banned: list[str] = []
    for phrase in list(base.get("banned_phrases") or []) + list(parse.banned_phrases or []):
        if phrase not in banned:
            banned.append(phrase)
    if "가 아니라" not in banned:
        banned.insert(0, "가 아니라")
    return {
        "name": name,
        "label": label or f"커스텀 · {parse.audience or base.get('audience', '일반 독자')}",
        "description": f"한 줄 요청에서 생성: {brief}",
        "audience": parse.audience or base.get("audience", "일반 독자"),
        "tone": parse.tone or base.get("tone", "담백하게"),
        "selection_criteria": {
            "min_verified_facts": int(min_facts),
            "require_field_case": bool(require_case),
            "duplicate_tag_threshold": int(sel.get("duplicate_tag_threshold", 2)),
        },
        "banned_phrases": banned,
        "angle_styles": _ordered_styles(parse, list(base.get("angle_styles") or DEFAULT_ANGLE_STYLES)),
        "questions_per_pack": int(base.get("questions_per_pack", 3)),
    }


def create_preset(
    root: Path,
    brief: str,
    *,
    offline: bool = True,
    name: str | None = None,
    label: str | None = None,
    asker: Callable[[str], str] | None = None,
    model_spec: str | None = None,
) -> dict[str, Any]:
    parse, meta = parse_brief(brief, offline, model_spec)
    asked: list[str] = []
    missing = missing_fields(parse)
    if missing:
        if asker is None:
            raise NeedsInput(missing)
        for field_name in missing:
            answer = asker(question_for(field_name))
            apply_answer(parse, field_name, answer)
            asked.append(field_name)
    preset_name = name or _auto_name(parse, meta, brief)
    data = compose_preset(parse, brief, preset_name, label)
    path = write_preset(root, preset_name, data)
    activate_preset(root, preset_name)
    return {
        "name": preset_name,
        "path": path,
        "data": data,
        "asked": asked,
        "via": meta.via,
    }


def fields_touched(parse: BriefParse) -> list[str]:
    touched: list[str] = []
    if parse.audience:
        touched.append("audience")
    if parse.tone:
        touched.append("tone")
    if parse.require_field_case is not None:
        touched.append("require_field_case")
    if parse.min_verified_facts is not None:
        touched.append("min_verified_facts")
    if parse.banned_phrases:
        touched.append("banned_phrases")
    if parse.angle_styles:
        touched.append("angle_styles")
    return touched


def edit_preset(
    root: Path,
    name: str,
    brief: str,
    *,
    offline: bool = True,
    asker: Callable[[str], str] | None = None,
    model_spec: str | None = None,
) -> dict[str, Any]:
    data = read_preset(root, name)
    parse, meta = parse_brief(brief, offline, model_spec)
    asked: list[str] = []
    if not fields_touched(parse):
        if asker is None:
            raise NeedsInput(["intent"])
        answer = asker(question_for("intent"))
        parse, meta = parse_brief(answer or brief, offline, model_spec)
        asked.append("intent")
        if not fields_touched(parse):
            raise ConfigError("무엇을 바꿀지 알아내지 못했습니다. 예: '톤을 쉽게, 실패담 조건 빼줘'")

    # 수정에서 각도 재배열은 '각도'를 콕 집어 말했을 때만 한다(톤·기준만 바꾸는 요청 보호)
    if not re.search(r"(각도|첫 문단|프레임|중심으로|타임라인|반론)", brief):
        parse.angle_styles = None

    data = dict(data)
    if parse.audience:
        data["audience"] = parse.audience
    if parse.tone:
        data["tone"] = parse.tone
    sel = dict(data.get("selection_criteria") or {})
    if parse.require_field_case is not None:
        sel["require_field_case"] = bool(parse.require_field_case)
    if parse.min_verified_facts is not None:
        sel["min_verified_facts"] = int(parse.min_verified_facts)
    data["selection_criteria"] = sel
    if parse.banned_phrases:
        current = list(data.get("banned_phrases") or [])
        for phrase in parse.banned_phrases:
            if phrase not in current:
                current.append(phrase)
        data["banned_phrases"] = current
    if parse.angle_styles:
        data["angle_styles"] = _ordered_styles(parse, list(data.get("angle_styles") or DEFAULT_ANGLE_STYLES))
    data["description"] = f"한 줄 수정 반영: {brief}"
    path = write_preset(root, name, data)
    return {
        "name": name,
        "path": path,
        "data": data,
        "asked": asked,
        "via": meta.via,
        "changed": fields_touched(parse),
    }
