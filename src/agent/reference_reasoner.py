"""오프라인 기준 모델(rule-based reference model).

API 키가 없는 CI·운영진 재현 환경에서도 Deep Agents 그래프를 그대로 돌리기 위해,
LLM 자리에 들어가는 결정론적 판단기다. 판단 규칙은 헌법과 프리셋 설정을 그대로 따른다.
라이브 모드에서는 같은 판단을 LLM이 도구 호출로 수행한다.
"""

from __future__ import annotations

from typing import Any

from ..config import ANGLE_STYLES, EffectiveConfig
from .schemas import (
    AgentOutput,
    Angle,
    Claim,
    ClaimStatus,
    CounterArgument,
    Coverage,
    Decision,
    EvidenceFact,
    MaterialPack,
)
from .similarity import (
    DuplicateMatch,
    find_boundary,
    find_duplicates as similarity_find_duplicates,
    rank_matches,
)

COVERAGE_LABEL = {"engaged": "다룸", "dodged": "회피", "missing": "빠뜨림"}

ANGLE_TEMPLATES: dict[str, tuple[str, str]] = {
    "measurement_gap": (
        "체감과 측정이 갈라진 지점",
        "'{claim}' — 이 주장과 체감의 간극으로 첫 문단을 연다. 근거는 {figure}.",
    ),
    "field_case": (
        "실명·시기로 확인되는 현장 사례",
        "{person}의 {event_name}({period})을 첫 문단에 그대로. 무게는 {figure}.",
    ),
    "decision_rule": (
        "판단 기준을 어디에 둘 것인가",
        "체감 대신 쓸 측정 규칙 하나. {audience}가 내일 바로 쓰는 판단 문장으로 닫는다.",
    ),
    "timeline_context": (
        "사건 전후 시간선",
        "{period} 전후로 무엇이 달라졌는지. {figure}가 시간선의 눈금이다.",
    ),
    "practical_implication": (
        "내 업무에 미칠 영향",
        "'{claim}' — 이 주장이 {audience}의 이번 주 업무 어디를 건드리는지 장면으로 연다.",
    ),
    "counter_view": (
        "가장 강한 반대편 논거",
        "반론({coverage})을 먼저 세우고 {audience}가 납득할 반격을 붙인다.",
    ),
    "core_claim": (
        "가장 날카로운 한 문장",
        "'{claim}' — 쉬운 말 한 문장으로({tone}). 숫자는 {figure} 하나만.",
    ),
    "data_point": (
        "숫자 하나로 여는 문장",
        "{figure} 하나로 열고 출처({person}, {period})를 바로 밝힌다.",
    ),
    "risk_framing": (
        "위험이 현실화되는 조건",
        "'{claim}' — 이 주장이 사고로 바뀌는 조건. {figure}가 그 증거다.",
    ),
}


def _short(text: str, limit: int = 70) -> str:
    text = (text or "").strip()
    return text if len(text) <= limit else text[: limit - 1] + "…"


def _fact_complete(fact: dict[str, Any]) -> bool:
    return bool(fact.get("person") and fact.get("period") and fact.get("figure"))


def classify_claims(article: dict[str, Any]) -> list[Claim]:
    facts = article.get("facts") or []
    claims: list[Claim] = []
    for raw in article.get("claims") or []:
        refs = [int(i) for i in raw.get("evidence_refs") or [] if 0 <= int(i) < len(facts)]
        usable = [i for i in refs if _fact_complete(facts[i])]
        if usable:
            status = ClaimStatus.verified
        elif refs:
            status = ClaimStatus.vague
        elif any(ch.isdigit() for ch in str(raw.get("text", ""))):
            status = ClaimStatus.vague
        else:
            status = ClaimStatus.unsupported
        claims.append(Claim(text=str(raw.get("text", "")), status=status, evidence=usable))
    return claims


