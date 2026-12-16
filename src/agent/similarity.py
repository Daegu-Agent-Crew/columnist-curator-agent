"""기발행 원장 문장 유사도 — 태그 일치 + 한국어 문자 n-gram 하이브리드.

왜 필요한가
- 태그만 보면 표기가 다른 같은 논점을 놓친다(`ai_control` 대신 `agent_safety`·`structure`).
- 반대로 태그 두 개만 겹쳐도 주제가 다른 새 각도를 잘라 버린다.
- 그래서 태그 일치를 1차 신호로 두고, 제목·핵심 주장의 한국어 문자 2~3-gram
  코사인과 BM25 를 섞은 점수로 경계 영역을 보강한다.

판정 규칙(코드 게이트, 결정론적)
1. `tags+ngram` — 태그가 임계치 이상 겹치고, 제목이나 주장 문장도 최소한으로 닮았다.
   (태그만 겹치고 문장이 전혀 다른 새 각도는 살린다)
2. `ngram` — 태그가 모자라도 제목·주장이 충분히 비슷하다(미탐 구제).
3. `boundary` — 애매한 구간. 코드로 단정하지 않고 2차(LLM 논점 대조)로 넘긴다.
4. `below` — 중복 아님.

원칙
- 외부 패키지 없음: 표준 라이브러리만. 네트워크 없음.
- 결정론적: 같은 입력이면 언제나 같은 점수. `--offline` 재현이 그대로 유지된다.
- 빠름: 원장 100건 기준 10ms 안쪽. 같은 원장 문장의 서명은 캐시한다.
"""

from __future__ import annotations

import math
import re
import time
from dataclasses import dataclass, field
from functools import lru_cache
from typing import Any, Iterable

# 혼합 점수 가중치 (합 1.0)
WEIGHT_TAG = 0.34
WEIGHT_TITLE = 0.30
WEIGHT_CLAIM = 0.36

# 태그가 임계치 이상 겹칠 때, 문장도 이만큼은 닮아야 중복으로 본다.
TAG_RULE_MIN_TEXT = 0.14

# 태그가 모자라도 문장이 이만큼 비슷하면 중복(미탐 구제).
SCORE_RULE_MIN = 0.42

# 이 구간은 코드만으로 단정하지 않는 경계역. 2차(LLM 논점 대조·임베딩)로 넘긴다.
BOUNDARY_MIN = 0.30

# BM25 는 원장이 이보다 크면 코사인 상위 후보에만 적용한다.
BM25_FULL_LIMIT = 150
BM25_TOP_K = 15

_WS_RE = re.compile(r"\s+")


def normalize_text(text: str) -> str:
    """비교용 정규화: 소문자 영숫자·한글만 남기고 나머지는 버린다."""
    if not text:
        return ""
    out = [ch for ch in str(text).lower() if ch.isalnum() or ch.isspace()]
    return _WS_RE.sub(" ", "".join(out)).strip()


@dataclass(frozen=True)
class Signature:
    """한 텍스트의 비교용 서명(글자 2·3-gram 빈도 + 내용어 집합)."""

    counts2: dict[str, int] = field(default_factory=dict)
    counts3: dict[str, int] = field(default_factory=dict)
    tokens: frozenset[str] = frozenset()
    length: int = 0


# 한국어 조사·어미 꼬리. 단어 단위 비교에서 떼어 낸다(휴리스틱).
_PARTICLES = (
    "에서는", "에게서", "이라고", "라고는", "으로는", "에서", "에게", "부터", "까지", "보다", "처럼",
    "이라", "라고", "으로", "라는", "이나", "거나", "지만", "면서", "하는", "한다", "했다",
    "되는", "된다", "이고", "이며", "에는", "에도", "와는", "과는", "은", "는", "이", "가", "을",
    "를", "의", "에", "와", "과", "도", "만", "로", "든",
)


def content_tokens(text: str) -> frozenset[str]:
    """공백 분리 후 조사 꼬리를 떼어 낸 내용어 집합(2자 이상)."""
    words = re.findall(r"[가-힣]{2,}|[a-z0-9]{2,}", normalize_text(text))
    out: set[str] = set()
    for w in words:
        for suffix in _PARTICLES:
            if len(w) > len(suffix) + 1 and w.endswith(suffix):
                w = w[: -len(suffix)]
                break
        if len(w) >= 2:
            out.add(w)
    return frozenset(out)


def _counts(text: str, n: int) -> dict[str, int]:
    s = normalize_text(text).replace(" ", "")
    if len(s) < n:
        return {s: 1} if s else {}
    counts: dict[str, int] = {}
    for i in range(len(s) - n + 1):
        gram = s[i : i + n]
        counts[gram] = counts.get(gram, 0) + 1
    return counts


@lru_cache(maxsize=8192)
def signature(text: str) -> Signature:
    """같은 문장은 한 번만 계산한다(원장은 실행마다 그대로라 캐시가 잘 맞는다)."""
    return Signature(
        counts2=_counts(text, 2),
        counts3=_counts(text, 3),
        tokens=content_tokens(text or ""),
        length=len(normalize_text(text or "").replace(" ", "")),
    )


