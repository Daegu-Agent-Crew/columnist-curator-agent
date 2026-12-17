"""Writer — 초안 작성과 루브릭 자기 채점.

Curator 가 장전한 재료 팩([팩트 + 각도 + 반론 + 질문])으로 초안을 쓰고,
같은 `2.0.0-calibrated` 루브릭으로 채점해 `priority_fixes` 를 다음 보강 입력으로 넘긴다.

- 프롬프트에는 체크된 항목의 `90_100` 앵커와 금지 규칙(경어체/평서체 혼용, 모호어 반복,
  비에세이 무근거 상한)이 그대로 주입된다.
- `--offline` 에서는 결정론적 초안 생성기와 결정론적 채점기(`rubric.evaluate_text`)를 쓴다.
  같은 재료면 같은 초안·같은 점수가 나오므로 테스트와 심사 재현에 쓸 수 있다.
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

from ..config import EffectiveConfig
from ..rubric import (
    RubricConfig,
    RubricState,
    active_criteria_prompt,
    effective_weights,
    evaluate_text,
    format_report,
)
from .schemas import MaterialPack

# 전속 칼럼니스트 규칙(mi니앱과 같은 문장) — 초안 생성 프롬프트에 그대로 주입한다.
DRAFT_RULES: tuple[str, ...] = (
    "첫 문단에서 가장 날카로운 핵심 주장 하나를 세워라.",
    "유명 클리셰(스티브 잡스·코닥·타이타닉 등) 대신 실명·사건명·시기가 확인되는 현장 실패담·실증 사례를 쓴다.",
    "'~가 아니라/~때문이 아니다' 대비 구문, 과장 형용사, 어디에나 붙는 일반론을 쓰지 않는다.",
    "명확한 입장 뒤에는 가장 강력한 반론 하나를 붙이고, 그 반론의 근거를 사실로 적는다.",
    "질문·교훈·요약·여운으로 끝내지 않는다. 마지막 문단은 확인된 사실과 반론의 근거로 닫고, "
    "'~해야 한다/~할 필요가 있다' 식의 처방·당부로 끝내지 않는다. 질문은 초안에 넣지 않는다.",
    "불릿·소제목·머리말 없이 문단만으로 된 에세이. 6~9문단, 한국어 900~1400자.",
    "아래 재료에 없는 사실·수치·인물·인용을 만들어 내지 않는다. 재료가 비면 그 문장을 쓰지 않는다.",
    "출력 전 스스로 검수한다: 금지 구문·클리셰·일반론·질문형 결말·과장 형용사가 있으면 고친다.",
)


def _facts_block(pack: MaterialPack) -> str:
    lines = []
    for i, fact in enumerate(pack.facts, start=1):
        bits = [fact.period, fact.person, fact.event_name]
        line = f"F{i}. " + " · ".join(b for b in bits if b)
        if fact.figure:
            line += f" — {fact.figure}"
        if fact.quote:
            line += f' / 인용 "{fact.quote}"'
        if fact.source_url:
            line += f" ({fact.source_url})"
        lines.append(line)
    return "\n".join(lines) or "(없음 — 원문에서 확인되는 것만 쓰고 사례는 만들지 말 것)"


def build_writer_prompt(
    pack: MaterialPack,
    cfg: EffectiveConfig,
    rubric_cfg: RubricConfig,
    state: RubricState,
    angle_id: int | None = None,
    note: str = "",
    directive: str = "",
    rejected_keywords: list[str] | None = None,
) -> str:
    """재료 팩 + 루브릭(체크 항목 앵커·금지 규칙) → 초안 생성 프롬프트."""
    angle = next((a for a in pack.angles if a.id == (angle_id or pack.angles[0].id)), None)
    angle_line = "(없음)"
    if angle:
        angle_line = f"{angle.id} · {angle.key} — {angle.title}: {angle.gist}"
    claim_lines = [f"C{i}. [{c.status.value}] {c.text}" for i, c in enumerate(pack.claims, start=1)]

    parts = [
        f"당신은 오직 한 사람({cfg.audience})만을 위해 글을 쓰는 '전속 칼럼니스트'다.",
        "아래 재료로 칼럼 초안 한 편을 한국어로 써라. 재료는 이미 선별된 글감이다.",
        "",
        "[편집 설정]",
        f"- 프리셋: {cfg.name} ({cfg.label})",
        f"- 독자층: {cfg.audience}",
        f"- 톤: {cfg.tone}",
        f"- 금지 구문: {', '.join(cfg.banned_phrases) or '(없음)'}",
    ]
    if rejected_keywords:
        parts.append(f"- 영구 제외 키워드: {', '.join(rejected_keywords)}")
    if directive and not directive.startswith("_"):
        parts += ["", "[편집 지침]", directive]
    parts += ["", "[전속 칼럼니스트 규칙]"]
    parts += [f"{i}) {rule}" for i, rule in enumerate(DRAFT_RULES, start=1)]
    parts += ["", "[이 글에서 택한 각도]", angle_line]
    if note:
        parts += ["", "[작가 메모 (주관식)]", note]
    parts += [
        "",
        "[글감]",
        f"제목: {pack.title}",
        f"출처: {pack.source or '(미상)'}",
        "",
        "[팩트]",
        _facts_block(pack),
        "",
        "[주장]",
        "\n".join(claim_lines) or "(없음)",
        "",
        "[반론]",
        pack.counterargument.text or "(없음 — 재료로 만들 수 있는 가장 강한 반론 하나를 세우고 근거를 적을 것)",
        "",
        "[질문 (답을 초안에 직접 쓰지 말고, 답할 재료로만 쓸 것)]",
        "\n".join(f"Q{i}. {q}" for i, q in enumerate(pack.questions, start=1)) or "(없음)",
        "",
        "[이 글을 채점할 루브릭 — write(작성) 트랙에서 켜 둔 항목만]",
        active_criteria_prompt(rubric_cfg, state, track="write"),
        "",
        "출력: 초안 본문만. 제목 줄·머리말·설명·JSON·불릿 없이 문단으로만 써라.",
    ]
    return "\n".join(parts)


# --------------------------------------------------------------------------- offline draft
def _sentences_of(text: str, limit: int = 2) -> list[str]:
    parts = [s.strip() for s in re.split(r"(?<=[.!?。])\s+", text or "") if s.strip()]
    return parts[:limit]


_HYPE_WORDS = ("혁신적인 ", "압도적인 ", "압도적이다. ", "게임체인저", "전례 없는 ", "획기적인 ", "패러다임 전환 ")


def sanitize_draft_text(text: str) -> str:
    """결정론적 초안에서 금지 구문(대비 구문·과장 형용사)을 걷어 낸다."""
    out = (text or "").replace("가 아니라", "가 아니고").replace("이 아니라", "이 아니고")
    for word in _HYPE_WORDS:
        out = out.replace(word, "")
    return out


def offline_draft(pack: MaterialPack, cfg: EffectiveConfig, angle_id: int | None = None) -> str:
    """결정론적 초안 생성기 — 팩의 재료만으로 문단을 조립한다(LLM 없음)."""
    angle = next((a for a in pack.angles if a.id == (angle_id or pack.angles[0].id)), pack.angles[0])
    verified = next((c for c in pack.claims if c.status.value == "verified"), None)
    claim = verified.text if verified else (pack.claims[0].text if pack.claims else pack.title)
    facts = pack.facts or []
    top = facts[0] if facts else None
    second = facts[1] if len(facts) > 1 else None

    def _sentence(text: str) -> str:
        text = (text or "").strip()
        if not text:
            return ""
        return text if text.endswith((".", "!", "?")) else text + "."

    paras: list[str] = []
    lead = _sentence(claim)
    if top and top.figure:
        lead += f" 근거는 {top.figure}다."
    paras.append(lead)

    used_figures: set[str] = {top.figure} if top and top.figure else set()
    if top:
        who = f"{top.person}의 " if top.person else ""
        when = f"({top.period})" if top.period else ""
        what = top.event_name or "해당 사건"
        figure = f" 확인된 수치는 {top.figure}다." if top.figure else ""
        paras.append(_sentence(f"{who}{what}{when} 기록이다") + figure)

    if second:
        figure = second.figure or ""
        if figure in used_figures:
            figure = ""
        elif figure:
            used_figures.add(figure)
        tail = f" {_sentence(figure)}" if figure else ""
        period = f"({second.period})" if second.period else ""
        paras.append(_sentence(f"현장 기록도 같은 방향을 가리킨다. {second.person or '현장'}의 "
                              f"{second.event_name or '사례'}{period}") + tail)

    if angle and angle.gist:
        paras.append(_sentence(angle.gist))

    others = [c.text for c in pack.claims if c.text and c.text != claim][:2]
    for i, text in enumerate(others):
        prefix = "그러나 " if i == 0 else "따라서 "
        paras.append(prefix + _sentence(text))

    if pack.counterargument.text:
        paras.append(_sentence(f"반면 이런 반론이 있다. {pack.counterargument.text}"))

    figure_text = top.figure if top and top.figure else "원문에 적힌 측정값"
    paras.append(
        _sentence(
            f"그래서 남는 판단 규칙은 하나다. {cfg.audience or '독자'}가 다음 판단에서 "
            f"체감 대신 확인할 숫자는 {figure_text}이다"
        )
    )

    # 중복 문단 제거(같은 문장이 두 번 들어가지 않게)
    seen: set[str] = set()
    unique: list[str] = []
    for para in paras:
        key = re.sub(r"\s", "", para)
        if not key or key in seen:
            continue
        seen.add(key)
        unique.append(para)
    return sanitize_draft_text("\n\n".join(unique))


# --------------------------------------------------------------------------- live draft
def live_draft(
    pack: MaterialPack,
    provider: Any,
    cfg: EffectiveConfig,
    rubric_cfg: RubricConfig,
    state: RubricState,
    angle_id: int | None = None,
    note: str = "",
    directive: str = "",
    rejected_keywords: list[str] | None = None,
) -> tuple[str, str]:
    """라이브 모델로 초안 작성. (본문, 모델명) 반환."""
    from langchain_core.messages import HumanMessage

    prompt = build_writer_prompt(pack, cfg, rubric_cfg, state, angle_id, note, directive, rejected_keywords)
    model = provider.model
    try:  # deepagents/도구 바인딩이 붙은 모델이면 도구 없이 부른다
        model = model.bind_tools([])
    except Exception:
        pass
    result = model.invoke([HumanMessage(content=prompt)])
    content = result.content
    if isinstance(content, str):
        text = content
    elif isinstance(content, list):  # langchain v1 content blocks
        parts = []
        for block in content:
            if isinstance(block, dict):
                parts.append(str(block.get("text", "")))
            else:
                parts.append(str(block))
        text = "".join(parts)
    else:
        text = json.dumps(content, ensure_ascii=False)
    text = re.sub(r"^```[a-zA-Z]*\s*", "", text.strip())
    text = re.sub(r"\s*```$", "", text).strip()
    return text, provider.name


def draft_section(pack: MaterialPack, rubric_cfg: RubricConfig, state: RubricState) -> dict[str, Any]:
    """초안과 함께 보여 줄 루브릭 요약(장르·가중치·통과 기준) — 작성(write) 트랙 기준."""
    weights = effective_weights(rubric_cfg, state, "write")
    return {
        "genre": state.genre,
        "genre_label": weights["genre_label"],
        "pass_threshold": rubric_cfg.pass_threshold,
        "category_weights": weights["category_weights"],
        "checked_subcriteria": weights["checked_subcriteria"],
        "checked_fun_criteria": weights["checked_fun_criteria"],
    }


def save_draft(root: Path, event_id: str, text: str, result: dict[str, Any], meta: dict[str, Any]) -> Path:
    """`outputs/drafts/<event>-<n>.md` 에 초안과 채점 결과를 남기고 초안함(`state/drafts.json`)에 등록한다.

    등록할 때 아직 이력이 없으면 `draft_revisions` 에 `kind=draft` 1번 버전도 함께 남는다.
    """
    out_dir = Path(root) / "outputs" / "drafts"
    out_dir.mkdir(parents=True, exist_ok=True)
    n = len(list(out_dir.glob(f"*{event_id.lower()}*"))) + 1
    path = out_dir / f"{event_id.lower()}-{n}.md"
    body = [
        f"# 초안 · {meta.get('title', event_id)}",
        "",
        f"- 이벤트: {event_id} · 각도: {meta.get('angle_label', '-')} · 모델: {meta.get('model', '-')}",
        f"- 루브릭: v{result.get('rubric_version')} · 장르 {result.get('genre')} · "
        f"{result.get('verdict')} {result.get('final_total_score')}/{result.get('pass_threshold')}",
        "",
        "---",
        "",
        text.strip(),
        "",
        "---",
        "",
        "## 루브릭 채점",
        "",
        "```",
        format_report(result),
        "```",
        "",
        "```json",
        json.dumps(result, ensure_ascii=False, indent=2),
        "```",
    ]
    path.write_text("\n".join(body) + "\n", encoding="utf-8")
    _register_draft(root, path, event_id, text, result, meta)
    return path


def _register_draft(root: Path, path: Path, event_id: str, text: str,
                    result: dict[str, Any], meta: dict[str, Any]) -> dict[str, Any]:
    """초안함 + 첫 버전 이력(미니앱 `save_draft`+`migrate_draft_revisions` 와 같은 의미)."""
    from ..drafts import KIND_DRAFT, append_revisions, register_draft, score_summary

    record = register_draft(root, {
        "event_id": event_id,
        "title": str(meta.get("title") or event_id),
        "angle_label": str(meta.get("angle_label") or ""),
        "content": text.strip(),
        "model_used": str(meta.get("model") or ""),
        "path": str(path),
        "score": score_summary(result),
    })
    append_revisions(root, str(record["draft_id"]), [{
        "kind": KIND_DRAFT,
        "content": text.strip(),
        "comment": "초안 작성",
        "model_used": str(meta.get("model") or ""),
        "score": score_summary(result),
    }])
    return record


def evaluate_draft(text: str, rubric_cfg: RubricConfig, state: RubricState) -> dict[str, Any]:
    return evaluate_text(rubric_cfg, state, text)
