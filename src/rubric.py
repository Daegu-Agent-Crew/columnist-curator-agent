"""통합 글 평가 루브릭 (`2.0.0-calibrated`).

`config/rubric_config.json` 하나가 "무엇이 좋은 글인가"의 단일 진실 원천이다.

- 장르 프리셋 4종(`report`·`blog`·`essay`·`marketing_copy`)이 대분류 가중치와
  기본 체크 소항목을 정한다.
- 대분류 4축(가독성·구조·근거·독자) 아래 소항목 10개. 체크 해제된 소항목이 있으면
  같은 대분류 안에서 활성 소항목 가중치 합이 1.0 이 되도록 자동 재정규화한다.
- 재미 항목 4종은 `fun_scores` 로 분리해 표준 89.0 점에 합산하지 않는다
  (사용자가 명시적으로 `bonus_weight` 를 켰을 때만 가중 합산).
- 89.0 미만이면 `gap_to_pass` 와 가중 감점이 큰 순서의 `priority_fixes`(최대 3개)를 낸다.
- Anti-Inflation/Cap Rule: 비에세이 장르에서 검증 가능한 근거가 전혀 없으면
  `ep_1_concrete_evidence` 는 70점을 넘지 못한다. 보고서에서 경어체·평서체가 섞이면
  `ac_1_tone_consistency` 에서 15점을 감점한다.

이 모듈은 LLM 없이도 돌아간다. `evaluate_text()` 는 문장·수치·어미 같은 측정 가능한
신호로 소항목 점수를 매기므로 `--offline` 재현과 테스트가 같은 값을 낸다.
LLM 채점은 같은 루브릭 설정을 프롬프트로 조립해(`active_criteria_prompt`) 쓰면 된다.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Iterable

RUBRIC_VERSION = "2.0.0-calibrated"
DEFAULT_GENRE = "essay"
GENRE_ORDER = ("report", "blog", "essay", "marketing_copy")
PASS_THRESHOLD = 89.0
NON_ESSAY_GENRES = ("report", "blog", "marketing_copy")
EVIDENCE_CAP = 70.0
TONE_MIX_PENALTY = 15.0
MAX_PRIORITY_FIXES = 3


class RubricError(RuntimeError):
    pass


# --------------------------------------------------------------------------- config
@dataclass
class SubCriterion:
    id: str
    name: str
    weight_in_category: float
    default_checked: bool
    description: str
    anchors: dict[str, str] = field(default_factory=dict)
    cap_rule: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "name": self.name,
            "weight_in_category": self.weight_in_category,
            "default_checked": self.default_checked,
            "description": self.description,
            "anchors": dict(self.anchors),
            "cap_rule": self.cap_rule,
        }


@dataclass
class Category:
    id: str
    name: str
    default_weight: float
    subcriteria: list[SubCriterion]

    def sub(self, sub_id: str) -> SubCriterion:
        for item in self.subcriteria:
            if item.id == sub_id:
                return item
        raise RubricError(f"알 수 없는 소항목: {sub_id}")

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "name": self.name,
            "default_weight": self.default_weight,
            "subcriteria": [s.to_dict() for s in self.subcriteria],
        }


@dataclass
class FunCriterion:
    id: str
    name: str
    description: str
    anchors: dict[str, str] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {"id": self.id, "name": self.name, "description": self.description, "anchors": dict(self.anchors)}


@dataclass
class GenrePreset:
    key: str
    label: str
    category_weights: dict[str, float]
    default_checked: list[str]
    recommended_fun: list[str]

    def to_dict(self) -> dict[str, Any]:
        return {
            "key": self.key,
            "label": self.label,
            "category_weights": dict(self.category_weights),
            "default_checked_subcriteria": list(self.default_checked),
            "recommended_fun_criteria": list(self.recommended_fun),
        }


@dataclass
class RubricConfig:
    version: str
    pass_threshold: float
    scoring_policy: dict[str, Any]
    genres: dict[str, GenrePreset]
    categories: list[Category]
    fun_criteria: list[FunCriterion]
    source_path: Path | None = None

    # --- 조회 ---
    @property
    def subcriteria(self) -> list[SubCriterion]:
        return [s for c in self.categories for s in c.subcriteria]

    def category_of(self, sub_id: str) -> Category:
        for cat in self.categories:
            if any(s.id == sub_id for s in cat.subcriteria):
                return cat
        raise RubricError(f"알 수 없는 소항목: {sub_id}")

    def sub(self, sub_id: str) -> SubCriterion:
        return self.category_of(sub_id).sub(sub_id)

    def fun(self, fun_id: str) -> FunCriterion:
        for item in self.fun_criteria:
            if item.id == fun_id:
                return item
        raise RubricError(f"알 수 없는 재미 항목: {fun_id}")

    def genre(self, key: str | None) -> GenrePreset:
        name = key or DEFAULT_GENRE
        if name not in self.genres:
            raise RubricError(
                f"알 수 없는 장르 '{name}'. 가능: {', '.join(self.genres)}"
            )
        return self.genres[name]

    # --- 검증 ---
    def validate(self) -> list[str]:
        problems: list[str] = []
        if not self.version:
            problems.append("version 없음")
        if not (0 < self.pass_threshold <= 100):
            problems.append("pass_threshold 는 0~100")
        if set(self.genres) != set(GENRE_ORDER):
            problems.append(f"장르 프리셋은 {', '.join(GENRE_ORDER)} 4종이어야 합니다")
        sub_ids = {s.id for s in self.subcriteria}
        if len(sub_ids) != len(self.subcriteria):
            problems.append("소항목 id 중복")
        for cat in self.categories:
            total = round(sum(s.weight_in_category for s in cat.subcriteria), 6)
            if abs(total - 1.0) > 1e-6:
                problems.append(f"{cat.id} 소항목 가중치 합 {total} (1.0 이어야 함)")
        cat_total = round(sum(c.default_weight for c in self.categories), 6)
        if abs(cat_total - 1.0) > 1e-6:
            problems.append(f"대분류 기본 가중치 합 {cat_total} (1.0 이어야 함)")
        for preset in self.genres.values():
            for sub_id in preset.default_checked:
                if sub_id not in sub_ids:
                    problems.append(f"{preset.key} 기본 체크에 없는 소항목 {sub_id}")
            total = round(sum(preset.category_weights.values()), 6)
            if abs(total - 1.0) > 1e-6:
                problems.append(f"{preset.key} 대분류 가중치 합 {total} (1.0 이어야 함)")
            for key in preset.category_weights:
                if key not in {c.id for c in self.categories}:
                    problems.append(f"{preset.key} 가중치에 없는 대분류 {key}")
        return problems

    def to_dict(self) -> dict[str, Any]:
        return {
            "version": self.version,
            "pass_threshold": self.pass_threshold,
            "scoring_policy": dict(self.scoring_policy),
            "genre_presets": {k: v.to_dict() for k, v in self.genres.items()},
            "standard_categories": [c.to_dict() for c in self.categories],
            "fun_criteria": [f.to_dict() for f in self.fun_criteria],
        }


def rubric_path(root: Path | str) -> Path:
    return Path(root) / "config" / "rubric_config.json"


def load_config(root: Path | str | None = None, data: dict[str, Any] | None = None) -> RubricConfig:
    """`config/rubric_config.json` 을 읽고 검증한다."""
    path = rubric_path(root or Path(__file__).resolve().parent.parent)
    if data is None:
        if not path.exists():
            raise RubricError(f"루브릭 설정이 없습니다: {path}")
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except json.JSONDecodeError as exc:
            raise RubricError(f"루브릭 설정 JSON 오류: {exc}") from exc

    genres: dict[str, GenrePreset] = {}
    for key, raw in (data.get("genre_presets") or {}).items():
        genres[key] = GenrePreset(
            key=key,
            label=str(raw.get("label") or key),
            category_weights={k: float(v) for k, v in (raw.get("category_weights") or {}).items()},
            default_checked=[str(s) for s in raw.get("default_checked_subcriteria") or []],
            recommended_fun=[str(s) for s in raw.get("recommended_fun_criteria") or []],
        )

    categories: list[Category] = []
    for raw in data.get("standard_categories") or []:
        subs = [
            SubCriterion(
                id=str(s.get("id")),
                name=str(s.get("name") or s.get("id")),
                weight_in_category=float(s.get("weight_in_category") or 0.0),
                default_checked=bool(s.get("default_checked", True)),
                description=str(s.get("description") or ""),
                anchors={str(k): str(v) for k, v in (s.get("anchors") or {}).items()},
                cap_rule=str(s.get("cap_rule") or ""),
            )
            for s in raw.get("subcriteria") or []
        ]
        categories.append(
            Category(
                id=str(raw.get("id")),
                name=str(raw.get("name") or raw.get("id")),
                default_weight=float(raw.get("default_weight") or 0.0),
                subcriteria=subs,
            )
        )

    fun = [
        FunCriterion(
            id=str(f.get("id")),
            name=str(f.get("name") or f.get("id")),
            description=str(f.get("description") or ""),
            anchors={str(k): str(v) for k, v in (f.get("anchors") or {}).items()},
        )
        for f in data.get("fun_criteria") or []
    ]

    cfg = RubricConfig(
        version=str(data.get("version") or ""),
        pass_threshold=float(data.get("pass_threshold") or PASS_THRESHOLD),
        scoring_policy=dict(data.get("scoring_policy") or {}),
        genres=genres,
        categories=categories,
        fun_criteria=fun,
        source_path=path,
    )
    problems = cfg.validate()
    if problems:
        raise RubricError("루브릭 설정 검증 실패: " + "; ".join(problems))
    return cfg


# --------------------------------------------------------------------------- state
TRACKS = ("select", "write")
TRACK_LABELS = {"select": "선별", "write": "작성"}
DEFAULT_TRACK = "write"


def _norm_track(track: str | None) -> str | None:
    """'select'/'write'/'both'/None → 트랙 키. both·None 은 '두 트랙 합집합'."""
    if track in (None, "", "both", "all"):
        return None
    if track not in TRACKS:
        raise RubricError(f"알 수 없는 트랙 '{track}'. 가능: select, write, both")
    return str(track)


def norm_track(track: str | None) -> str | None:
    """공개용 트랙 정규화기 — `_norm_track` 과 같다."""
    return _norm_track(track)


@dataclass
class RubricState:
    """장르 + 두 트랙 체크 목록(선별·작성) + 전체 추가 지침 + 항목별 프롬프트.

    `select` 는 Curator 선별 게이트와 Phase 2 선별 프롬프트, `write` 는 Writer 초안과 채점·`revise`
    에만 걸린다. 한 항목이 양쪽에 동시에 켜져 있을 수 있다. `checked` 는 두 트랙의 합집합이다
    (구 단일 목록과 같은 자리 — 읽기 호환용).
    """

    genre: str = DEFAULT_GENRE
    select: list[str] = field(default_factory=list)
    write: list[str] = field(default_factory=list)
    fun_checked: list[str] = field(default_factory=list)
    memo: str = ""
    prompt_overrides: dict[str, str] = field(default_factory=dict)
    track_overrides: dict[str, dict[str, str]] = field(default_factory=dict)
    bonus_weight: float = 0.0  # 0 이면 재미 트랙은 표준 점수와 완전 분리

    @property
    def checked(self) -> list[str]:
        """두 트랙 합집합(예전 단일 목록 자리). 값을 넣으면 두 트랙 모두 같은 목록이 된다."""
        return list(dict.fromkeys(list(self.select) + list(self.write)))

    @checked.setter
    def checked(self, value: Iterable[str]) -> None:
        items = [str(s) for s in value]
        self.select = list(items)
        self.write = list(items)

    def items(self, track: str | None) -> list[str]:
        key = _norm_track(track)
        if key == "select":
            return list(self.select)
        if key == "write":
            return list(self.write)
        return self.checked

    def override_for(self, item_id: str, track: str | None = None) -> str:
        """항목 프롬프트 — 트랙 전용 값이 있으면 그것, 없으면 공통 값."""
        key = _norm_track(track)
        if key:
            specific = (self.track_overrides.get(key) or {}).get(item_id)
            if specific:
                return specific
        return str(self.prompt_overrides.get(item_id) or "")

    def to_dict(self) -> dict[str, Any]:
        return {
            "genre": self.genre,
            "select_subcriteria": list(self.select),
            "write_subcriteria": list(self.write),
            # 구버전(/미니앱 이관 전) 호환 — select/write 가 없는 쪽은 이 목록을 쓴다
            "checked_subcriteria": self.checked,
            "checked_fun_criteria": list(self.fun_checked),
            "memo": self.memo,
            "prompt_overrides": dict(self.prompt_overrides),
            "track_prompt_overrides": {k: dict(v) for k, v in self.track_overrides.items() if v},
            "bonus_weight": self.bonus_weight,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any] | None, cfg: RubricConfig | None = None) -> "RubricState":
        data = data or {}
        genre = str(data.get("genre") or DEFAULT_GENRE)
        legacy = [str(s) for s in data.get("checked_subcriteria") or []]
        select_raw = data.get("select_subcriteria")
        write_raw = data.get("write_subcriteria")
        if select_raw is None and write_raw is None:
            # 단일 목록 상태 → select = write = 기존 목록
            select = list(legacy)
            write = list(legacy)
        else:
            select = [str(s) for s in (select_raw or [])]
            write = [str(s) for s in (write_raw or [])]
        if cfg is not None:
            defaults = list(cfg.genre(genre).default_checked)
            if not select:
                select = list(defaults)
            if not write:
                write = list(defaults)
        overrides_raw = data.get("prompt_overrides") or {}
        track_raw = data.get("track_prompt_overrides") or {}
        return cls(
            genre=genre,
            select=select,
            write=write,
            fun_checked=[str(s) for s in data.get("checked_fun_criteria") or []],
            memo=str(data.get("memo") or ""),
            prompt_overrides={str(k): str(v) for k, v in overrides_raw.items() if isinstance(v, str)},
            track_overrides={
                str(track): {str(k): str(v) for k, v in (value or {}).items() if isinstance(v, str)}
                for track, value in track_raw.items() if isinstance(value, dict)
            },
            bonus_weight=float(data.get("bonus_weight") or 0.0),
        )


def state_for_genre(cfg: RubricConfig, genre: str, keep_fun: Iterable[str] | None = None) -> RubricState:
    """장르 태그를 고르면 대분류 가중치와 기본 체크 소항목이 두 트랙에 함께 매핑된다."""
    preset = cfg.genre(genre)
    return RubricState(
        genre=preset.key,
        select=list(preset.default_checked),
        write=list(preset.default_checked),
        fun_checked=list(keep_fun or []),
    )


def _copy_state(state: RubricState, **changes: Any) -> RubricState:
    data = state.to_dict()
    return RubricState.from_dict({**data, **changes})


def toggle(state: RubricState, cfg: RubricConfig, sub_id: str, track: str | None = "both") -> RubricState:
    """소항목 체크 토글 — 트랙별로 따로 켜고 끈다(기본: 두 트랙 함께).

    같은 대분류 안에서 활성 항목 가중치가 합 1.0 이 되도록 재정규화되고,
    한 트랙 안의 대분류 마지막 항목은 끌 수 없다.
    """
    known = {s.id for s in cfg.subcriteria}
    if sub_id not in known:
        raise RubricError(f"알 수 없는 소항목: {sub_id}")
    key = _norm_track(track)
    targets = list(TRACKS) if key is None else [key]
    select, write = list(state.select), list(state.write)
    cat = cfg.category_of(sub_id)
    for name in targets:
        current = select if name == "select" else write
        if sub_id in current:
            rest = [s for s in current if s != sub_id]
            if not any(s.id in rest for s in cat.subcriteria):
                raise RubricError(
                    f"{TRACK_LABELS[name]} 트랙에서 {cat.name} 의 소항목을 모두 끌 수는 없습니다. 최소 1개는 켜 두세요."
                )
            current.remove(sub_id)
        else:
            current.append(sub_id)
        if name == "select":
            select = current
        else:
            write = current
    return _copy_state(state, select_subcriteria=select, write_subcriteria=write)


def toggle_fun(state: RubricState, cfg: RubricConfig, fun_id: str) -> RubricState:
    known = {f.id for f in cfg.fun_criteria}
    if fun_id not in known:
        raise RubricError(f"알 수 없는 재미 항목: {fun_id}")
    fun = list(state.fun_checked)
    fun.remove(fun_id) if fun_id in fun else fun.append(fun_id)
    return _copy_state(state, checked_fun_criteria=fun)


def with_memo(state: RubricState, memo: str) -> RubricState:
    """전체 추가 지침(항목에 묶이지 않는 지침) — 두 트랙 프롬프트 모두에 들어간다."""
    return _copy_state(state, memo=(memo or "").strip())


def with_prompt_override(
    state: RubricState,
    item_id: str,
    prompt: str,
    track: str | None = "both",
) -> RubricState:
    """항목별 프롬프트. track 을 주면 그 트랙에만 걸리고(다른 트랙에는 들어가지 않는다),
    both/None 이면 두 트랙 공통으로 저장한다."""
    key = _norm_track(track)
    text = (prompt or "").strip()
    common = dict(state.prompt_overrides)
    per_track = {name: dict(value) for name, value in state.track_overrides.items()}
    if key is None:
        if text:
            common[item_id] = text
        else:
            common.pop(item_id, None)
    else:
        bucket = per_track.setdefault(key, {})
        if text:
            bucket[item_id] = text
        else:
            bucket.pop(item_id, None)
    return _copy_state(state, prompt_overrides=common, track_prompt_overrides=per_track)


# --------------------------------------------------------------------------- weights
def effective_weights(cfg: RubricConfig, state: RubricState, track: str | None = None) -> dict[str, Any]:
    """장르 가중치 + 체크 상태 → 대분류·소항목 유효 가중치 (합 1.0). track 을 주면 그 트랙 항목만."""
    preset = cfg.genre(state.genre)
    key = _norm_track(track)
    active = set(state.items(key))
    categories: dict[str, Any] = {}
    active_categories: list[str] = []

    for cat in cfg.categories:
        subs = [s for s in cat.subcriteria if s.id in active]
        if not subs:
            continue
        active_categories.append(cat.id)
        total = sum(s.weight_in_category for s in subs) or 1.0
        categories[cat.id] = {
            "name": cat.name,
            "genre_weight": float(preset.category_weights.get(cat.id, cat.default_weight)),
            "weight": 0.0,  # 아래에서 재정규화
            "subweights": {s.id: round(s.weight_in_category / total, 6) for s in subs},
            "excluded": [s.id for s in cat.subcriteria if s.id not in active],
        }

    raw = {cid: categories[cid]["genre_weight"] for cid in active_categories}
    total_weight = sum(raw.values()) or 1.0
    for cid in active_categories:
        categories[cid]["weight"] = round(raw[cid] / total_weight, 6)

    return {
        "genre": preset.key,
        "genre_label": preset.label,
        "track": key or "both",
        "categories": categories,
        "category_weights": {cid: categories[cid]["weight"] for cid in active_categories},
        "checked_subcriteria": [s.id for s in cfg.subcriteria if s.id in active],
        "checked_fun_criteria": list(state.fun_checked),
        "weight_sum": round(sum(categories[cid]["weight"] for cid in active_categories), 6),
    }


def selection_weights(cfg: RubricConfig, state: RubricState, track: str | None = "select") -> dict[str, float]:
    """Curator 선별에 쓰는 세 축(핵심 선명도·근거·논리 정합성)의 실제 비중(선별 트랙)."""
    weights = effective_weights(cfg, state, track)
    out: dict[str, float] = {}
    for sub_id in ("cr_1_core_message", "ep_1_concrete_evidence", "ep_2_claim_grounding"):
        cat = cfg.category_of(sub_id)
        info = weights["categories"].get(cat.id)
        if info and sub_id in info["subweights"]:
            out[sub_id] = round(info["weight"] * info["subweights"][sub_id], 6)
    return out


# --------------------------------------------------------------------------- prompts
def _anchor_block(cfg: RubricConfig, state: RubricState, sub: SubCriterion, track: str | None = None) -> str:
    override = state.override_for(sub.id, track)
    lines = [f"- [{sub.id}] {sub.name} (비중 {sub.weight_in_category:.2f})"]
    if override:
        lines.append(f"  · 항목 프롬프트(사용자 지정): {override}")
    else:
        lines.append(f"  · 기준: {sub.description}")
    for key in ("90_100", "70_88", "0_69"):
        if sub.anchors.get(key):
            lines.append(f"  · {key}: {sub.anchors[key]}")
    if sub.cap_rule and state.genre in NON_ESSAY_GENRES:
        lines.append(f"  · 상한 규칙: {sub.cap_rule}")
    return "\n".join(lines)


def active_criteria_prompt(cfg: RubricConfig, state: RubricState, track: str | None = None) -> str:
    """켜 둔 항목만 골라 평가·생성 프롬프트 블록으로 조립한다.

    `track='select'` 는 선별 파이프라인, `track='write'` 는 작성·채점 파이프라인 전용이다.
    다른 트랙의 항목과 트랙 전용 프롬프트는 섞이지 않고, 전체 추가 지침(`memo`)만 둘 다에 들어간다.
    """
    key = _norm_track(track)
    weights = effective_weights(cfg, state, key)
    active = set(state.items(key))
    purpose = {"select": "글 선별 — 이 기준에 못 미치면 침묵(SILENT)",
               "write": "초안 작성·자체 채점"}.get(key or "", "표준 채점")
    blocks: list[str] = [
        f"[표준 평가 루브릭 v{cfg.version} · 통과 기준 {cfg.pass_threshold:.1f}점 · 용도: {purpose}]",
        f"- 장르: {weights['genre_label']} ({weights['genre']})",
        "- 대분류 가중치: " + ", ".join(
            f"{info['name']} {info['weight']:.2f}" for info in weights["categories"].values()
        ),
    ]
    for cat in cfg.categories:
        subs = [s for s in cat.subcriteria if s.id in active]
        if not subs:
            continue
        blocks.append(f"\n{cat.name} (대분류 비중 {weights['categories'][cat.id]['weight']:.2f})")
        for sub in subs:
            blocks.append(_anchor_block(cfg, state, sub, key))
    if state.fun_checked:
        blocks.append("\n[선택형 재미/스타일 항목 — 표준 점수에 합산하지 않고 fun_scores 로 분리]")
        for fun_id in state.fun_checked:
            fun = cfg.fun(fun_id)
            override = state.override_for(fun_id, key)
            blocks.append(f"- [{fun.id}] {fun.name}: {override or fun.description}")
            if fun.anchors.get("90_100"):
                blocks.append(f"  · 90_100: {fun.anchors['90_100']}")
    blocks.append("\n[금지 규칙]")
    blocks.append("- 문장이 매끄럽다는 이유만으로 90점 이상을 주지 않는다(Anti-Inflation).")
    if state.genre in NON_ESSAY_GENRES:
        blocks.append(
            f"- 비에세이 장르에서 수치·사례·검증 근거가 전혀 없으면 ep_1_concrete_evidence 는 최대 {EVIDENCE_CAP:.0f}점."
        )
        blocks.append(
            f"- 보고서에서 경어체(-습니다)와 평서체(-한다)를 섞으면 ac_1_tone_consistency 에서 최소 {TONE_MIX_PENALTY:.0f}점 감점."
        )
    blocks.append("- 모호한 완충어('어쩌면','사실상','매우','진짜')를 반복하면 cr_3·ac_2 를 엄격히 감점.")
    memo = (state.memo or "").strip()
    if memo:
        blocks.append(f"\n[전체 추가 지침 — 이 글에서 항상 지킨다]\n{memo}")
    blocks.append(f"- 출력은 JSON 하나: genre, category_scores, standard_total_score, pass_threshold, "
                  f"verdict, gap_to_pass, fun_scores, priority_fixes.")
    return "\n".join(blocks)


# --------------------------------------------------------------------------- scoring
DEFAULT_IMPROVEMENTS = {
    "cr_1_core_message": "첫 문단 첫 두 문장 안에 이 글의 결론 한 문장을 먼저 박아라.",
    "cr_2_sentence_rhythm": "80자 넘는 문장을 둘로 끊고, 같은 종결 어미가 세 번 이어지면 호흡을 바꿔라.",
    "cr_3_vocabulary_precision": "'어쩌면·사실상·매우·진짜' 같은 완충어를 지우고 숫자나 고유명사로 바꿔라.",
    "ls_1_macro_outline": "도입-전개-마무리의 역할을 다시 나눠라. 마지막 문단은 확인된 사실과 반론 근거로 닫아라.",
    "ls_2_paragraph_cohesion": "문단마다 소주제 하나만 남기고, 문단 첫 문장에 앞 문단과의 연결어를 넣어라.",
    "ls_3_scannability": "핵심 비교·목록은 소제목이나 번호 목록으로 끊어 훑어볼 수 있게 만들어라.",
    "ep_1_concrete_evidence": "실명·시기·수치가 붙은 사례를 최소 1건 넣어라. 없으면 일반론으로 읽힌다.",
    "ep_2_claim_grounding": "근거가 지지하지 않는 단정을 지우고, 인과를 한 단계씩 적어라.",
    "ac_1_tone_consistency": "경어체와 평서체 중 하나로 통일하고, 종결 어미를 끝까지 유지해라.",
    "ac_2_density_no_fluff": "같은 뜻을 반복하는 문장과 수식어를 덜어내라. 모든 문장이 새 정보를 담아야 한다.",
    "fun_humor": "맥락을 해치지 않는 비유 한 줄을 넣어라.",
    "fun_gyeongsang_dialect": "경상도 종결어미(-데이·-노·-가)를 장면 하나에만 자연스럽게 써라.",
    "fun_drip_punchline": "읽고 남는 한 문장(펀치라인)을 마지막에 배치하라.",
    "fun_storytelling_hook": "첫 문장을 숫자나 장면으로 열어 3초 안에 붙잡아라.",
}


def apply_rules(
    cfg: RubricConfig,
    state: RubricState,
    sub_scores: dict[str, float],
    *,
    has_evidence: bool = True,
    tone_mixed: bool = False,
) -> tuple[dict[str, float], list[str]]:
    """Anti-Inflation·Cap Rule·문체 혼용 감점을 점수에 적용한다."""
    scores = {k: max(0.0, min(100.0, float(v))) for k, v in sub_scores.items()}
    applied: list[str] = []
    if state.genre in NON_ESSAY_GENRES and "ep_1_concrete_evidence" in scores and not has_evidence:
        if scores["ep_1_concrete_evidence"] > EVIDENCE_CAP:
            scores["ep_1_concrete_evidence"] = EVIDENCE_CAP
            applied.append(f"Cap Rule: 비에세이 무근거 → ep_1 상한 {EVIDENCE_CAP:.0f}점")
    if state.genre == "report" and tone_mixed and "ac_1_tone_consistency" in scores:
        before = scores["ac_1_tone_consistency"]
        scores["ac_1_tone_consistency"] = max(0.0, before - TONE_MIX_PENALTY)
        applied.append(
            f"문체 혼용 감점: ac_1 {before:.0f} → {scores['ac_1_tone_consistency']:.0f} (−{TONE_MIX_PENALTY:.0f})"
        )
    return scores, applied


def score(
    cfg: RubricConfig,
    state: RubricState,
    sub_scores: dict[str, float],
    *,
    fun_scores: dict[str, float] | None = None,
    has_evidence: bool = True,
    tone_mixed: bool = False,
    track: str | None = DEFAULT_TRACK,
) -> dict[str, Any]:
    """소항목 점수 → 대분류·표준 총점·판정·gap·priority_fixes. 기본은 write(작성) 트랙으로 채점한다."""
    key = _norm_track(track)
    weights = effective_weights(cfg, state, key)
    active = set(weights["checked_subcriteria"])
    scores, applied = apply_rules(
        cfg, state, {k: v for k, v in sub_scores.items() if k in active},
        has_evidence=has_evidence, tone_mixed=tone_mixed,
    )
    missing = sorted(active - set(scores))
    for sub_id in missing:
        scores[sub_id] = 0.0

    category_scores: dict[str, Any] = {}
    total = 0.0
    deductions: list[tuple[float, str, str]] = []
    for cat_id, info in weights["categories"].items():
        cat = next(c for c in cfg.categories if c.id == cat_id)
        subtotal = 0.0
        sub_out: dict[str, Any] = {}
        for sub_id, sw in info["subweights"].items():
            s = scores.get(sub_id, 0.0)
            subtotal += sw * s
            sub_out[sub_id] = {
                "score": round(s, 2),
                "weight": sw,
                "contribution": round(info["weight"] * sw * s, 4),
                "improvement": DEFAULT_IMPROVEMENTS.get(sub_id, "") if s < PASS_THRESHOLD else "",
            }
            gap_points = info["weight"] * sw * (100.0 - s)
            if s < PASS_THRESHOLD and gap_points > 0:
                deductions.append((gap_points, sub_id, DEFAULT_IMPROVEMENTS.get(sub_id, "")))
        category_scores[cat_id] = {
            "name": cat.name,
            "score": round(subtotal, 2),
            "weight": info["weight"],
            "subcriteria": sub_out,
            "excluded": info["excluded"],
        }
        total += info["weight"] * subtotal

    standard_total = round(total, 2)
    fun = {k: v for k, v in (fun_scores or {}).items() if k in set(state.fun_checked)}
    fun_scores_out = {k: {"score": round(float(v), 2), "comment": ""} for k, v in fun.items()}

    bonus_applied = False
    final_total = standard_total
    if state.bonus_weight > 0 and fun:
        bonus_avg = sum(float(v) for v in fun.values()) / len(fun)
        final_total = round(standard_total * (1 - state.bonus_weight) + bonus_avg * state.bonus_weight, 2)
        bonus_applied = True

    verdict = "PASS" if final_total >= cfg.pass_threshold else "FAIL"
    gap = round(max(0.0, cfg.pass_threshold - final_total), 2)
    deductions.sort(reverse=True)
    priority = []
    for _points, sub_id, fix in deductions[:MAX_PRIORITY_FIXES]:
        priority.append(f"{sub_id}: {fix}")

    return {
        "genre": state.genre,
        "rubric_version": cfg.version,
        "track": key or "both",
        "category_scores": category_scores,
        "standard_total_score": standard_total,
        "final_total_score": final_total,
        "pass_threshold": cfg.pass_threshold,
        "verdict": verdict,
        "gap_to_pass": gap,
        "fun_scores": fun_scores_out,
        "fun_isolated": not bonus_applied,
        "bonus_weight": state.bonus_weight if bonus_applied else 0.0,
        "priority_fixes": priority if verdict == "FAIL" else [],
        "rules_applied": applied,
        "weights": weights["category_weights"],
    }


# --------------------------------------------------------------------------- deterministic evaluation
_SENTENCE_RE = re.compile(r"[^.!?。\n]+[.!?。]?")
_HONORIFIC_RE = re.compile(r"(습니다|입니다|합니다|됩니다|십니다|하십시오|해 주세요|해주세요)")
_PLAIN_RE = re.compile(r"(한다|이다|된다|있다|없다|같다|보인다|나온다|적었다|밝혔다|말했다)(?=[\s.!?。]|$)")
_FILLERS = ("어쩌면", "사실상", "매우", "진짜", "약간", "아마", "다소", "상당히", "매우매우")
_HYPE = ("혁신적인", "압도적", "게임체인저", "패러다임 전환", "전례 없는", "획기적인")
_NUMBER_RE = re.compile(r"\d+(?:\.\d+)?\s*(?:%|퍼센트|배|건|명|개|원|달러|시간|일|년|개월|주)")
_YEAR_RE = re.compile(r"(?:19|20)\d{2}\s*년?")
_CONNECTORS = ("그러나", "하지만", "반면", "따라서", "그래서", "즉", "예를 들어", "결국", "한편")
_DIALECT = ("데이", "노", "아이가", "기라", "단디", "억수로", "마이", "카노")


def _sentences(text: str) -> list[str]:
    return [s.strip() for s in _SENTENCE_RE.findall(text or "") if s.strip()]


def _paragraphs(text: str) -> list[str]:
    return [p.strip() for p in re.split(r"\n\s*\n", text or "") if p.strip()]


def _clamp(value: float) -> float:
    return max(0.0, min(100.0, round(value, 2)))


def detect_signals(text: str) -> dict[str, Any]:
    """텍스트에서 측정 가능한 신호만 뽑는다(LLM 없음)."""
    sents = _sentences(text)
    paras = _paragraphs(text)
    lengths = [len(s) for s in sents] or [0]
    numbers = _NUMBER_RE.findall(text or "")
    years = _YEAR_RE.findall(text or "")
    honorific = len(_HONORIFIC_RE.findall(text or ""))
    plain = len(_PLAIN_RE.findall(text or ""))
    fillers = sum(text.count(w) for w in _FILLERS) if text else 0
    hype = sum(text.count(w) for w in _HYPE) if text else 0
    connectors = sum(text.count(c) for c in _CONNECTORS) if text else 0
    bullets = len(re.findall(r"(?m)^\s*(?:[-*•]|\d+[.)])\s", text or ""))
    headings = len(re.findall(r"(?m)^\s*#{1,4}\s", text or ""))
    return {
        "chars": len(re.sub(r"\s", "", text or "")),
        "sentences": sents,
        "paragraphs": paras,
        "avg_sentence_len": sum(lengths) / len(lengths),
        "long_sentences": sum(1 for n in lengths if n >= 80),
        "numbers": len(numbers),
        "years": len(years),
        "honorific": honorific,
        "plain": plain,
        "tone_mixed": honorific >= 1 and plain >= 1,
        "fillers": fillers,
        "hype": hype,
        "connectors": connectors,
        "bullets": bullets,
        "headings": headings,
        "questions": (text or "").count("?"),
    }


def evaluate_text(cfg: RubricConfig, state: RubricState, text: str, track: str | None = DEFAULT_TRACK) -> dict[str, Any]:
    """오프라인 결정론 채점(기본: write 트랙). 같은 글이면 언제나 같은 점수와 같은 priority_fixes."""
    track_key = _norm_track(track)
    sig = detect_signals(text)
    has_evidence = bool(sig["numbers"] or (sig["years"] and sig["numbers"]))
    first = sig["paragraphs"][0] if sig["paragraphs"] else ""
    first_two = " ".join(sig["sentences"][:2])

    subs: dict[str, float] = {}
    # 1) 전달력과 가독성
    subs["cr_1_core_message"] = _clamp(
        94 if first and (sig["numbers"] or _YEAR_RE.search(first)) and len(first) < 320
        else 82 if first and len(first) < 420
        else 68 if first else 40
    )
    avg = sig["avg_sentence_len"]
    rhythm = 94 if 25 <= avg <= 75 and sig["long_sentences"] == 0 else 84 if avg <= 95 else 70
    if sig["long_sentences"] >= 2:
        rhythm -= 8
    subs["cr_2_sentence_rhythm"] = _clamp(rhythm)
    subs["cr_3_vocabulary_precision"] = _clamp(94 - sig["fillers"] * 7)

    # 구조
    paras = sig["paragraphs"]
    subs["ls_1_macro_outline"] = _clamp(
        94 if len(paras) >= 5 else 84 if len(paras) >= 3 else 66 if len(paras) == 2 else 45
    )
    subs["ls_2_paragraph_cohesion"] = _clamp(
        92 if sig["connectors"] >= 3 and len(paras) >= 4 else 80 if sig["connectors"] >= 1 else 66
    )
    if state.genre in ("essay",):  # 에세이는 목록 강제를 기본 해제
        subs["ls_3_scannability"] = _clamp(88 if sig["bullets"] or sig["headings"] else 85)
    else:
        subs["ls_3_scannability"] = _clamp(94 if sig["bullets"] or sig["headings"] else 72)

    # 근거
    evidence_base = 40
    if sig["numbers"]:
        evidence_base = 92 if sig["numbers"] >= 2 and sig["years"] else 86
    elif sig["years"]:
        evidence_base = 62
    subs["ep_1_concrete_evidence"] = _clamp(evidence_base)
    subs["ep_2_claim_grounding"] = _clamp(92 - sig["hype"] * 9)

    # 독자·간결성
    subs["ac_1_tone_consistency"] = _clamp(60 if sig["tone_mixed"] else 92)
    repeated = 0
    seen: set[str] = set()
    for sent in sig["sentences"]:
        key = re.sub(r"\s", "", sent)[:40]
        if key and key in seen:
            repeated += 1
        seen.add(key)
    subs["ac_2_density_no_fluff"] = _clamp(94 - repeated * 8 - sig["fillers"] * 4 - sig["hype"] * 5)

    fun: dict[str, float] = {}
    if state.fun_checked:
        cosmetic = {"fun_humor": 70, "fun_gyeongsang_dialect": 55, "fun_drip_punchline": 66,
                    "fun_storytelling_hook": 60}
        hook = sig["sentences"][0] if sig["sentences"] else ""
        if state.fun_checked and "fun_storytelling_hook" in state.fun_checked:
            cosmetic["fun_storytelling_hook"] = 92 if (sig["numbers"] and len(hook) < 90) else 72
        if "fun_gyeongsang_dialect" in state.fun_checked:
            cosmetic["fun_gyeongsang_dialect"] = 92 if any(d in text for d in _DIALECT) else 55
        if "fun_drip_punchline" in state.fun_checked:
            cosmetic["fun_drip_punchline"] = 88 if '"' in text or "”" in text else 66
        for fun_id in state.fun_checked:
            fun[fun_id] = float(cosmetic.get(fun_id, 65))

    result = score(
        cfg, state, subs, fun_scores=fun,
        has_evidence=has_evidence, tone_mixed=bool(sig["tone_mixed"]), track=track_key,
    )
    result["signals"] = {
        "chars": sig["chars"], "paragraphs": len(sig["paragraphs"]),
        "sentences": len(sig["sentences"]), "numbers": sig["numbers"],
        "years": sig["years"], "fillers": sig["fillers"], "hype": sig["hype"],
        "tone_mixed": sig["tone_mixed"], "connectors": sig["connectors"],
        "bullets": sig["bullets"], "headings": sig["headings"], "has_evidence": has_evidence,
    }
    return result


# --------------------------------------------------------------------------- state file
# 기존 프리셋 3종 → 장르 프로파일 매핑(마이그레이션 경로)
PRESET_GENRE_MAP: dict[str, str] = {
    "columnist_builder": "essay",
    "newsletter_curator": "blog",
    "beginner_explainer": "blog",
}


def genre_for_preset(preset_name: str | None) -> str:
    return PRESET_GENRE_MAP.get(str(preset_name or ""), DEFAULT_GENRE)


def state_path(root: Path | str) -> Path:
    return Path(root) / "state" / "rubric_state.json"


def default_state(cfg: RubricConfig, preset_name: str | None = None) -> RubricState:
    return state_for_genre(cfg, genre_for_preset(preset_name))


def load_state(root: Path | str, cfg: RubricConfig, preset_name: str | None = None) -> RubricState:
    """저장된 셋팅이 있으면 읽고, 없으면 프리셋에 맞는 장르 기본값을 쓴다.

    구버전 파일(`checked_subcriteria` 하나뿐)은 읽을 때 select=write=기존 목록으로 이관된다.
    """
    path = state_path(root)
    if path.exists():
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            state = RubricState.from_dict(data, cfg)
            defaults = list(cfg.genre(state.genre).default_checked)
            if not state.select:
                state.select = list(defaults)
            if not state.write:
                state.write = list(defaults)
            return state
        except (json.JSONDecodeError, RubricError):
            pass
    return default_state(cfg, preset_name)


def save_state(root: Path | str, state: RubricState) -> Path:
    path = state_path(root)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(state.to_dict(), ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return path


def format_report(result: dict[str, Any]) -> str:
    """CLI/로그용 한눈 요약."""
    """CLI/로그용 한눈 요약."""
    lines = [
        f"{result['verdict']}  {result['final_total_score']:.2f}/{result['pass_threshold']:.1f} "
        f"· 장르 {result['genre']} · 루브릭 v{result['rubric_version']}",
    ]
    if result["verdict"] == "FAIL":
        lines.append(f"   통과까지 {result['gap_to_pass']:.2f}점 부족")
    for cat_id, info in result["category_scores"].items():
        lines.append(f"   {info['name']} {info['score']:.1f} (비중 {info['weight']:.2f})")
    for rule in result.get("rules_applied", []):
        lines.append(f"   · {rule}")
    for fix in result.get("priority_fixes", []):
        lines.append(f"   → {fix}")
    if result.get("fun_scores"):
        fun = ", ".join(f"{k} {v['score']:.0f}" for k, v in result["fun_scores"].items())
        lines.append(f"   재미 트랙(미합산): {fun}")
    return "\n".join(lines)
