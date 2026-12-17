"""이슈 #7 ① — pyproject 의존성 보완 & CI 워크플로 파일 검증."""

from __future__ import annotations

import tomllib
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent


def test_pyproject_has_gemini_dependency_and_miniapp_extra():
    data = tomllib.loads((REPO / "pyproject.toml").read_text(encoding="utf-8"))
    deps = data["project"]["dependencies"]
    assert any(d.startswith("langchain-google-genai") for d in deps), deps

    extras = data["project"]["optional-dependencies"]
    miniapp = extras.get("miniapp") or []
    assert any(d.startswith("flask") for d in miniapp), miniapp
    assert any(d.startswith("requests") for d in miniapp), miniapp


def test_ci_workflow_runs_pytest_and_offline_replay():
    wf = REPO / ".github" / "workflows" / "ci.yml"
    if not wf.exists():  # workflows 스코프로 푸시가 거부될 때의 대체 경로
        wf = REPO / "ci" / "ci.yml"
    assert wf.exists(), "CI 워크플로 파일이 없다"
    text = wf.read_text(encoding="utf-8")
    assert "pytest -q" in text
    assert "python -m src.cli replay --scenario all --offline" in text
    assert "push" in text
