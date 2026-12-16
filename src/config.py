"""프리셋·개인 오버라이드 해석.

쉽게: `config/presets/<name>.yaml` 하나를 고르면 바로 동작한다.
입맛대로: `config/persona.yaml`의 한 줄이 프리셋 값을 덮어쓴다.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

ROOT = Path(__file__).resolve().parent.parent

ANGLE_STYLES: dict[str, str] = {
    "measurement_gap": "체감과 측정이 어긋난 지점",
    "field_case": "실명·시기로 확인되는 현장 사례",
    "decision_rule": "판단 기준을 어디에 둘 것인가",
    "timeline_context": "사건 전후 시간선",
    "practical_implication": "내 업무에 미칠 영향",
    "counter_view": "가장 강한 반대편 논거",
    "core_claim": "가장 날카로운 한 문장",
    "data_point": "숫자 하나로 여는 문장",
    "risk_framing": "위험이 현실화되는 조건",
}

REQUIRED_PRESET_KEYS = ("name", "label", "audience", "tone")


class ConfigError(RuntimeError):
    pass


@dataclass
class EffectiveConfig:
    name: str
    label: str
    description: str
    audience: str
    tone: str
    min_verified_facts: int
    require_field_case: bool
    duplicate_tag_threshold: int
    banned_phrases: list[str]
    angle_styles: list[str]
    questions_per_pack: int
    overrides: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "label": self.label,
            "description": self.description,
            "audience": self.audience,
            "tone": self.tone,
            "selection_criteria": {
                "min_verified_facts": self.min_verified_facts,
                "require_field_case": self.require_field_case,
                "duplicate_tag_threshold": self.duplicate_tag_threshold,
            },
            "banned_phrases": list(self.banned_phrases),
            "angle_styles": list(self.angle_styles),
            "questions_per_pack": self.questions_per_pack,
            "overrides": list(self.overrides),
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "EffectiveConfig":
        sel = data.get("selection_criteria") or {}
        return cls(
            name=data.get("name", "custom"),
            label=data.get("label", "custom"),
            description=data.get("description", ""),
            audience=data.get("audience", ""),
            tone=data.get("tone", ""),
            min_verified_facts=int(sel.get("min_verified_facts", 1)),
            require_field_case=bool(sel.get("require_field_case", False)),
            duplicate_tag_threshold=int(sel.get("duplicate_tag_threshold", 2)),
            banned_phrases=list(data.get("banned_phrases") or []),
            angle_styles=list(data.get("angle_styles") or ["core_claim"]),
            questions_per_pack=int(data.get("questions_per_pack", 3)),
            overrides=list(data.get("overrides") or []),
        )


def presets_dir(root: Path) -> Path:
    return root / "config" / "presets"


def persona_path(root: Path) -> Path:
    return root / "config" / "persona.yaml"


def directive_path(root: Path) -> Path:
    return root / "config" / "editorial_directive.md"


def slugify(text: str, fallback: str = "custom") -> str:
    slug = re.sub(r"[^a-z0-9_]+", "_", text.strip().lower()).strip("_")
    return slug or fallback


def list_presets(root: Path) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for path in sorted(presets_dir(root).glob("*.yaml")):
        try:
            data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
        except yaml.YAMLError as exc:  # pragma: no cover - 손상 파일 안내용
            rows.append({"name": path.stem, "label": f"(읽기 실패: {exc})", "path": path})
            continue
        rows.append(
            {
                "name": data.get("name", path.stem),
                "label": data.get("label", path.stem),
                "description": data.get("description", ""),
                "path": path,
            }
        )
    return rows


def read_preset(root: Path, name: str) -> dict[str, Any]:
    path = presets_dir(root) / f"{name}.yaml"
    if not path.exists():
        known = ", ".join(p["name"] for p in list_presets(root)) or "(없음)"
        raise ConfigError(f"프리셋 '{name}'이 없습니다. 있는 프리셋: {known}")
    return yaml.safe_load(path.read_text(encoding="utf-8")) or {}


def read_persona(root: Path) -> dict[str, Any]:
    path = persona_path(root)
    if not path.exists():
        return {}
    return yaml.safe_load(path.read_text(encoding="utf-8")) or {}


def active_preset_name(root: Path) -> str:
    name = read_persona(root).get("preset")
    if not name:
        presets = list_presets(root)
        if not presets:
            raise ConfigError("사용할 프리셋이 없습니다.")
        return str(presets[0]["name"])
    return str(name)


_PRESET_LINE = re.compile(r"^preset\s*:.*$", re.MULTILINE)


def activate_preset(root: Path, name: str) -> str:
    read_preset(root, name)  # 존재 확인
    path = persona_path(root)
    text = path.read_text(encoding="utf-8") if path.exists() else ""
    if _PRESET_LINE.search(text):
        text = _PRESET_LINE.sub(f"preset: {name}", text, count=1)
    else:
        text = f"preset: {name}\n" + text
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return name


def set_persona_field(root: Path, key: str, value: Any) -> None:
    """persona.yaml의 한 줄만 값만 바꾼다(주석 보존)."""
    path = persona_path(root)
    text = path.read_text(encoding="utf-8") if path.exists() else ""
    rendered = yaml.safe_dump({key: value}, allow_unicode=True, sort_keys=False).strip()
    pattern = re.compile(rf"^{re.escape(key)}\s*:.*$", re.MULTILINE)
    if pattern.search(text):
        text = pattern.sub(rendered, text, count=1)
    else:
        text = text.rstrip("\n") + "\n" + rendered + "\n"
    path.write_text(text, encoding="utf-8")


def load_effective(root: Path, preset: str | None = None) -> EffectiveConfig:
    name = preset or active_preset_name(root)
    base = read_preset(root, name)
    missing = [k for k in REQUIRED_PRESET_KEYS if not base.get(k)]
    if missing:
        raise ConfigError(f"프리셋 '{name}'에 빠진 항목: {', '.join(missing)}")
    sel = base.get("selection_criteria") or {}
    persona = read_persona(root)

    overrides: list[str] = []
    audience = base.get("audience", "")
    tone = base.get("tone", "")
    min_facts = int(sel.get("min_verified_facts", 1))
    require_case = bool(sel.get("require_field_case", False))
    dup_threshold = int(sel.get("duplicate_tag_threshold", 2))
    banned = list(base.get("banned_phrases") or [])
    styles = list(base.get("angle_styles") or ["core_claim"])

    if persona.get("audience"):
        audience = str(persona["audience"])
        overrides.append("audience")
    if persona.get("tone"):
        tone = str(persona["tone"])
        overrides.append("tone")
    if persona.get("min_verified_facts") is not None:
        min_facts = int(persona["min_verified_facts"])
        overrides.append("min_verified_facts")
    if persona.get("require_field_case") is not None:
        require_case = bool(persona["require_field_case"])
        overrides.append("require_field_case")
    if persona.get("angle_styles"):
        styles = [str(s) for s in persona["angle_styles"]]
        overrides.append("angle_styles")
    extra = [str(p) for p in (persona.get("banned_phrases") or [])]
    if extra:
        banned.extend(p for p in extra if p not in banned)
        overrides.append("banned_phrases")

    bad_styles = [s for s in styles if s not in ANGLE_STYLES]
    if bad_styles:
        raise ConfigError(f"알 수 없는 angle_style: {', '.join(bad_styles)}")

    return EffectiveConfig(
        name=str(base.get("name", name)),
        label=str(base.get("label", name)),
        description=str(base.get("description", "")),
        audience=audience,
        tone=tone,
        min_verified_facts=min_facts,
        require_field_case=require_case,
        duplicate_tag_threshold=dup_threshold,
        banned_phrases=banned,
        angle_styles=styles,
        questions_per_pack=int(base.get("questions_per_pack", 3)),
        overrides=overrides,
    )


def validate_preset(data: dict[str, Any]) -> list[str]:
    """프리셋 dict의 문제를 모아 돌려준다(빈 리스트면 정상)."""
    problems: list[str] = []
    for key in REQUIRED_PRESET_KEYS:
        if not str(data.get(key) or "").strip():
            problems.append(f"{key} 없음")
    sel = data.get("selection_criteria") or {}
    try:
        if int(sel.get("min_verified_facts", 1)) < 0:
            problems.append("min_verified_facts는 0 이상")
    except (TypeError, ValueError):
        problems.append("min_verified_facts는 정수")
    styles = data.get("angle_styles") or []
    unknown = [s for s in styles if s not in ANGLE_STYLES]
    if unknown:
        problems.append(f"알 수 없는 angle_style: {', '.join(map(str, unknown))}")
    if not styles:
        problems.append("angle_styles 없음")
    return problems


def write_preset(root: Path, name: str, data: dict[str, Any]) -> Path:
    problems = validate_preset(data)
    if problems:
        raise ConfigError("프리셋 검증 실패: " + "; ".join(problems))
    path = presets_dir(root) / f"{name}.yaml"
    path.parent.mkdir(parents=True, exist_ok=True)
    body = yaml.safe_dump(data, allow_unicode=True, sort_keys=False)
    path.write_text(body, encoding="utf-8")
    return path
