"""한국어 Anti-Slop 린터.

LLM 호출 전에 코드로 거르는 1차 관문이다. 판정은 세 가지뿐이다.
- 실증 요소(연도·수치·실명 기관)가 아예 없다 -> 근거 없음
- 유명 클리셰와 과장 형용사만 있고 실증이 약하다 -> 클리셰
- 금지 구문/대비 구문 남용 -> 금지 구문
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

YEAR_RE = re.compile(r"(?:19|20)\d{2}\s*(?:년|년도)?")
FIGURE_RE = re.compile(
    r"\d+(?:\.\d+)?\s*(?:%|퍼센트|명|건|개|배|달러|원|시간|년|개월|주|회|쪽|점|만|억|분)"
)
ORG_RE = re.compile(
    r"(?:[A-Z][A-Za-z]{1,20}(?:\s+[A-Z][A-Za-z]{1,20})?"
    r"|법원|대학|연구소|연구진|위원회|센터|재단|퓨 리서치|Inc\.?|Ltd\.?|Lab\.?)"
)
QUOTE_RE = re.compile(r"[\"'“”‘’《》]([^\"'“”‘’《》]{6,140})[\"'“”‘’《》]")
CONTRAST_RE = re.compile(r"(?:이|가|은|는|을|를|도)?\s*아니라")
SENTENCE_RE = re.compile(r"[^.!?。\n]+[.!?。]?")

CLICHE_KEYWORDS = [
    "코닥",
    "노키아",
    "스티브 잡스",
    "타이타닉",
    "블록버스터",
    "피터 드러커",
    "제2의 아마존",
]
HYPE_ADJECTIVES = [
    "혁신적인",
    "압도적",
    "게임체인저",
    "전례 없는",
    "미증유",
    "엄청난",
    "놀라운",
    "파괴적",
    "충격적인",
    "대격변",
]


@dataclass
class LintReport:
    years: list[str] = field(default_factory=list)
    figures: list[str] = field(default_factory=list)
    orgs: list[str] = field(default_factory=list)
    quotes: list[str] = field(default_factory=list)
    cliche_hits: list[str] = field(default_factory=list)
    hype_hits: list[str] = field(default_factory=list)
    banned_hits: list[str] = field(default_factory=list)
    contrast_count: int = 0
    sentence_count: int = 0
    generic_sentences: list[str] = field(default_factory=list)

    @property
    def evidence_strength(self) -> int:
        return sum(1 for group in (self.years, self.figures, self.orgs) if group)

    @property
    def has_evidence(self) -> bool:
        """연도·수치·실명 기관이 함께 있어야 '실증 있음'으로 본다."""
        return bool(self.figures) and bool(self.years or self.orgs)

    @property
    def generic_ratio(self) -> float:
        if not self.sentence_count:
            return 1.0
        return round(len(self.generic_sentences) / self.sentence_count, 2)

    def summary(self) -> dict[str, Any]:
        return {
            "years": len(self.years),
            "figures": len(self.figures),
            "orgs": len(self.orgs),
            "cliche_hits": self.cliche_hits,
            "hype_hits": self.hype_hits,
            "banned_hits": self.banned_hits,
            "contrast_count": self.contrast_count,
            "evidence_strength": self.evidence_strength,
            "has_evidence": self.has_evidence,
            "generic_ratio": self.generic_ratio,
        }


def _dedup(values: list[str]) -> list[str]:
    seen: list[str] = []
    for value in values:
        value = value.strip()
        if value and value not in seen:
            seen.append(value)
    return seen


def _is_generic(sentence: str) -> bool:
    """숫자·연도·고유명사가 전혀 없는 문장은 어디에나 붙는 일반론으로 본다."""
    sentence = sentence.strip()
    if len(sentence) < 10:
        return False
    return not (
        YEAR_RE.search(sentence)
        or FIGURE_RE.search(sentence)
        or ORG_RE.search(sentence)
        or QUOTE_RE.search(sentence)
    )


def lint(text: str, banned_phrases: list[str] | None = None) -> LintReport:
    banned_phrases = banned_phrases or []
    report = LintReport(
        years=_dedup([m.group(0).strip() for m in YEAR_RE.finditer(text)]),
        figures=_dedup([m.group(0).strip() for m in FIGURE_RE.finditer(text)]),
        orgs=_dedup([m.group(0).strip() for m in ORG_RE.finditer(text)]),
        quotes=_dedup([m.group(1).strip() for m in QUOTE_RE.finditer(text)]),
        cliche_hits=[word for word in CLICHE_KEYWORDS if word in text],
        hype_hits=[word for word in HYPE_ADJECTIVES if word in text],
        contrast_count=len(CONTRAST_RE.findall(text)),
    )
    for phrase in banned_phrases:
        if phrase == "가 아니라":
            continue  # 대비 구문은 contrast_count 로 따로 센다
        if phrase and phrase in text:
            report.banned_hits.append(phrase)
    sentences = [s for s in SENTENCE_RE.findall(text) if s.strip()]
    report.sentence_count = len(sentences)
    report.generic_sentences = [s.strip() for s in sentences if _is_generic(s)]
    return report


def lint_pack_text(pack_text: str, banned_phrases: list[str]) -> list[str]:
    """산출물 팩 자체를 다시 검사한다. 문제가 있으면 사유 목록을 돌려준다."""
    report = lint(pack_text, banned_phrases)
    problems: list[str] = []
    if report.banned_hits:
        problems.append("금지 구문: " + ", ".join(report.banned_hits))
    if report.hype_hits:
        problems.append("과장 형용사: " + ", ".join(report.hype_hits))
    if report.contrast_count > 2:
        problems.append(f"대비 구문 과다({report.contrast_count}회)")
    return problems
