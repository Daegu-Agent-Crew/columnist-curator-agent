"""새 클론 첫 화면 데모 시드(`mini_app/seed_demo.json`) 테스트.

`outputs/ready/`·`state/` 는 .gitignore 로 저장소에 없어서, 새 PC 에서 처음 띄우면
채택 글감·초안이 0건으로 보이는 문제가 있었다. 커밋되는 데모 시드가 그 자리만 채우는지 본다.
"""

from __future__ import annotations

import importlib.util
import json
import shutil
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parent.parent
APP_PATH = REPO / "mini_app" / "app.py"
SEED = REPO / "mini_app" / "seed_demo.json"


def _load_app(root: Path, data_dir: Path):
    import os

    os.environ["DATA_DIR"] = str(data_dir)
    os.environ["COLUMNIST_AGENT_ROOT"] = str(root)
    spec = importlib.util.spec_from_file_location(f"cca_seed_{abs(hash(str(root))) % 10**8}", APP_PATH)
    module = importlib.util.module_from_spec(spec)
    assert spec and spec.loader
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    module.app.config.update(TESTING=True)
    return module


@pytest.fixture
def fresh_root(project: Path) -> Path:
    """새로 클론한 저장소 흉내 — config·data·mini_app/seed_demo.json 만 있고 outputs/ready·state 는 없다."""
    (project / "mini_app").mkdir(exist_ok=True)
    shutil.copy(SEED, project / "mini_app" / "seed_demo.json")
    shutil.rmtree(project / "state", ignore_errors=True)
    return project


# --------------------------------------------------------------------------- 시드 파일 자체
def test_seed_file_shape():
    data = json.loads(SEED.read_text(encoding="utf-8"))
    assert data["version"] >= 1
    items = data["items"]
    assert len(items) >= 7

    adopted = [eid for eid, it in items.items() if it.get("angles") and it.get("facts")]
    assert len(adopted) >= 2, "채택 완료 글감 2건 이상"
    for eid in adopted:
        it = items[eid]
        assert it["claims"] and all(c.get("status") == "verified" for c in it["claims"])
        assert (it["counterargument"] or {}).get("coverage") == "engaged", f"{eid} 반론 반영"
        assert len(it["questions"]) >= 3, f"{eid} 질문 3개"

    verdicts = {(it["verdict"], it["verdict_detail"]) for it in items.values()}
    assert ("SILENT", "SILENT_CONSTITUTION") in verdicts
    assert ("SILENT", "SILENT_REJECTED") in verdicts
    assert ("UNJUDGED", "UNJUDGED") in verdicts

    drafts = data["drafts"]
    assert 1 <= len(drafts) <= 2
    kinds = [r["kind"] for d in drafts for r in d["revisions"]]
    assert "instruction" in kinds and kinds.count("draft") >= 3, "대화형 수정 1회 이력 포함"

    history_kinds = [h["kind"] for h in data["history"]]
    assert "approve" in history_kinds and "invalidate" in history_kinds
    assert data["chosen"], "방향 선택이 남아 있어야 한다"


# --------------------------------------------------------------------------- 새 클론 첫 화면
def test_fresh_clone_shows_adopted_items_and_drafts(fresh_root: Path, tmp_path):
    mini = _load_app(fresh_root, tmp_path / "data")
    body = mini.app.test_client().get("/api/load").get_json()
    decisions = {it["event_id"]: it["decision"] for it in body["items"]}

    assert body["stats"]["approved"] >= 2, decisions
    assert body["stats"]["invalidated"] >= 1, decisions
    assert body["stats"]["total"] >= 7
    assert body["drafts_count"] >= 1
    assert body["stats"]["total"] - len(body["items"]) == 0

    first = next(d for d in body["drafts"] if d["version"] >= 2)
    assert any(r["kind"] == "instruction" for r in first["revisions"])
    assert first["score"] and first["score"]["verdict"] in {"PASS", "FAIL"}
    assert body["demo_seed"]["loaded"] is True

    # 방향 선택·원문 대조·질문이 화면 데이터에 실려 있다
    approved = next(it for it in body["items"] if it["decision"] == "APPROVED")
    assert approved["angles"] and approved["claims"]
    assert approved["chosen_angle_id"] >= 1


def test_invalidated_item_carries_diff(fresh_root: Path, tmp_path):
    mini = _load_app(fresh_root, tmp_path / "data")
    body = mini.app.test_client().get("/api/load").get_json()
    invalid = next(it for it in body["items"] if it["decision"] == "INVALIDATED")
    assert invalid["diff"] and invalid["invalidated_by"]


def test_demo_seed_only_fills_empty_slots(fresh_root: Path, tmp_path):
    mini = _load_app(fresh_root, tmp_path / "data")
    seed = json.loads(SEED.read_text(encoding="utf-8"))
    real = {"EV-1002": {"event_id": "EV-1002", "title": "실제 자산", "angles": [{"id": 1, "key": "core_claim"}], "facts": []}}
    items = dict(real)
    history: list = []
    ledger: list = []
    seen: dict = {}
    merged = mini.merge_demo_seed(items=items, history=history, ledger=ledger, seen=seen, chosen={})
    assert items["EV-1002"]["title"] == "실제 자산", "실제 재료가 있는 항목은 덮어쓰지 않는다"
    assert "EV-DEMO-4001" in items, "빈 자리는 데모로 채운다"
    assert merged["drafts"] == seed["drafts"]
    assert history, "이력이 비면 데모 이력을 쓴다"


def test_no_seed_file_means_no_demo(project: Path, tmp_path):
    mini = _load_app(project, tmp_path / "data")
    body = mini.app.test_client().get("/api/load").get_json()
    assert body["demo_seed"]["loaded"] is False
    assert "EV-DEMO-4001" not in {it["event_id"] for it in body["items"]}
    assert body["drafts_count"] == 0
