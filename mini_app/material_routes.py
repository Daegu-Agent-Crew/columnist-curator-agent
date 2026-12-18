"""Mini-app material workflow. Keys live only in an active worker, never in jobs/SQLite."""
from __future__ import annotations

import hashlib
import json
import threading
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from urllib.parse import urlparse

from flask import jsonify, request
from src.agent.materials import MaterialAnalysisError, VERSION, source_chunks


def install_material_routes(app, namespace):
    class Host:
        def __getattr__(self, name):
            return namespace[name]
    h = Host()
    executor = ThreadPoolExecutor(max_workers=2, thread_name_prefix="material-reader")
    jobs = {}
    lock = threading.RLock()

    def signature(value):
        return hashlib.sha256(json.dumps(value, ensure_ascii=False, sort_keys=True).encode()).hexdigest()

    def settings(conn, ledger_query=""):
        persona = h._kv_get(conn, "persona", {})
        presets = h._kv_get(conn, "presets", {})
        state = h.rubric_state(conn, persona)
        eff = h.effective_config(presets, persona, persona.get("preset"))
        history = h._kv_get(conn, "history", [])
        ledger = h.publication_ledger(conn, ledger_query)
        snap = h.compute_snapshot(history)
        ids = h.rubric_active_ids(state, "select")
        definitions = []
        for cid in ids:
            sub = h._RUBRIC_SUBS.get(cid) or h._RUBRIC_FUN.get(cid) or {}
            definitions.append({"id": cid, "name": sub.get("name", cid),
                                "description": state.get("overrides", {}).get(cid) or sub.get("description", "")})
        ctx = {"audience": eff["audience"], "tone": eff["tone"], "preset": eff["name"],
               "goal": "원문을 이해하고 내 독자에게 맞는 글쓰기 재료를 준비한다",
               "preferred_angles": eff["angle_styles"], "selection_criteria_ids": ids,
               "criteria_definitions": definitions, "editorial_memo": state.get("memo", ""),
               "allowed_angles": [a for a in h.ANGLE_STYLES if a not in snap["rejected_angles"]],
               "rejected_angles": snap["rejected_angles"], "rejected_keywords": eff.get("rejected_keywords", []),
               "published_ledger": ledger, "ledger_query": ledger_query,
               "published_total": conn.execute("SELECT count(*) FROM published_posts").fetchone()[0],
               "published_scope": "실제 발행 기록 중 자료와 관련된 글 또는 최근 글 최대 20개"}
        return ctx, signature([persona, presets, state, history, ledger, h._kv_get(conn, "publications_version")]), snap

    def record(conn, run_id, event, trace, status, eid=""):
        conn.execute("CREATE TABLE IF NOT EXISTS material_runs (run_id TEXT PRIMARY KEY, created_at TEXT, event_id TEXT, status TEXT, input_json TEXT, trace_json TEXT)")
        conn.execute("INSERT INTO material_runs VALUES (?,?,?,?,?,?)", (
            run_id, h.now_iso(), eid, status,
            json.dumps({"title": event.get("title"), "source_url": event.get("source_url"),
                        "source_chars": len(event.get("source_body", "")), "source_sha256": hashlib.sha256(event.get("source_body", "").encode()).hexdigest()}, ensure_ascii=False),
            json.dumps(trace, ensure_ascii=False)))

    def blocked_reason(event, items, snap, ctx):
        for eid, item in items.items():
            if eid == event.get("event_id"):
                continue
            if (item.get("source_body") or item.get("body")) == event["source_body"]:
                return "SILENT_DUPLICATE", "이미 수집한 같은 원문입니다. 기존 자료를 열었습니다.", eid
        eid = event.get("event_id")
        if eid in snap["temp_rejected"]:
            return "SILENT_REJECTED", "사용자가 보류한 자료입니다. 다시 분석하려면 보류를 먼저 되돌려 주세요.", eid
        for kw in ctx["rejected_keywords"]:
            if kw and kw in event["title"] + "\n" + event["source_body"]:
                return "SILENT_REJECTED", f"사용자가 제외한 키워드 '{kw}'가 포함되어 새 제안을 만들지 않았습니다.", eid
        if not ctx["allowed_angles"]:
            return "SILENT_REJECTED", "사용자가 허용한 글쓰기 방향이 없어 새 제안을 만들지 않았습니다.", eid
        return None

    def response_for(eid, **extra):
        _, item = h.find_view_item(eid)
        return {"ok": True, "event_id": eid, "item": item, "verdict": item["verdict"],
                "verdict_detail": item["verdict_detail"], "message": item.get("reason", ""), **extra}

    def worker(job_id, event, context, settings_hash, previous_hash, api_key):
        def update(message):
            with lock:
                jobs[job_id]["progress"] = message
        def cancelled():
            with lock:
                return jobs[job_id]["cancelled"]
        trace = {"engine": "deepagents", "version": VERSION, "context": context, "tool_calls": []}
        try:
            brief, trace = h.analyze_material_bundle(event["source_body"], context, api_key,
                                                    progress=update, cancelled=cancelled)
            if event["title_origin"] != "user":
                event = dict(event, title=brief["title"], title_origin="generated")
            trace["result"] = brief
            with lock:
                if cancelled():
                    raise MaterialAnalysisError("분석을 취소했습니다.", trace)
                conn = h.get_db()
                try:
                    with h._tx(conn):
                        _, current_hash, snap = settings(conn, context.get("ledger_query", ""))
                        items = h._kv_get(conn, "items", {})
                        previous = items.get(event.get("event_id"))
                        if settings_hash != current_hash or (previous_hash and signature(previous) != previous_hash):
                            raise MaterialAnalysisError("분석 중 설정이나 글감 상태가 바뀌었습니다. 최신 상태에서 다시 분석해 주세요.", trace)
                        # Another request may have completed the same source in the meantime.
                        duplicate = blocked_reason(event, items, snap, context)
                        if duplicate:
                            raise MaterialAnalysisError("같은 자료가 처리되었거나 제외 상태가 바뀌었습니다. 목록을 새로고침해 주세요.", trace)
                        eid, seq = (event["event_id"], previous["seq"]) if previous else h._reserve_event_ids(conn)
                        recommendation = brief["recommendation"]
                        detail = {"recommend": "ADOPT", "hold": "SILENT_CONSTITUTION", "duplicate": "SILENT_DUPLICATE"}[recommendation]
                        # Angles explicitly rejected by the user cannot reappear, even if a model misbehaves.
                        suggestions = [s for s in brief["suggestions"] if s["angle_key"] in context["allowed_angles"]]
                        angles = [{"id": i+1, "key": s["angle_key"], "title": s["title"], "gist": s["gist"],
                                   "material_indices": s["material_indices"], "next_step": s["next_step"]} for i,s in enumerate(suggestions)]
                        claims = [{"text": m["content"], "source_quote": m["source_quote"], "status": "vague", "evidence": [i]}
                                  for i,m in enumerate(brief["materials"])]
                        facts = [{"event_name": m["content"], "quote": m["source_quote"], "source_url": event["source_url"],
                                  "person": "", "period": "", "figure": ""} for m in brief["materials"]]
                        item = dict(event, event_id=eid, seq=seq, material_brief=brief, analysis_trace=trace, analysis_run_id=job_id,
                                    body=event["source_body"], facts=facts, claims=claims, angles=angles,
                                    questions=[s["next_step"] for s in suggestions], counterargument={},
                                    verdict="ADOPT" if recommendation == "recommend" else "SILENT", verdict_detail=detail,
                                    reason=brief["reason"], gate="materials", origin="analyzed", evaluated_at=h.now_iso(),
                                    created_at=(previous or {}).get("created_at") or h.now_iso(), model_used=trace.get("model", ""),
                                    selection_criteria_ids=context["selection_criteria_ids"],
                                    source_hash=h.content_hash(dict(event, body=event["source_body"])))
                        if recommendation == "recommend":
                            item.update(pack_id=f"PACK-{eid}", pack_path=f"mini-app/{eid}")
                        if previous and (previous.get("source_body") or previous.get("body")) != event["source_body"]:
                            history = h._kv_get(conn, "history", [])
                            history.append({"seq": max([r.get("seq", 0) for r in history] or [0])+1, "kind": "invalidate",
                                            "event_id": eid, "by_event": job_id, "at": h.now_iso(), "reason": "원문이 변경되어 이전 승인을 해제했습니다.",
                                            "diff": [f"원문 {len(previous.get('source_body') or previous.get('body') or ''):,}자 → {len(event['source_body']):,}자"]})
                            h._kv_set(conn, "history", history)
                        items[eid] = item
                        h._kv_set(conn, "items", items)
                        record(conn, job_id, event, trace, "completed", eid)
                    result = response_for(eid, blocked=False, gemini_called=True, model_used=trace.get("model", ""))
                finally:
                    conn.close()
                jobs[job_id].update(status="completed", progress="분석 완료", result=result)
        except Exception as exc:
            message = str(exc) if isinstance(exc, MaterialAnalysisError) else "분석을 완료하지 못했습니다. 기존 자료는 보존됩니다."
            trace = getattr(exc, "trace", None) or trace
            with lock:
                state = "cancelled" if jobs[job_id]["cancelled"] else "failed"
                jobs[job_id].update(status=state, progress=message, result={"ok": False, "code": state, "error": message, "collected": event})
            conn = h.get_db()
            try:
                with h._tx(conn):
                    record(conn, job_id, event, dict(trace, outcome=state, error=message), state, event.get("event_id", ""))
            finally:
                conn.close()

    @app.post("/api/materials/analyze")
    def material_start():
        data = request.get_json(silent=True) or {}
        conn = h.get_db()
        try:
            items = h._kv_get(conn, "items", {})
            source = items.get(str(data.get("event_id") or "")) or data
            context, settings_hash, snap = settings(conn, str(source.get("title") or source.get("source_url") or source.get("url") or "")[:400])
        finally:
            conn.close()
        retry_id = str(data.get("event_id") or "")
        previous = items.get(retry_id) if retry_id else None
        if retry_id and not previous:
            return jsonify(ok=False, code="not_found", error="글감을 찾을 수 없습니다."), 404
        changed_source = bool(previous and data.get("replace_source") is True and str(data.get("body") or "").strip())
        if previous and not changed_source and (retry_id in snap["approvals"] or retry_id in snap.get("forced", {})):
            return jsonify(ok=False, code="already_selected", error="채택한 자료입니다. 다시 분석하려면 채택을 되돌려 주세요."), 409
        key, _ = h._resolve_key(data)
        body = str(data.get("body") or "").strip() if not previous or changed_source else (previous.get("source_body") or previous.get("body") or "")
        url = str((previous or data).get("source_url") or (previous or data).get("url") or "").strip()
        title = str((previous or data).get("title") or "").strip()[:200]
        fetch = dict((previous or {}).get("fetch") or {})
        topic_url = (previous or {}).get('topic_url', '')
        source_title = str((previous or {}).get("source_title") or fetch.get("title") or "")[:200]
        # Older rows have no provenance. A source prefix is the old fallback, not a user title.
        old_excerpt = bool(title and body and body.startswith(title.rstrip("…")))
        title_origin = (previous or {}).get("title_origin") or (
            "user" if title and not previous else "source" if previous and previous.get("origin") == "collected"
            else "pending" if not title or old_excerpt else "user")
        if previous and previous.get("origin") == "collected":
            source_title = source_title or title
        if not body and url:
            info = h._fetch_media(url, key=key)
            body = str(info.get("body") or "")
            title = title or str(info.get("title") or "")[:200]
            source_title = str(info.get("title") or "")[:200]
            fetch = {k: v for k,v in info.items() if k != "body"}
            if info.get('source_url') and info['source_url'] != url:
                topic_url, url = url, info['source_url']
            if not body.strip():
                return jsonify(ok=False, code="needs_paste", title=title, fetch=fetch,
                               error=info.get("note") or "원문을 가져오지 못했습니다. 본문을 붙여 넣어 주세요."), 400
        event = {"event_id": retry_id, "title": title or "제목 생성 대기", "source_body": body, "source_url": url,
                 "source_title": source_title, "title_origin": title_origin,
                 "topic_url": topic_url,
                 "original_url": (previous or {}).get('original_url') or fetch.get('original_url', ''),
                 "supplements": (previous or {}).get('supplements', []),
                 "source_note": (previous or {}).get('source_note') or fetch.get('note', ''),
                 "source": str((previous or data).get("source") or urlparse(url).netloc or "직접 입력"),
                 "published_at": str((previous or data).get("published_at") or ""),
                 "request_line": str(data.get("request_line") or (previous or {}).get("request_line") or "")[:500],
                 "fetch": fetch, "tags": h.derive_tags(title + "\n" + body)}
        try:
            source_chunks(body)
        except MaterialAnalysisError as exc:
            return jsonify(ok=False, code="source_limit", error=str(exc), collected=event), 400
        block = blocked_reason(event, items, snap, context)
        if block:
            detail, reason, existing_id = block
            conn = h.get_db()
            try:
                with h._tx(conn):
                    if not existing_id:
                        existing_id, seq = h._reserve_event_ids(conn)
                        item = dict(event, event_id=existing_id, seq=seq, body=body, claims=[], facts=[], angles=[],
                                    verdict="SILENT", verdict_detail=detail, reason=reason, gate="materials_guard", created_at=h.now_iso())
                        fresh = h._kv_get(conn, "items", {})
                        fresh[existing_id] = item
                        h._kv_set(conn, "items", fresh)
                    record(conn, str(uuid.uuid4()), event, {"engine": "code_guard", "outcome": detail,
                           "reason": reason, "tool_calls": [], "model_called": False}, "skipped", existing_id)
            finally:
                conn.close()
            return jsonify(response_for(existing_id, blocked=True, gemini_called=False, message=reason))
        if not key:
            return jsonify(ok=False, code="no_key", error="설정에서 Gemini 키를 입력해 주세요.", collected=event), 400
        context.update(title=event["title"], source_title=source_title, request_line=event["request_line"], source_url=url)
        if "file_data" in str(fetch.get("method", "")):
            context["collection_note"] = "영상 인식으로 생성된 텍스트입니다. 영상 전체를 정확히 전사했는지 확인되지 않았습니다. limitations에 명시하세요."
        with lock:
            # Keep bounded worker concurrency and no duplicate in-flight analysis.
            active = [j for j in jobs.values() if j["status"] == "running"]
            if len(active) >= 2 or any(j["source_hash"] == signature(body) for j in active):
                return jsonify(ok=False, code="busy", error="자료 분석이 진행 중입니다. 완료 후 다시 시도해 주세요."), 409
            for jid in list(jobs):
                if jobs[jid]["status"] != "running" and time.time() - jobs[jid]["started"] > 3600:
                    del jobs[jid]
            job_id = str(uuid.uuid4())
            jobs[job_id] = {"status": "running", "progress": "전체 원문을 구간별로 읽을 준비를 하고 있습니다", "cancelled": False,
                            "source_hash": signature(body), "started": time.time()}
            executor.submit(worker, job_id, event, context, settings_hash, signature(previous) if previous else "", key)
        return jsonify(ok=True, job_id=job_id, status="running"), 202

    @app.get("/api/materials/jobs/<job_id>")
    def material_job(job_id):
        with lock:
            job = jobs.get(job_id)
            if not job:
                return jsonify(ok=False, code="not_found", error="분석 작업을 찾을 수 없습니다. 서버 재시작 후에는 다시 실행해 주세요."), 404
            return jsonify(ok=True, job_id=job_id, **{k: job[k] for k in ("status", "progress", "result") if k in job})

    @app.post("/api/materials/jobs/<job_id>/cancel")
    def material_cancel(job_id):
        with lock:
            job = jobs.get(job_id)
            if not job:
                return jsonify(ok=False, error="분석 작업을 찾을 수 없습니다."), 404
            if job["status"] != "running":
                return jsonify(ok=False, error="이미 끝난 분석입니다."), 409
            job["cancelled"] = True
            job["progress"] = "취소 요청됨 · 진행 중인 모델 응답이 돌아오면 저장 없이 종료합니다"
            return jsonify(ok=True, message=job["progress"])

    @app.get("/api/materials/runs/<run_id>")
    def material_run(run_id):
        conn = h.get_db()
        try:
            if not conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='material_runs'").fetchone():
                return jsonify(ok=False, error="실행 기록이 없습니다."), 404
            row = conn.execute("SELECT created_at,event_id,status,input_json,trace_json FROM material_runs WHERE run_id=?", (run_id,)).fetchone()
            if not row:
                return jsonify(ok=False, error="실행 기록을 찾을 수 없습니다."), 404
            decisions = [r for r in h._kv_get(conn, "history", []) if r.get("event_id") == row[1]]
            return jsonify(run_id=run_id, created_at=row[0], event_id=row[1], status=row[2], input=json.loads(row[3]),
                           trace=json.loads(row[4]), decisions=decisions)
        finally:
            conn.close()