def find_duplicates(
    article: dict[str, Any], ledger: list[dict[str, Any]], threshold: int
) -> list[DuplicateMatch]:
    """기발행 원장 중복 판정 — 태그 일치 + 한국어 문자 n-gram 하이브리드.

    완전히 같은 태그는 그대로 잡고, 태그 표기가 달라도 제목·주장 문장이
    충분히 닮았으면 잡는다. 태그만 겹치고 문장이 다른 새 각도는 살린다.
    자세한 규칙은 `similarity.py` 참고.
    """
    return similarity_find_duplicates(article, ledger, tag_threshold=threshold)


def find_boundary_duplicates(
    article: dict[str, Any], ledger: list[dict[str, Any]], threshold: int
) -> list[DuplicateMatch]:
    """경계역 후보 — 코드로 단정하지 않고 2차(LLM 논점 대조)로 넘길 목록."""
    return find_boundary(article, ledger, tag_threshold=threshold)


def _pick_facts(article: dict[str, Any], claims: list[Claim]) -> list[EvidenceFact]:
    facts = article.get("facts") or []
    used = sorted({idx for claim in claims for idx in claim.evidence})
    if not used:
        used = [i for i, fact in enumerate(facts) if _fact_complete(fact)]
    picked: list[EvidenceFact] = []
    for idx in used:
        fact = facts[idx]
        picked.append(
            EvidenceFact(
                person=str(fact.get("person", "")),
                event_name=str(fact.get("event_name", "")),
                period=str(fact.get("period", "")),
                figure=str(fact.get("figure", "")),
                quote=str(fact.get("quote", "")),
                source_url=str(fact.get("source_url", article.get("source_url", ""))),
            )
        )
    return picked


def _angles(cfg: EffectiveConfig, claim: str, fact: EvidenceFact, coverage: str) -> list[Angle]:
    styles = list(cfg.angle_styles)
    for key in ANGLE_STYLES:
        if len(styles) >= 3:
            break
        if key not in styles:
            styles.append(key)
    fields = {
        "audience": cfg.audience,
        "tone": cfg.tone,
        "claim": _short(claim),
        "person": fact.person or "원문의 주체",
        "event_name": fact.event_name or "해당 사건",
        "period": fact.period or "시기 미상",
        "figure": fact.figure or "수치 없음",
        "coverage": COVERAGE_LABEL.get(coverage, coverage),
    }
    angles: list[Angle] = []
    for i, style in enumerate(styles[:3], start=1):
        title_tpl, gist_tpl = ANGLE_TEMPLATES.get(style, ANGLE_TEMPLATES["core_claim"])
        angles.append(
            Angle(id=i, key=style, title=title_tpl, gist=gist_tpl.format(**fields))
        )
    return angles


