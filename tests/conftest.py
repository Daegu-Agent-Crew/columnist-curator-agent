from __future__ import annotations

import shutil
from pathlib import Path

import pytest

from src.agent.provider import get_provider
from src.config import load_effective
from src.pipeline import Context
from src.store import Store
from src.tools.workspace_tools import Workspace

REPO = Path(__file__).resolve().parent.parent


@pytest.fixture(autouse=True)
def _no_live_api_keys(monkeypatch):
    """테스트가 실제 Gemini 키를 집어 네트워크로 나가지 않도록 환경변수를 비운다.

    라이브 경로는 api_key 인자를 직접 넘기고 해당 네트워크 함수를 바꿔 끼워 검증한다.
    """
    for name in ("GOOGLE_API_KEY", "GEMINI_API_KEY"):
        monkeypatch.delenv(name, raising=False)


@pytest.fixture
def project(tmp_path: Path) -> Path:
    """config/·data/ 를 복사한 격리 저장소. 테스트가 원본 상태를 건드리지 않는다."""
    root = tmp_path / "repo"
    shutil.copytree(REPO / "config", root / "config")
    shutil.copytree(REPO / "data", root / "data")
    (root / "state").mkdir(parents=True)
    (root / "outputs" / "ready").mkdir(parents=True)
    (root / "runs").mkdir(parents=True)
    return root


@pytest.fixture
def make_ctx(project: Path):
    def _make(preset: str | None = None, run_id: str = "test-run", state_dir: Path | None = None) -> Context:
        store = Store(state_dir or (project / "state"))
        return Context(
            root=project,
            store=store,
            provider=get_provider(offline=True),
            cfg=load_effective(project, preset),
            run_id=run_id,
        )

    return _make


@pytest.fixture
def event(project: Path):
    def _event(event_id: str) -> dict:
        article = Workspace(project).article(event_id)
        assert article is not None, f"{event_id} 없음"
        return article

    return _event