def _cosine(a: dict[str, int], b: dict[str, int]) -> float:
    if not a or not b:
        return 0.0
    common = a.keys() & b.keys()
    if not common:
        return 0.0
    dot = sum(a[g] * b[g] for g in common)
    na = math.sqrt(sum(v * v for v in a.values()))
    nb = math.sqrt(sum(v * v for v in b.values()))
    if not na or not nb:
        return 0.0
    return dot / (na * nb)


def char_cosine(a: str, b: str, n: int = 2) -> float:
    """글자 n-gram 코사인 (0~1)."""
    return _cosine(_counts(a, n), _counts(b, n))


def hybrid_cosine(a: str, b: str) -> float:
    """2-gram·3-gram 글자 코사인의 평균."""
    if not a or not b:
        return 0.0
    c2 = char_cosine(a, b, 2)
    c3 = char_cosine(a, b, 3)
    if max(len(a), len(b)) < 6:  # 3-gram 이 거의 안 생기는 아주 짧은 문자열
        return c2
    return round((c2 + c3) / 2, 6)


def _sig_similarity(a: Signature, b: Signature) -> float:
    if not a.length or not b.length:
        return 0.0
    grams = (_cosine(a.counts2, b.counts2) + _cosine(a.counts3, b.counts3)) / 2 if min(a.length, b.length) >= 6 \
        else _cosine(a.counts2, b.counts2)
    toks = len(a.tokens & b.tokens) / len(a.tokens | b.tokens) if (a.tokens and b.tokens) else 0.0
    return round(0.6 * grams + 0.4 * toks, 6)


def text_similarity(a: str, b: str) -> float:
    """글자 2·3-gram 코사인과 내용어 Jaccard 의 혼합(0.6 / 0.4)."""
    return _sig_similarity(signature(a or ""), signature(b or ""))


def token_jaccard(a: str, b: str) -> float:
    ta, tb = signature(a or "").tokens, signature(b or "").tokens
    if not ta or not tb:
        return 0.0
    return round(len(ta & tb) / len(ta | tb), 6)


def _tokens(text: str, n: int = 2) -> list[str]:
    s = normalize_text(text).replace(" ", "")
    if len(s) < n:
        return [s] if s else []
    return [s[i : i + n] for i in range(len(s) - n + 1)]


def bm25_scores(query: str, docs: list[str], k1: float = 1.2, b: float = 0.75) -> list[float]:
    """글자 2-gram BM25. 말뭉치(docs) 대비 질의의 점수 목록."""
    q = _tokens(query)
    if not q or not docs:
        return [0.0] * len(docs)
    tokenized = [_tokens(d) for d in docs]
    n_docs = len(tokenized)
    avgdl = sum(len(t) for t in tokenized) / max(1, n_docs) or 1.0
    df: dict[str, int] = {}
    for toks in tokenized:
        for g in set(toks):
            df[g] = df.get(g, 0) + 1
    q_set = set(q)
    scores: list[float] = []
    for toks in tokenized:
        if not toks:
            scores.append(0.0)
            continue
        tf: dict[str, int] = {}
        for g in toks:
            if g in q_set:
                tf[g] = tf.get(g, 0) + 1
        dl = len(toks)
        score = 0.0
        for g, freq in tf.items():
            idf = math.log(1 + (n_docs - df.get(g, 0) + 0.5) / (df.get(g, 0) + 0.5))
            denom = freq + k1 * (1 - b + b * dl / avgdl)
            score += idf * (freq * (k1 + 1)) / denom
        scores.append(score)
    return scores


def _squash(value: float, scale: float = 6.0) -> float:
    """BM25 원점수를 0~1 로 눌러 코사인과 섞을 수 있게 한다."""
    if value <= 0:
        return 0.0
    return round(value / (value + scale), 6)


@dataclass
class DuplicateMatch:
    """원장 한 건과의 비교 결과. 점수와 근거를 모두 남긴다."""

    entry: dict[str, Any]
    tag_overlap: list[str] = field(default_factory=list)
    title_similarity: float = 0.0
    claim_similarity: float = 0.0
    tag_score: float = 0.0
    score: float = 0.0
    rule: str = ""

    @property
    def id(self) -> str:
        return str(self.entry.get("id", ""))

    def reason(self) -> str:
        bits = []
        if self.tag_overlap:
            bits.append("태그 " + ", ".join(self.tag_overlap))
        bits.append(
            f"문장 유사도 {self.score:.2f}(제목 {self.title_similarity:.2f}·주장 {self.claim_similarity:.2f})"
        )
        return f"{self.id} '{self.entry.get('title', '')}'와 논점 중복(" + " · ".join(bits) + ")"

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "title": self.entry.get("title", ""),
            "tag_overlap": list(self.tag_overlap),
            "title_similarity": self.title_similarity,
            "claim_similarity": self.claim_similarity,
            "tag_score": self.tag_score,
            "score": self.score,
            "rule": self.rule,
        }