def _questions(cfg: EffectiveConfig, claim: str, fact: EvidenceFact, coverage: str) -> list[str]:
    pool = [
        f"{fact.person}의 {fact.event_name}({fact.period})에서 '{fact.figure}'가 나왔을 때, {cfg.audience}인 당신이라면 그 자리에서 무엇을 먼저 의심했을까?",
        f"'{_short(claim, 50)}'라는 주장을 {cfg.audience}에게 건넨다면, 그걸 반박할 가장 센 근거는 무엇인가? (원문 반론 커버리지: {COVERAGE_LABEL.get(coverage, coverage)})",
        f"첫 문단을 {cfg.tone} 톤으로 쓴다면, 어떤 문장으로 시작하겠는가?",
        "이 사건을 겪은 사람이 지금 당신 앞에 앉아 있다면 무엇을 물을 것인가?",
    ]
    count = max(1, cfg.questions_per_pack)
    return (pool * ((count // len(pool)) + 1))[:count]


def _coverage(article: dict[str, Any]) -> Coverage:
    raw = str(((article.get("counterargument") or {}).get("coverage")) or "missing")
    try:
        return Coverage(raw)
    except ValueError:
        return Coverage.missing


def build_pack(
    article: dict[str, Any],
    claims: list[Claim],
    cfg: EffectiveConfig,
    source_hash: str,
    ledger_refs: list[str] | None = None,
) -> MaterialPack:
    facts = _pick_facts(article, claims)
    coverage = _coverage(article)
    top_fact = facts[0] if facts else EvidenceFact(person="", event_name="", period="", figure="")
    verified_claim = next((c.text for c in claims if c.status == ClaimStatus.verified), "")
    claim_text = verified_claim or (claims[0].text if claims else article.get("title", ""))
    counter_text = str((article.get("counterargument") or {}).get("text", "")).strip()
    if not counter_text:
        counter_text = "원문은 가장 강한 반론을 다루지 않는다. 작가가 직접 반론을 세워야 한다."
    return MaterialPack(
        event_id=str(article.get("event_id")),
        title=str(article.get("title", "")),
        source=str(article.get("source", "")),
        source_url=str(article.get("source_url", "")),
        source_hash=source_hash,
        facts=facts,
        claims=claims,
        angles=_angles(cfg, claim_text, top_fact, coverage.value),
        counterargument=CounterArgument(text=counter_text, coverage=coverage),
        questions=_questions(cfg, claim_text, top_fact, coverage.value),
        ledger_refs=ledger_refs or [],
    )


def decide(
    article: dict[str, Any],
    ledger: list[dict[str, Any]],
    rejected: dict[str, Any],
    cfg: EffectiveConfig,
    source_hash: str,
) -> AgentOutput:
    claims = classify_claims(article)
    verified = [c for c in claims if c.status == ClaimStatus.verified]
    is_correction = str(article.get("type")) == "correction"

    duplicates = find_duplicates(article, ledger, cfg.duplicate_tag_threshold)
    if duplicates and not is_correction:
        entry = duplicates[0]
        return AgentOutput(
            decision=Decision.SILENT_DUPLICATE,
            reason=entry.reason(),
            duplicate_of=[entry.id],
            novelty_note="중복 판정: 새 각도가 아니라 같은 논점의 재진술",
        )
    boundaries = find_boundary_duplicates(article, ledger, cfg.duplicate_tag_threshold)

    if not verified and not is_correction:
        return AgentOutput(
            decision=Decision.SILENT_CONSTITUTION,
            reason="verified 주장 0건(실명·시기·수치가 붙은 근거 없음)",
            novelty_note="근거 부족으로 보류",
        )

    if len(verified) < cfg.min_verified_facts and not is_correction:
        return AgentOutput(
            decision=Decision.SILENT_CONSTITUTION,
            reason=f"verified 근거 {len(verified)}건 < 프리셋 최소 {cfg.min_verified_facts}건",
            novelty_note="프리셋 기준 미달",
        )

    facts = _pick_facts(article, claims)
    if cfg.require_field_case and not any(f.person and f.period for f in facts) and not is_correction:
        return AgentOutput(
            decision=Decision.SILENT_CONSTITUTION,
            reason="실명·시기가 확인되는 현장 사례가 없음(프리셋 요구)",
            novelty_note="현장 사례 부족",
        )

    related_matches = rank_matches(article, ledger, cfg.duplicate_tag_threshold, include_below=True)
    related = sorted(
        {m.id for m in related_matches if m.tag_overlap or m.score >= 0.20}
    )
    pack = build_pack(article, claims, cfg, source_hash, related)
    if is_correction:
        changes = article.get("changes") or []
        return AgentOutput(
            decision=Decision.UPDATE,
            reason=f"정정 이벤트: 기존 승인 근거의 수치·결론이 바뀜({len(changes)}개 항목)",
            novelty_note="정정 반영",
            correction_note=" / ".join(str(c) for c in changes),
            pack=pack,
        )
    boundary_note = ""
    if boundaries:
        top = boundaries[0]
        boundary_note = (
            f" · 경계역 {top.id} {top.score:.2f}(2차 논점 대조 후보)"
        )
    return AgentOutput(
        decision=Decision.ADOPT,
        reason=f"verified {len(verified)}건 확보, 원장 중복 없음{boundary_note}",
        novelty_note=("기발행 원장과 겹치는 태그 없음" if not related else f"인접 원장: {', '.join(related)}"),
        pack=pack,
    )
