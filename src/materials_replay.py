"""Run the mini-app submission scenarios in an isolated temporary SQLite database.

python -m src.materials_replay --output runs/materials-demo
"""
from __future__ import annotations
import argparse
import importlib.util
import json
import os
import sys
import tempfile
import time
from pathlib import Path

from .agent.materials import analyze_material
from .agent.material_reference import MaterialReferenceModel, scripted_brief

SOURCE = ("시연용 합성 인터뷰: 제작자는 원하는 그림의 이름을 몰라 AI에게 용어를 물어봤다. "
          "그림 기법을 비교하고 결과물을 직접 확인했다고 설명했다. ") * 65 + "마지막으로 그는 모르는 용어를 먼저 질문한 것이 작업을 시작하는 데 도움이 됐다고 말했다."


def replay(output: Path):
    root = Path(__file__).resolve().parent.parent
    output.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="curator-material-replay-") as directory:
        os.environ["DATA_DIR"] = directory
        os.environ["COLUMNIST_AGENT_ROOT"] = str(root)
        spec = importlib.util.spec_from_file_location("material_replay_app", root / "mini_app/app.py")
        mini = importlib.util.module_from_spec(spec)
        sys.modules[spec.name] = mini
        spec.loader.exec_module(mini)
        mini.app.config.update(TESTING=True)
        def offline(source, ctx, key, **kwargs):
            result, trace = analyze_material(source, ctx, model=MaterialReferenceModel(output=scripted_brief(source, ctx)), **kwargs)
            trace["mode"] = "offline_scripted"
            return result, trace
        mini.analyze_material_bundle = offline
        client = mini.app.test_client()
        records = []
        def analyze(payload, label):
            response = client.post('/api/materials/analyze', json=payload, headers={"X-Gemini-Key": "offline-demo-not-a-secret"})
            result = response.get_json()
            if response.status_code == 202:
                jid = result["job_id"]
                for _ in range(600):
                    job = client.get('/api/materials/jobs/'+jid).get_json()
                    if job["status"] != "running":
                        result = job["result"]
                        break
                    time.sleep(.01)
                else:
                    raise RuntimeError("offline replay timed out")
            if not result.get("ok"):
                raise RuntimeError(result)
            records.append({"scenario": label, "event_id": result["event_id"], "verdict": result["verdict"],
                            "blocked": result.get("blocked", False), "message": result.get("message", "")})
            return result["item"]
        article = {"title": "[합성 시연] 모르는 용어를 질문한 제작자", "body": SOURCE}
        item = analyze(article, "01 전체 자료 분석과 제안")
        eid = item["event_id"]
        analyze(article, "02 같은 자료 재입력 — 모델 호출 없음")
        conn = mini.get_db()
        with conn:
            persona = mini._kv_get(conn, "persona", {})
            persona.setdefault("overrides", {})["audience"] = "처음 글을 쓰는 비전공 실무자"
            mini._kv_set(conn, "persona", persona)
        conn.close()
        analyze({"event_id": eid}, "03 독자층 변경 후 개인화")
        client.post('/api/rubric', json={"action": "memo", "memo": "구체적 수치 필수"})
        held = analyze({"title": "[합성 시연] 추가 사례", "body": SOURCE + " 정량 수치는 제시하지 않았다."}, "04 기준 미충족 — 요약은 보존")
        assert held["verdict"] == "SILENT" and held["material_brief"]["summary"]
        client.post('/api/rubric', json={"action": "memo", "memo": ""})
        client.post('/api/decide', json={"event_id": eid, "action": "reject_temp"})
        analyze({"event_id": eid}, "05 사용자 거절 — 새 제안 없음")
        client.post('/api/decide', json={"event_id": eid, "action": "undo"})
        analyze({"event_id": eid}, "06 거절 되돌린 뒤 재분석")
        client.post('/api/decide', json={"event_id": eid, "action": "approve", "angle_id": 1})
        changed = analyze({"event_id": eid, "replace_source": True, "body": SOURCE + " 정정: 제작자는 비교만 했으며 아직 결과를 선택하지 않았다고 말했다."}, "07 원문 정정 — 이전 승인 무효화")
        assert changed["decision"] == "INVALIDATED"
        conn = mini.get_db()
        rows = conn.execute('SELECT run_id,created_at,event_id,status,input_json,trace_json FROM material_runs ORDER BY rowid').fetchall()
        history = mini._kv_get(conn, 'history', [])
        conn.close()
        exported = [{"run_id": r[0], "created_at": r[1], "event_id": r[2], "status": r[3],
                     "input": json.loads(r[4]), "trace": json.loads(r[5])} for r in rows]
        bundle = {"mode": "offline_scripted", "synthetic": True, "not_live_quality_evidence": True,
                  "source": SOURCE, "scenarios": records, "runs": exported,
                  "history": [r for r in history if r.get('event_id') == eid]}
        (output/'replay.json').write_text(json.dumps(bundle, ensure_ascii=False, indent=2))
        print(json.dumps({"scenarios": len(records), "runs": len(exported), "output": str(output/'replay.json'),
                          "mode": "offline_scripted"}, ensure_ascii=False))


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--output', type=Path, default=Path('runs/materials-demo'))
    replay(parser.parse_args().output)

if __name__ == '__main__':
    main()