def _article_claim_text(article: dict[str, Any]) -> str:
    parts: list[str] = []
    for claim in article.get("claims") or []:
        if isinstance(claim, dict):
            parts.append(str(claim.get("text") or ""))
        else:
            parts.append(str(claim))
    for key in ("thesis", "summary"):
        if article.get(key):
            parts.append(str(article[key]))
    if not parts:
        parts.append(str(article.get("title") or ""))
    return " ".join(parts)


def _entry_claim_text(entry: dict[str, Any]) -> str:
    parts = [str(entry.get("thesis") or "")]
    parts.extend(str(c) for c in (entry.get("covered_claims") or []))
    if not any(parts):
        parts.append(str(entry.get("title") or ""))
    return " ".join(parts)


def _tag_overlap(a: Iterable[str], b: Iterable[str]) -> list[str]:
    return sorted(
        {str(t).strip().lower() for t in a if str(t).strip()}
        & {str(t).strip().lower() for t in b if str(t).strip()}
    )


def _rule_for(overlap: int, tag_threshold: int, title_sim: float, claim_sim: float, score: float) -> str:
    if overlap >= max(1, tag_threshold) and max(title_sim, claim_sim) >= TAG_RULE_MIN_TEXT:
        return "tags+ngram"
    if score >= SCORE_RULE_MIN:
        return "ngram"
    if score >= BOUNDARY_MIN:
        return "boundary"
    return "below"


def compare(article: dict[str, Any], entry: dict[str, Any], tag_threshold: int) -> DuplicateMatch:
    """원장 한 건과의 혼합 유사도."""
    a_tags = article.get("tags") or []
    e_tags = entry.get("tags") or []
    overlap = _tag_overlap(a_tags, e_tags)
    denom = min(len(set(a_tags)), len(set(e_tags))) or 1
    tag_score = round(len(overlap) / denom, 6)

    title_sim = _sig_similarity(signature(str(article.get("title") or "")), signature(str(entry.get("title") or "")))
    claim_sim = _sig_similarity(
        signature(_article_claim_text(article)), signature(_entry_claim_text(entry))
    )
    score = round(WEIGHT_TAG * tag_score + WEIGHT_TITLE * title_sim + WEIGHT_CLAIM * claim_sim, 6)
    return DuplicateMatch(
        entry=entry,
        tag_overlap=overlap,
        title_similarity=title_sim,
        claim_similarity=claim_sim,
        tag_score=tag_score,
        score=score,
        rule=_rule_for(len(overlap), tag_threshold, title_sim, claim_sim, score),
    )


def rank_matches(
    article: dict[str, Any],
    ledger: list[dict[str, Any]],
    tag_threshold: int = 2,
    include_below: bool = False,
    bm25_boost: bool = True,
) -> list[DuplicateMatch]:
    """원장 전체를 점수 순으로 비교한다. 중복 판정은 `rule in {"tags+ngram", "ngram"}`."""
    matches = [compare(article, entry, tag_threshold) for entry in ledger]
    if bm25_boost and matches:
        candidates = list(range(len(matches)))
        if len(matches) > BM25_FULL_LIMIT:
            candidates = sorted(candidates, key=lambda i: matches[i].score, reverse=True)[:BM25_TOP_K]
        query = f"{article.get('title') or ''} {_article_claim_text(article)}"
        docs = [f"{ledger[i].get('title') or ''} {_entry_claim_text(ledger[i])}" for i in candidates]
        boosts = [_squash(s) for s in bm25_scores(query, docs)]
        for i, boost in zip(candidates, boosts):
            match = matches[i]
            # BM25 는 코사인과 독립인 신호라 작은 가중치(0.15)로만 더한다.
            match.score = round((1 - 0.15) * match.score + 0.15 * boost, 6)
            match.rule = _rule_for(
                len(match.tag_overlap), tag_threshold,
                match.title_similarity, match.claim_similarity, match.score,
            )
    matches.sort(key=lambda m: (m.score, len(m.tag_overlap)), reverse=True)
    if include_below:
        return matches
    return [m for m in matches if m.rule in {"tags+ngram", "ngram"}]


def find_duplicates(
    article: dict[str, Any],
    ledger: list[dict[str, Any]],
    tag_threshold: int = 2,
) -> list[DuplicateMatch]:
    """태그 + n-gram 하이브리드 중복 목록(점수 높은 순)."""
    return rank_matches(article, ledger, tag_threshold=tag_threshold)


def find_boundary(
    article: dict[str, Any],
    ledger: list[dict[str, Any]],
    tag_threshold: int = 2,
) -> list[DuplicateMatch]:
    """경계역(boundary) 후보 — 2차 LLM 논점 대조로 넘길 목록."""
    return [
        m
        for m in rank_matches(article, ledger, tag_threshold=tag_threshold, include_below=True)
        if m.rule == "boundary"
    ]


def timed_find_duplicates(
    article: dict[str, Any], ledger: list[dict[str, Any]], tag_threshold: int = 2
) -> tuple[list[DuplicateMatch], float]:
    """벤치마크·테스트용: (결과, 걸린 초)."""
    start = time.perf_counter()
    found = find_duplicates(article, ledger, tag_threshold)
    return found, time.perf_counter() - start
