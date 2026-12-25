/*
 * 편집 흐름 — 글감 추가·수집 → 코드 게이트 → 전체 원문 구간 분석(진행·취소·실행 기록) → 방향 채택 → 초안
 * (평가 기준·스타일 검토) → 다시 쓰기·복원 → 자료 보강 대화 → GitHub 발행.
 * 화면(app.js)과 Kotlin 브리지(call) 사이의 순서만 다룬다. 규칙은 core.js · rubric.js · materials.js 에 있다.
 */
(function (root, factory) {
  const api = factory();
  if (typeof module !== "undefined" && module.exports) module.exports = api;
  else root.CCAWorkflow = api;
})(typeof self !== "undefined" ? self : this, function () {
  "use strict";

  function localDate() {
    const d = new Date();
    const pad = (n) => String(n).padStart(2, "0");
    return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`;
  }

  function firstLine(text) {
    const line = String(text || "").split("\n").find((l) => l.trim()) || "제목 없음";
    return line.trim().slice(0, 60);
  }

  /** 붙여넣기 안내가 필요한 수집 실패. UI 는 본문 붙여넣기 칸을 연다. */
  class NeedsPasteError extends Error {
    constructor(message, info) {
      super(message);
      this.name = "NeedsPasteError";
      this.info = info || {};
    }
  }

  const ANALYSIS_TIMEOUT_MS = 10 * 60 * 1000;
  const MAX_RUNNING_JOBS = 2;

  function createWorkflow(deps) {
    const call = deps.call;
    const core = deps.core;
    const R = deps.rubric || (typeof require === "function" ? require("./rubric.js") : self.CCARubric);
    const M = deps.materials || (typeof require === "function" ? require("./materials.js") : self.CCAMaterials);
    const S = deps.similarity || (typeof require === "function" ? require("./similarity.js") : self.CCASimilarity);
    const today = deps.today || localDate;
    const now = deps.now || (() => new Date().toISOString());
    const clock = deps.clock || (() => Date.now());
    const newId = deps.newId || (() => "J-" + Math.random().toString(36).slice(2, 10) + clock().toString(36));
    const jobs = new Map();
    const enrichBusy = new Set();

    // ---------------------------------------------------------------- 설정
    async function settings() {
      const s = Object.assign(core.defaultSettings(), (await call("settings.get")) || {});
      s.rubric = M.rubricStateOf(s);
      s.sources = M.sourcesOf(s);
      return M.effectiveSettings(s);
    }

    async function saveSettings(partial) {
      const merged = Object.assign(await settings(), partial || {});
      merged.repo = core.normalizeRepo(merged.repo);
      merged.branch = String(merged.branch || "").trim() || "main";
      if (!/^https:\/\//.test(String(merged.pagesBase || ""))) throw new Error("Pages 주소는 https:// 로 시작해야 합니다");
      merged.rejectedKeywords = (merged.rejectedKeywords || []).map((k) => String(k).trim()).filter(Boolean).slice(0, 50);
      delete merged.requireEvidence; // 평가 기준표의 선별 트랙에서 매번 계산한다
      return call("settings.save", { settings: merged });
    }

    /** 평가 기준표 변경(장르·항목 용도·항목 프롬프트·전체 지침). */
    async function rubricAction(data) {
      const s = await settings();
      const r = R.applyAction(s.rubric, data);
      await saveSettings({ rubric: r.state });
      return r;
    }

    // ---------------------------------------------------------------- 조회
    async function getMaterial(id) {
      const m = await call("materials.get", { id });
      if (!m) throw new Error(`글감 ${id} 를 찾지 못했습니다`);
      return m;
    }

    async function getDraft(id) {
      const d = await call("drafts.get", { id });
      if (!d) throw new Error(`초안 ${id} 를 찾지 못했습니다`);
      return d;
    }

    async function decoratedDraft(id) {
      const d = await getDraft(id);
      return core.decorateDraft(d, d.references ? null : await call("materials.get", { id: d.material_id }));
    }

    function saveMaterial(material, expectUpdatedAt) {
      const args = { material };
      if (expectUpdatedAt) args.expectUpdatedAt = expectUpdatedAt;
      return call("materials.save", args);
    }

    // ---------------------------------------------------------------- 글감 추가
    async function addMaterial(input) {
      const url = String(input.url || "").trim();
      const text = String(input.text || "").trim();
      const title = String(input.title || "").trim().slice(0, 200);
      if (!url && !text) throw new Error("URL 또는 본문을 입력해 주세요");
      if (url) {
        let parsed;
        try {
          parsed = new URL(url);
        } catch (_e) {
          throw new Error("올바른 http/https URL을 입력해 주세요");
        }
        if (!["http:", "https:"].includes(parsed.protocol) || !parsed.hostname) throw new Error("올바른 http/https URL을 입력해 주세요");
      }
      const s = await settings();
      const existing = (await call("materials.list")) || [];
      if (url) {
        const key = M.normalizeCollectUrl(url);
        const dup = existing.find((m) => [m.url, m.topic_url].some((u) => u && M.normalizeCollectUrl(u) === key));
        if (dup) return { duplicate: dup, material: null };
      }
      let body = text;
      let sourceTitle = "";
      let finalUrl = url;
      let truncated = false;
      let fetchInfo = null;
      const extra = {};
      if (url && !text) {
        const media = await call("fetch.media", { url });
        if (media.status !== "ok" || !String(media.body || "").trim()) {
          throw new NeedsPasteError(media.note || "원문을 가져오지 못했습니다. 본문을 붙여 넣어 주세요.", media);
        }
        body = media.body;
        sourceTitle = media.title || "";
        finalUrl = media.source_url || url;
        truncated = !!media.truncated;
        fetchInfo = { status: media.status, method: media.method, media: media.media, note: media.note || "", diagnostics: media.diagnostics || [] };
        if (media.topic_url) extra.topic_url = media.topic_url;
        if (media.original_url) extra.original_url = media.original_url;
        if (media.published_at) extra.published_at = media.published_at;
        if (media.note) extra.source_note = media.note;
      }
      const material = Object.assign({
        url: finalUrl,
        title: title || sourceTitle || firstLine(body),
        user_title: !!title,
        source_title: sourceTitle,
        body,
        truncated,
        fetch: fetchInfo,
        request_line: String(input.requestLine || "").trim().slice(0, 500),
        added_at: now(),
        decisions: [],
        origin: url && !text ? "fetched" : "pasted",
      }, extra);
      const gate = core.preFilter(material, {
        bannedPhrases: s.bannedPhrases,
        requireEvidence: s.requireEvidence,
        existing: existing.map((m) => ({ id: m.id, url: m.url, contentHash: m.content_hash })),
      });
      if (gate.verdict === "SILENT_DUPLICATE") return { duplicate: existing.find((m) => m.id === gate.details.matched) || null, material: null };
      material.content_hash = gate.contentHash;
      material.gate = { verdict: gate.verdict, reason: gate.reason, proceed: gate.proceed, details: gate.details };
      material.status = gate.proceed ? "new" : "filtered";
      return { duplicate: null, material: await saveMaterial(material) };
    }

    // ---------------------------------------------------------------- 전체 원문 분석(작업)
    async function settingsSnapshot() {
      const s = await settings();
      const materials = (await call("materials.list")) || [];
      const pubs = (await call("publications.list", { query: "", limit: 1000 })) || [];
      const snap = M.computeSnapshot(materials);
      const ctx = M.editorialContext(s, pubs, snap);
      const hash = M.signature([s, pubs.map((p) => p.fingerprint || p.slug), snap]);
      return { s, materials, pubs, snap, ctx, hash };
    }

    async function saveRun(runId, material, status, trace) {
      const body = String(material.body || "");
      const doc = {
        run_id: runId, created_at: now(), material_id: material.id, status,
        input: { title: material.title, source_url: material.url || "", source_chars: body.length, source_sha256: body ? core.sha256Hex(body) : "" },
        trace,
      };
      await call("docs.put", { key: "run:" + runId, doc });
      return doc;
    }

    function jobView(job) {
      return { job_id: job.id, material_id: job.materialId, status: job.status, progress: job.progress, read: job.read, total: job.total, run_id: job.id, error: job.error || "", result: job.result || null };
    }

    function jobFor(materialId) {
      for (const job of jobs.values()) if (job.materialId === materialId && job.status === "running") return jobView(job);
      let latest = null;
      for (const job of jobs.values()) if (job.materialId === materialId) latest = job;
      return latest ? jobView(latest) : null;
    }

    function cancelAnalysis(jobId) {
      const job = jobs.get(jobId);
      if (!job) throw new Error("분석 작업을 찾을 수 없습니다.");
      if (job.status !== "running") throw new Error("이미 끝난 분석입니다.");
      job.cancelled = true;
      job.progress = "취소 요청됨 · 진행 중인 모델 응답이 돌아오면 저장 없이 종료합니다";
      if (job.onProgress) job.onProgress(jobView(job));
      return job.progress;
    }

    async function generateJson(prompt, receipt, trace) {
      const res = await call("gemini.generate", { prompt, json: true, maxTokens: 8192, temperature: 0.15 });
      receipt.model = res.model;
      trace.models = Array.from(new Set((trace.models || []).concat([res.model])));
      return core.parseModelJson(res.text);
    }

    /**
     * 분석을 시작한다. 반환값의 promise 는 저장된 글감(또는 모델을 부르지 않은 이유)으로 끝난다.
     * 키·원문 해시는 Kotlin 이 가진다. JS 실행 기록에는 키가 들어갈 수 없다.
     */
    async function startAnalysis(id, opts) {
      const onProgress = opts && opts.onProgress;
      const stored = await getMaterial(id);
      const replace = opts && opts.replaceBody !== undefined;
      // 원문 교체는 저장된 글감을 건드리지 않고 새 본문으로만 분석한다. 성공해야 한 번에 바꾼다.
      const m = replace ? Object.assign({}, stored, { body: opts.replaceBody, truncated: false }) : stored;
      const env = await settingsSnapshot();
      if (!replace && m.status === "drafted") throw new Error("채택한 자료입니다. 다시 분석하려면 채택을 되돌려 주세요.");
      if (!replace && M.forcedDecision(m)) throw new Error("직접 고른 자료입니다. 다시 분석하려면 직접 고르기를 되돌려 주세요.");
      M.sourceChunks(m.body); // 비었거나 120,000자를 넘으면 여기서 멈춘다(잘라서 분석하지 않음)
      const block = M.blockedReason(m, env.materials, env.snap, env.ctx, env.pubs);
      if (block) {
        const [detail, reason, existingId, similarity] = block;
        const runId = newId();
        const trace = { engine: "code_guard", outcome: detail, reason, tool_calls: [], model_called: false };
        if (similarity) trace.similarity = similarity;
        await saveRun(runId, m, "skipped", trace);
        const job = { id: runId, materialId: id, status: "skipped", progress: reason, read: 0, total: 0, result: { blocked: true, detail, message: reason, existing_id: existingId } };
        jobs.set(runId, job);
        return { job: jobView(job), promise: Promise.resolve(job.result) };
      }
      const secrets = (await call("secrets.status")) || {};
      if (!secrets.gemini) throw new Error("설정에서 Gemini 키를 입력해 주세요.");
      const sourceHash = core.sha256Hex(m.body);
      const running = [...jobs.values()].filter((j) => j.status === "running");
      if (running.length >= MAX_RUNNING_JOBS || running.some((j) => j.sourceHash === sourceHash || j.materialId === id)) {
        throw new Error("자료 분석이 진행 중입니다. 완료 후 다시 시도해 주세요.");
      }
      const chunks = M.sourceChunks(m.body);
      const job = { id: newId(), materialId: id, status: "running", progress: "전체 원문을 구간별로 읽을 준비를 하고 있습니다", cancelled: false, sourceHash, started: clock(), read: 0, total: chunks.length, onProgress, replaceFrom: replace ? stored : null };
      jobs.set(job.id, job);
      const promise = runAnalysis(job, m, env, chunks);
      promise.catch(() => {});
      return { job: jobView(job), promise };
    }

    async function runAnalysis(job, m, env, chunks) {
      const ctx = Object.assign({}, env.ctx, { title: m.title, source_title: m.source_title || "", request_line: m.request_line || "", source_url: m.url || "" });
      const receipts = [];
      const trace = {
        engine: "android-chunked-gemini", version: M.VERSION, deep_agents: false,
        source_sha256: job.sourceHash, source_chars: String(m.body).length, chunk_size: M.CHUNK_SIZE, chunks_total: chunks.length,
        tool_calls: receipts, context: ctx, mode: "live", replace_source: !!job.replaceFrom,
        collection_note: m.truncated ? "수집 단계에서 120,000자 이후를 저장하지 않았습니다." : "",
      };
      const update = (message) => {
        job.progress = message;
        if (job.onProgress) job.onProgress(jobView(job));
      };
      const checkpoint = (message) => {
        if (job.cancelled) throw new M.MaterialAnalysisError("분석을 취소했습니다.", trace);
        if (clock() - job.started > ANALYSIS_TIMEOUT_MS) throw new M.MaterialAnalysisError("분석 대기 시간을 초과했습니다. 기존 자료는 보존됩니다.", trace);
        if (message) update(message);
      };
      try {
        const partNotes = [];
        const readIds = new Set();
        for (const batch of M.planBatches(chunks)) {
          checkpoint(`원문 구간을 읽고 있습니다 (${readIds.size}/${chunks.length})`);
          const receipt = { tool: "read_source_chunks", chunk_ids: batch.map((c) => c.chunk_id), ranges: batch.map((c) => [c.start, c.end]), source_sha256: job.sourceHash, attempts: 0 };
          receipts.push(receipt);
          let notes = null;
          let lastError = null;
          for (let attempt = 1; attempt <= 2 && !notes; attempt++) {
            receipt.attempts = attempt;
            const raw = await generateJson(M.readPrompt(batch, chunks.length, ctx), receipt, trace);
            checkpoint();
            try {
              notes = M.normalizeReadResult(raw, batch);
            } catch (e) {
              lastError = e;
            }
          }
          if (!notes) throw new M.MaterialAnalysisError(lastError.message, trace);
          notes.forEach((n) => {
            partNotes.push(n);
            readIds.add(n.chunk_id);
          });
          job.read = readIds.size;
          receipt.received_chunk_ids = notes.map((n) => n.chunk_id);
          checkpoint(`원문 ${readIds.size}/${chunks.length}구간 확인 · 전체 요약과 글쓰기 제안 준비 중`);
        }
        if (readIds.size !== chunks.length) throw new M.MaterialAnalysisError("원문 전체 또는 사용자 기준 조회가 완료되지 않았습니다.", trace);
        checkpoint("사용자 기준과 이전 글을 확인하고 있습니다");
        const ctxReceipt = { tool: "read_editorial_context", selection_criteria_ids: ctx.selection_criteria_ids, attempts: 0 };
        receipts.push(ctxReceipt);
        let brief = null;
        let lastError = null;
        for (let attempt = 1; attempt <= 2 && !brief; attempt++) {
          ctxReceipt.attempts = attempt;
          checkpoint("자료를 분석하고 있습니다");
          const prompt = M.synthesisPrompt(ctx, partNotes, { title: m.title, source_title: m.source_title, request_line: m.request_line, source_url: m.url, collection_note: trace.collection_note }) +
            (lastError ? `\n\n[이전 응답의 문제 — 고쳐서 다시 출력]\n${lastError.message}` : "");
          const raw = await generateJson(prompt, ctxReceipt, trace);
          checkpoint("분석 결과와 근거 위치를 확인하고 있습니다");
          try {
            brief = M.validateBrief(raw, m.body, ctx, partNotes);
          } catch (e) {
            if (!(e instanceof M.MaterialAnalysisError)) throw e;
            lastError = e;
          }
        }
        if (!brief) throw new M.MaterialAnalysisError(lastError.message, trace);
        if (trace.collection_note && !brief.limitations.includes(trace.collection_note)) brief.limitations.push(trace.collection_note);
        Object.assign(trace, {
          chunks_read: [...readIds].sort((a, b) => a - b), read_chars: String(m.body).length, complete: true,
          elapsed_seconds: Math.round((clock() - job.started) / 10) / 100, outcome: brief.recommendation, reason: brief.reason, model: (trace.models || []).join(","),
        });
        trace.result = brief;
        checkpoint();
        // 분석 중 설정·글감이 바뀌었으면 결과를 저장하지 않는다(원본 worker 의 충돌 보호).
        const fresh = await settingsSnapshot();
        const latest = await getMaterial(m.id);
        if (fresh.hash !== env.hash || latest.updated_at !== m.updated_at) {
          throw new M.MaterialAnalysisError("분석 중 설정이나 글감 상태가 바뀌었습니다. 최신 상태에서 다시 분석해 주세요.", trace);
        }
        const analysis = M.briefToAnalysis(brief, ctx, m.url, m.body);
        const updated = Object.assign({}, latest, {
          analysis,
          material_brief: brief,
          analysis_run_id: job.id,
          analysis_runs: [job.id].concat(latest.analysis_runs || []).slice(0, 20),
          analysis_meta: { model: trace.model, at: now(), chars: String(m.body).length, engine: trace.engine, chunks: chunks.length, chunks_read: trace.chunks_read.length },
          selection_criteria_ids: ctx.selection_criteria_ids,
        });
        if (job.replaceFrom) {
          const prevBody = String(latest.body || "");
          const drafts = ((await call("drafts.list")) || []).filter((d) => d.material_id === latest.id);
          Object.assign(updated, {
            body: m.body,
            truncated: false,
            chosen_angle: null,
            decisions: (latest.decisions || []).concat([{
              action: "invalidate", at: now(), run_id: job.id, reason: "원문이 변경되어 이전 승인을 해제했습니다.",
              diff: [`원문 ${prevBody.length.toLocaleString("en-US")}자 → ${String(m.body).length.toLocaleString("en-US")}자`],
              previous_source_sha256: core.sha256Hex(prevBody), source_sha256: job.sourceHash,
              drafts_before: drafts.map((d) => d.draft_id),
            }]),
          });
        }
        updated.status = M.liveDecisions(updated).pendingInvalidation ? "invalidated" : analysis.decision === "ADOPT" ? "analyzed" : "silent";
        if (!latest.user_title && brief.title) updated.title = brief.title;
        if (job.replaceFrom) updated.content_hash = core.contentHash(updated);
        const saved = await saveMaterial(updated, latest.updated_at);
        // 원문·승인 상태는 이미 저장됐다. 실행 기록 저장만 실패해도 성공한 교체를 실패로 알리면
        // 사용자가 이전 원문이 남았다고 오해한다. 기록 실패는 별도 표시하고 결과는 유지한다.
        let runSaved = true;
        try { await saveRun(job.id, saved, "completed", trace); }
        catch (_e) { runSaved = false; }
        job.status = "completed";
        job.result = { blocked: false, material: saved };
        update(runSaved ? "분석 완료" : "분석 완료 · 실행 기록 저장 실패");
        return saved;
      } catch (e) {
        const message = e instanceof M.MaterialAnalysisError ? e.message : `분석을 완료하지 못했습니다(${(e && e.message) || "오류"}). 기존 자료는 보존됩니다.`;
        job.status = job.cancelled ? "cancelled" : "failed";
        job.error = message;
        update(message);
        try {
          await saveRun(job.id, m, job.status, Object.assign({}, trace, { outcome: job.status, error: message }));
        } catch (_e) {
          /* 기록 저장 실패가 원래 오류를 가리지 않게 한다 */
        }
        throw new M.MaterialAnalysisError(message, trace);
      }
    }

    /**
     * 기존 글감의 원문을 바꾼다(원본 replace_source). 사용자가 명시적으로 확인해야 하고, 새 본문 전체 분석이
     * 성공한 뒤에만 원문·분석·무효화 기록을 한 번에 저장한다. 실패·취소·충돌이면 이전 원문과 채택이 그대로 남는다.
     */
    async function replaceSource(id, body, opts) {
      const o = opts || {};
      if (o.confirm !== true) throw new Error("원문을 바꾸면 이전 채택·고른 방향이 해제됩니다. 확인란을 먼저 체크해 주세요.");
      const text = String(body || "").trim();
      if (!text) throw new Error("바꿀 원문을 붙여 넣어 주세요.");
      const m = await getMaterial(id);
      if (text === String(m.body || "").trim()) throw new Error("지금 원문과 같습니다. 바뀐 내용이 없어 분석하지 않았습니다.");
      return startAnalysis(id, { onProgress: o.onProgress, replaceBody: text });
    }

    /** 기다렸다가 결과만 받는 간단한 경로(테스트·자동 흐름용). */
    async function analyze(id, opts) {
      const started = await startAnalysis(id, opts);
      const result = await started.promise;
      if (result && result.blocked) throw new Error(result.message);
      return result;
    }

    async function getRun(runId) {
      const doc = await call("docs.get", { key: "run:" + runId });
      if (!doc) throw new Error("실행 기록을 찾을 수 없습니다.");
      const m = await call("materials.get", { id: doc.material_id });
      return Object.assign({}, doc, { decisions: (m && m.decisions) || [] });
    }

    // ---------------------------------------------------------------- 결정
    async function decide(id, action, reason, angleKey) {
      const statuses = { hold: "held", reject: "rejected" };
      if (!(action in statuses) && action !== "restore") throw new Error(`알 수 없는 결정입니다(${action})`);
      const m = await getMaterial(id);
      const rec = { action, reason: String(reason || "").trim().slice(0, 300), at: now() };
      if (action !== "restore") {
        const s = await settings();
        const angles = (m.analysis && m.analysis.angles) || [];
        const chosen = angles.find((a) => a.key === angleKey) || angles.find((a) => a.id === m.chosen_angle) || angles[0];
        rec.angle_key = angleKey || (chosen && chosen.key) || (s.angleStyles || [])[0] || "core_claim";
      }
      if (action === "restore" && !M.liveDecisions(m).live.length) throw new Error("되돌릴 결정이 없습니다.");
      const decisions = (m.decisions || []).concat([rec]);
      // restore 는 마지막 유효 결정(직접 고르기 포함)을 취소한다 — 남은 결정이 상태를 정한다.
      const status = action === "restore" ? M.statusFromDecisions({ analysis: m.analysis, gate: m.gate, decisions }) : statuses[action];
      return saveMaterial(Object.assign({}, m, { status, decisions }), m.updated_at);
    }

    /**
     * 침묵 글감 직접 고르기(원본 force_adopt). 모델 없이 원문에서 각도 3개·질문 3개를 만들고 결정 이력에 남긴다.
     * 원래 분석은 그대로 두고, 되돌리기(restore)로 취소한다. 원문이 바뀐 뒤라면 그 사실을 확인해야 한다.
     */
    async function forceAdopt(id, opts) {
      const m = await getMaterial(id);
      if (M.forcedDecision(m)) return m;
      const { live, pendingInvalidation } = M.liveDecisions(m);
      const verdict = m.analysis ? String(m.analysis.decision || "") : m.gate && !m.gate.proceed ? String(m.gate.verdict || "SILENT_CONSTITUTION") : "";
      const silent = verdict.startsWith("SILENT") || (m.gate && !m.gate.proceed && !m.analysis);
      if (!silent || live.length) throw new Error("침묵(보류 판정) 상태의 글만 직접 고를 수 있습니다.");
      if (pendingInvalidation && !(opts && opts.confirmSourceChange === true)) {
        throw new Error("원문이 바뀌었습니다. 바뀐 원문을 확인했다고 표시한 뒤 직접 고르세요.");
      }
      const s = await settings();
      const rec = {
        action: "force", at: now(), reason: "임의 선별", from_verdict: verdict || "SILENT", enrich: "derived",
        pack: M.deriveForcedPack(m, s), source_sha256: core.sha256Hex(String(m.body || "")),
      };
      if (pendingInvalidation) rec.acknowledged_source_change = true;
      return saveMaterial(Object.assign({}, m, { status: "analyzed", chosen_angle: 1, decisions: (m.decisions || []).concat([rec]) }), m.updated_at);
    }

    // ---------------------------------------------------------------- 초안(평가 기준·스타일 검토)
    function writingSupplements(material, extraRows) {
      const rows = (material.supplements || []).slice();
      for (const r of extraRows || []) if (!rows.some((a) => a.id === r.id)) rows.push(r);
      return rows;
    }

    async function draftPrompt(m, angleId, note, s, rows) {
      const snap = M.computeSnapshot((await call("materials.list")) || []);
      return core.buildDraftPrompt(m, angleId, note, s, {
        rubricBlock: R.rubricPrompt(s.rubric, true, "write"),
        learnedDirective: M.directiveText(snap.rejected_angles),
        supplementText: M.supplementPrompt(rows),
      });
    }

    /** 생성과 분리된 스타일 검토 → 필요하면 한 번 보완(원본 finish_draft_styles). */
    async function finishStyles(s, content, prompt, model, instruction) {
      const meta = { repair_attempted: false, repair_used: false };
      if (!R.selectedStyles(s.rubric).length) return { content, model, review: {}, meta };
      const review = await reviewStyles(s, content, instruction);
      if (!Object.values(review).some((r) => r.status === "needs_work")) return { content, model, review, meta };
      meta.repair_attempted = true;
      try {
        const res = await call("gemini.generate", { prompt: R.styleRepairPrompt(prompt, content, review), json: false, maxTokens: 2600, temperature: 0.45 });
        const repaired = core.splitRevision(res.text).body;
        if (repaired.length < 40 || repaired.length > 8000) return { content, model, review, meta };
        const checked = await reviewStyles(s, repaired, instruction);
        if (R.acceptRepair(review, checked)) return { content: repaired, model: res.model, review: checked, meta: Object.assign(meta, { repair_used: true }) };
      } catch (_e) {
        /* 보완 실패는 원래 본문을 유지한다 */
      }
      return { content, model, review, meta };
    }

    async function reviewStyles(s, content, instruction) {
      try {
        const res = await call("gemini.generate", { prompt: R.styleReviewPrompt(s.rubric, content, instruction), json: true, maxTokens: 2200, temperature: 0.1 });
        return R.normalizeStyleReview(s.rubric, core.parseModelJson(res.text), content, instruction, res.model);
      } catch (_e) {
        return R.uncheckedReview(s.rubric);
      }
    }

    function scoreDraft(s, content, styled) {
      const result = R.evaluate(s.rubric, content);
      result.fun_scores = styled.review;
      result.style_review = styled.meta;
      return result;
    }

    async function assertFresh(m, s) {
      const latest = await getMaterial(m.id);
      if (latest.updated_at !== m.updated_at || core.sha256Hex(String(latest.body || "")) !== core.sha256Hex(String(m.body || "")) || M.stableJson(latest.supplements || []) !== M.stableJson(m.supplements || [])) {
        throw new Error("작성 중 원자료가 바뀌었습니다. 다시 써 주세요.");
      }
      if (M.signature(await settings()) !== M.signature(s)) throw new Error("작성 중 설정이 바뀌었습니다. 최신 설정으로 다시 써 주세요.");
      return latest;
    }

    async function createDraft(id, opts) {
      const note = String((opts && opts.note) || "").trim().slice(0, 300);
      const angleId = opts && opts.angleId;
      const s = await settings();
      const m = M.viewMaterial(await getMaterial(id));
      if (!m.analysis && !note) throw new Error("먼저 자료를 분석하거나 내 방향을 적어 주세요");
      const angle = core.findAngle(m.analysis, angleId);
      const prompt = (await draftPrompt(m, angleId, note, s, writingSupplements(m))) + "\n\n" + R.styleWritingPrompt(s.rubric);
      const res = await call("gemini.generate", { prompt, json: false, maxTokens: 4096, temperature: 0.55 });
      let content = core.cleanDraft(res.text);
      if (content.length < 40) throw new Error("초안이 비어 나왔습니다. 다시 시도해 주세요.");
      content = content.slice(0, 8000);
      const styled = await finishStyles(s, content, prompt, res.model, "");
      const result = scoreDraft(s, styled.content, styled);
      const latest = await assertFresh(m, s);
      const draft = await call("drafts.create", {
        materialId: m.id,
        title: String(m.title || "(제목 없음)").slice(0, 90),
        angleLabel: angle ? angle.title : note ? "내 방향" : "",
        content: styled.content,
        note,
        references: core.draftReferences(m),
        meta: { kind: "draft", comment: "초안 작성", model: styled.model, score: R.scoreSummary(result), rubric: result, angle_id: angle ? angle.id : null, supplements: (m.supplements || []).map((r) => r.id) },
      });
      await saveMaterial(Object.assign({}, latest, {
        status: "drafted",
        chosen_angle: angle ? angle.id : null,
        decisions: (latest.decisions || []).concat([{ action: "adopt", angle: angle ? angle.id : null, angle_key: angle ? angle.key : "custom", reason: note, at: now() }]),
      }), latest.updated_at);
      return Object.assign({}, draft, { lint_problems: core.lintPackText(styled.content, s.bannedPhrases), rubric: result });
    }

    function latestMeta(d) {
      const revs = d.revisions || [];
      for (let i = revs.length - 1; i >= 0; i--) if (revs[i].meta) return revs[i].meta;
      return null;
    }

    /** 다시 쓰기. opts.enrichmentId 가 있으면 그 보강 후보(와 관련 자료)를 반영한 새 버전을 쓴다. */
    async function revise(draftId, instruction, opts) {
      let ask = String(instruction || "").trim().slice(0, 400);
      const s = await settings();
      const d = await getDraft(draftId);
      const m = await call("materials.get", { id: d.material_id });
      if (!m || !String(m.body || "").trim()) throw new Error("원자료가 없습니다. 글감에서 원문을 먼저 가져와 주세요.");
      if (M.draftFromPreviousSource(m, draftId)) {
        throw new Error("이 초안은 교체 전 원문을 기준으로 작성됐습니다. 현재 원문으로 새 초안을 만든 뒤 다시 써 주세요.");
      }
      let extra = [];
      let enrichmentVersion = null;
      if (opts && opts.enrichmentId) {
        const state = (await call("docs.get", { key: "enrichment:" + m.id })) || M.emptyEnrichment();
        const candidate = state.candidates.find((r) => r.id === opts.enrichmentId);
        if (!candidate) throw new Error("이 초안의 보강 후보를 찾을 수 없습니다.");
        const wanted = new Set([candidate.id].concat(candidate.related_ids || []));
        extra = state.candidates.filter((r) => wanted.has(r.id));
        enrichmentVersion = state.version;
        ask = "선택한 보강 자료와 제안을 검토하여 관련 부분만 초안에 반영해 주세요. AI 제안을 사실로 단정하지 말고 기존 글의 방향을 유지하세요.";
      }
      const rows = writingSupplements(m, extra);
      if (M.totalChars(m, rows) > M.ENRICH_MAX_CHARS) throw new Error("원자료와 보강 자료 합계가 120,000자를 넘습니다.");
      const meta = latestMeta(d);
      const prevTotal = meta && meta.score && typeof meta.score.total === "number" ? meta.score.total : undefined;
      const angleId = m.chosen_angle || (meta && meta.angle_id);
      const sourceContext = await draftPrompt(m, angleId, d.note, s, rows);
      const prompt = (ask ? core.buildRevisionPrompt(d.content, ask, s, { prevTotal, sourceContext }) : sourceContext) + "\n\n" + R.styleWritingPrompt(s.rubric);
      const res = await call("gemini.generate", { prompt, json: false, maxTokens: 4096, temperature: 0.4 });
      let { comment, body } = ask ? core.splitRevision(res.text) : { comment: "", body: core.cleanDraft(res.text) };
      if (!ask) comment = "현재 작성 설정으로 새로 썼습니다.";
      if (body.length < 40) throw new Error("수정된 초안이 비어 나왔습니다. 다시 시도해 주세요.");
      body = body.slice(0, 8000);
      const styled = await finishStyles(s, body, prompt, res.model, ask);
      if (styled.meta.repair_used) comment = (comment || "요청대로 고쳤습니다.") + " 선택한 스타일을 한 번 더 보완했습니다.";
      const result = scoreDraft(s, styled.content, styled);
      const after = result.standard_total_score;
      const scoreLine = prevTotal !== undefined ? `루브릭 ${prevTotal.toFixed(1)} → ${after.toFixed(1)} (${after - prevTotal >= 0 ? "+" : ""}${(after - prevTotal).toFixed(1)})` : `루브릭 ${after.toFixed(1)}`;
      const response = (comment || "지시대로 고쳤습니다.") + " · 원문 전체 참조 · 현재 설정 적용 · " + scoreLine;
      await assertFresh(m, s);
      if (enrichmentVersion !== null) {
        const now2 = (await call("docs.get", { key: "enrichment:" + m.id })) || M.emptyEnrichment();
        if (now2.version !== enrichmentVersion) throw new Error("작성 중 보강 자료가 바뀌었습니다. 다시 반영해 주세요.");
      }
      // 새 버전은 지금 원문의 발췌로, 참조가 없던 이전 버전은 같은 발췌로 고정한다(mini_app api_draft_revise).
      const saved = await call("drafts.addRevision", {
        draftId, kind: opts && opts.enrichmentId ? "enrich" : "revise", content: styled.content,
        note: String(instruction || "").trim() || (opts && opts.enrichmentId ? "보강 자료 반영" : "현재 설정으로 다시 쓰기"),
        references: core.draftReferences(Object.assign({}, m, { supplements: rows })), freezeLatest: true, expectRevisionId: d.revision_id,
        meta: { kind: "revise", instruction: ask, comment: response, model: styled.model, score: R.scoreSummary(result), rubric: result, angle_id: angleId || null, supplements: rows.map((r) => r.id) },
      });
      return Object.assign({}, saved, { rubric: result, response_comment: response });
    }

    async function restore(draftId, revId) {
      const d = await getDraft(draftId);
      const rev = (d.revisions || []).find((r) => r.rev_id === revId);
      if (!rev) throw new Error("복원할 버전을 찾지 못했습니다");
      // 참조를 남기기 전 버전은 더 새 원문의 발췌를 빌려 오지 않는다.
      const references = rev.references || { title: "", url: "", quotes: [] };
      const args = { draftId, kind: "restore", content: rev.content, note: `${revId} 복원`, references, expectRevisionId: d.revision_id };
      if (rev.meta) args.meta = Object.assign({}, rev.meta, { kind: "restore", comment: "이전 버전 복원" });
      return call("drafts.addRevision", args);
    }

    async function setDisplay(draftId, field, on) {
      if (field !== "source" && field !== "quotes") throw new Error("출처·인용 표시 여부를 선택해 주세요.");
      const d = await getDraft(draftId);
      const display = Object.assign({ source: false, quotes: false }, d.display || {});
      display[field] = !!on;
      const args = { draftId, source: !!display.source, quotes: !!display.quotes };
      if (!d.references) args.legacyReferences = core.draftReferences(await call("materials.get", { id: d.material_id }));
      const saved = await call("drafts.setDisplay", args);
      return core.decorateDraft(saved, saved.references ? null : await call("materials.get", { id: saved.material_id }));
    }

    // ---------------------------------------------------------------- 자료 보강 대화
    async function getEnrichment(materialId) {
      await getMaterial(materialId);
      const state = (await call("docs.get", { key: "enrichment:" + materialId })) || M.emptyEnrichment();
      return Object.assign({}, state, { messages: state.messages.slice(-40) });
    }

    function putEnrichment(materialId, state, expectVersion) {
      return call("docs.put", { key: "enrichment:" + materialId, doc: state, expectVersion });
    }

    async function sendEnrichment(materialId, data) {
      const input = M.enrichmentInput(data);
      if (input.message && !((await call("secrets.status")) || {}).gemini) throw new Error("대화하려면 설정에서 Gemini 키를 입력해 주세요.");
      if (enrichBusy.has(materialId)) throw new Error("이 글감의 자료를 처리하고 있습니다. 잠시 후 다시 시도해 주세요.");
      enrichBusy.add(materialId);
      try {
        const m = await getMaterial(materialId);
        let state = (await call("docs.get", { key: "enrichment:" + materialId })) || M.emptyEnrichment();
        if (state.candidates.length >= M.MAX_CANDIDATES) throw new Error("보강 후보가 40개입니다. 불필요한 후보를 삭제한 뒤 추가해 주세요.");
        let { body, url, title, kind } = input;
        let note;
        if (url && !body) {
          const media = await call("fetch.media", { url });
          body = String(media.body || "").trim();
          if (!body || media.status !== "ok") throw new Error((media.note || "본문을 가져오지 못했습니다.") + " 원문 링크를 넣거나 공개된 본문을 직접 붙여 넣어 주세요.");
          if (body.length > 60000) throw new Error("추가 자료는 60,000자까지 지원합니다. 필요한 범위의 본문을 직접 붙여 넣어 주세요.");
          title = title || String(media.title || "").slice(0, 200);
          url = media.source_url || url;
          note = media.note || "웹에서 본문 수집 · 내용의 사실 여부는 별도 확인";
          kind = "source";
        } else {
          note = "사용자가 직접 제공한 내용입니다. 외부 검증을 수행하지 않았습니다.";
        }
        const candidate = body ? M.newCandidate(kind, title, url, body, note, now(), state.candidates) : null;
        const isNew = candidate && !state.candidates.some((r) => r.id === candidate.id);
        if (state.candidates.length + (input.message ? 1 : 0) + (isNew ? 1 : 0) > M.MAX_CANDIDATES) throw new Error("보강 후보는 최대 40개입니다. 불필요한 후보를 삭제해 주세요.");
        const rows = M.contextRows(m, state, candidate);
        if (M.totalChars(m, rows) > M.ENRICH_MAX_CHARS) throw new Error("원자료와 보강 자료의 합계가 120,000자를 넘습니다. 자료를 나눠 주세요. 내용은 잘라 보내지 않았습니다.");
        // 모델을 부르기 전에 자료부터 저장한다 — 응답 실패로 가져온 본문을 잃지 않게.
        const staged = JSON.parse(JSON.stringify(state));
        if (isNew) staged.candidates.push(candidate);
        state = await putEnrichment(materialId, staged, state.version);
        if (!input.message) return Object.assign({}, state, { messages: state.messages.slice(-40), notice: "보강 후보에 담았습니다. 내용을 확인하고 자료에 추가해 주세요." });
        const s = await settings();
        const angle = m.analysis && core.findAngle(m.analysis, m.chosen_angle);
        const prompt = M.enrichmentPrompt(s, m, input, angle ? { title: angle.title } : null, rows, state.messages);
        let res;
        try {
          res = await call("gemini.generate", { prompt, json: false, maxTokens: 2200, temperature: 0.3 });
        } catch (_e) {
          throw new Error("AI 응답을 받지 못했습니다. 가져온 보강 후보는 보존했습니다. 다시 보내 주세요.");
        }
        const answer = String(res.text || "").trim();
        if (!answer || answer.length > 12000) throw new Error("AI 답변 형식을 확인할 수 없습니다. 보강 후보는 보존했습니다.");
        const latest = (await call("docs.get", { key: "enrichment:" + materialId })) || M.emptyEnrichment();
        const latestMaterial = await getMaterial(materialId);
        if (latest.version !== state.version || latestMaterial.updated_at !== m.updated_at) throw new Error("대화 중 자료가 바뀌었습니다. 최신 자료로 다시 질문해 주세요.");
        const at = now();
        const cid = core.sha256Hex(materialId + at + answer).slice(0, 32);
        latest.messages = latest.messages.concat([{ role: "user", text: input.message, at }, { role: "assistant", text: answer, at, candidate_id: cid, model: res.model }]).slice(-100);
        latest.candidates = latest.candidates.concat([{ id: cid, kind: "ai_note", title: input.message.slice(0, 100), body: answer, url: "", note: "AI 해석·제안입니다. 검증된 사실이나 원문 인용으로 취급하지 않습니다.", accepted: false, created_at: at, related_ids: candidate ? [candidate.id] : [] }]);
        const saved = await putEnrichment(materialId, latest, latest.version);
        return Object.assign({}, saved, { messages: saved.messages.slice(-40), notice: "답변을 확인하고 필요한 부분만 반영해 주세요." });
      } finally {
        enrichBusy.delete(materialId);
      }
    }

    async function applyEnrichment(materialId, candidateId, action) {
      if (enrichBusy.has(materialId)) throw new Error("이 글감의 자료를 처리하고 있습니다. 잠시 후 다시 시도해 주세요.");
      enrichBusy.add(materialId);
      try {
        const m = await getMaterial(materialId);
        const state = (await call("docs.get", { key: "enrichment:" + materialId })) || M.emptyEnrichment();
        const out = M.applyCandidate(m, state, candidateId, action);
        await saveMaterial(out.material, m.updated_at);
        const saved = await putEnrichment(materialId, out.state, state.version);
        return Object.assign({}, saved, { messages: saved.messages.slice(-40), notice: action === "add" ? "자료에 추가했습니다. 다음 초안 작성부터 사용합니다." : "반영을 해제하거나 후보를 삭제했습니다." });
      } finally {
        enrichBusy.delete(materialId);
      }
    }

    function enrichDraft(draftId, candidateId) {
      return revise(draftId, "", { enrichmentId: candidateId });
    }

    // ---------------------------------------------------------------- 출처 수집
    async function sourcesView() {
      const s = await settings();
      const last = (await call("docs.get", { key: "collect:last" })) || {};
      const materials = (await call("materials.list")) || [];
      const index = M.knownIndex(materials, {});
      const duplicates = (last.duplicates || []).map((row) => {
        const hit = index["url:" + M.normalizeCollectUrl(row.url || "")];
        return Object.assign({}, row, { material_id: hit ? hit.material_id : null, location: hit ? "글감 목록에 있음" : "수집 기록에만 있음" });
      });
      return { sources: s.sources, last_run: Object.assign({}, last, { duplicates }) };
    }

    async function updateSources(mutate) {
      const s = await settings();
      const list = mutate(s.sources.map((x) => Object.assign({}, x)));
      const ids = new Set();
      const clean = list.map((x) => {
        const v = M.validateSource(x);
        if (ids.has(v.id)) throw new Error(`같은 출처 id 가 있습니다(${v.id})`);
        ids.add(v.id);
        return v;
      });
      await saveSettings({ sources: clean });
      return sourcesView();
    }

    function toggleSource(id, enabled) {
      return updateSources((list) => {
        const hit = list.find((x) => x.id === id);
        if (!hit) throw new Error("출처를 찾지 못했습니다");
        hit.enabled = !!enabled;
        return list;
      });
    }

    function addSource(src) {
      return updateSources((list) => list.concat([Object.assign({ enabled: true, limit: 5 }, src)]));
    }

    function removeSource(id) {
      return updateSources((list) => list.filter((x) => x.id !== id));
    }

    /** 켜 둔 출처에서 새 글감만 모은다. 수집만 하고 AI 분석은 하지 않는다(원본 `지금 가져오기`). */
    async function collectNow(opts) {
      const onProgress = (opts && opts.onProgress) || (() => {});
      const s = await settings();
      const sources = s.sources.filter((x) => x.enabled);
      const at = now();
      const report = { ok: true, at, sources: [], new: [], duplicates: [], errors: [] };
      if (!sources.length) {
        report.ok = false;
        report.message = "켜진 출처가 없습니다. 설정 → 글감 출처에서 켜세요.";
      }
      const materials = (await call("materials.list")) || [];
      const seenDoc = (await call("docs.get", { key: "collect:seen" })) || { entries: {} };
      const index = M.knownIndex(materials, seenDoc.entries);
      for (const source of sources) {
        onProgress(`${source.name}에서 목록을 가져오는 중…`);
        let res;
        try {
          res = await call("sources.fetch", { source });
        } catch (e) {
          res = { items: [], error: e.message || "목록을 가져오지 못했습니다" };
        }
        const items = res.items || [];
        const row = { id: source.id, name: source.name, fetched: items.length, new: 0, duplicates: 0, summary_only: 0, error: res.error || "" };
        if (res.error) {
          report.errors.push({ source: source.id, name: source.name, error: res.error });
          report.sources.push(row);
          continue;
        }
        for (const item of items) {
          if (row.new >= source.limit) break;
          const where = M.duplicateOf(item, index);
          if (where) {
            row.duplicates += 1;
            report.duplicates.push({ source: source.id, title: item.title, url: item.url, seen_in: where.where, material_id: where.material_id });
            continue;
          }
          onProgress(`${source.name} · ${item.title || item.url} 본문을 읽는 중…`);
          let media = null;
          if (item.url) {
            try {
              media = await call("fetch.media", { url: item.url });
            } catch (e) {
              media = { status: "fetch_failed", note: e.message || "본문을 가져오지 못했습니다." };
            }
          }
          const material = M.collectedMaterial(source, item, media, at);
          const gate = core.preFilter(material, { bannedPhrases: s.bannedPhrases, requireEvidence: s.requireEvidence, existing: [] });
          material.content_hash = gate.contentHash;
          material.gate = { verdict: "UNJUDGED", reason: "수집 + 1차 코드 검사까지만 마쳤습니다(미판정). 글감을 열어 ‘수집 자료 분석’을 누르세요.", proceed: true, details: { lint: { evidence: gate.lint.evidenceStrength, hype: gate.lint.hypeHits, cliche: gate.lint.clicheHits }, code_gate: gate.reason } };
          const saved = await saveMaterial(material);
          row.new += 1;
          if (material.collect.summary_only) row.summary_only += 1;
          report.new.push({ material_id: saved.id, title: saved.title, url: saved.url, source: source.id, summary_only: material.collect.summary_only });
          const label = { where: "이번 수집", material_id: saved.id };
          index["url:" + M.normalizeCollectUrl(item.url || "")] = label;
          if (saved.url) index["url:" + M.normalizeCollectUrl(saved.url)] = label;
          index["title:" + M.normalizeTitle(item.title || "")] = label;
          seenDoc.entries["url:" + M.normalizeCollectUrl(item.url || "")] = { title: saved.title, source: source.id, at };
        }
        report.sources.push(row);
      }
      report.summary = {
        sources: report.sources.length,
        fetched: report.sources.reduce((a, r) => a + r.fetched, 0),
        new: report.new.length,
        summary_only: report.new.filter((n) => n.summary_only).length,
        duplicates: report.duplicates.length,
        errors: report.errors.length,
      };
      report.message = M.collectSummaryMessage(report);
      await call("docs.put", { key: "collect:seen", doc: seenDoc });
      await call("docs.put", { key: "collect:last", doc: report });
      return report;
    }

    // ---------------------------------------------------------------- 발행
    async function publicationState(draft) {
      const s = await settings();
      const fingerprint = core.publicationFingerprint(draft, s);
      const pub = draft.publication;
      return { fingerprint, published: !!(pub && pub.fingerprint === fingerprint), changedSincePublish: !!(pub && pub.fingerprint !== fingerprint) };
    }

    async function publish(draftId, opts) {
      const s = await settings();
      const repo = core.normalizeRepo(s.repo);
      const d = await decoratedDraft(draftId);
      const payload = core.buildPublishPayload(d, d.composed_content, s, today());
      const pat = String((opts && opts.pat) || "").trim();
      const indexText = await call("github.index", { repo, branch: s.branch, pat });
      let remote = [];
      try {
        remote = String(indexText || "").trim() ? JSON.parse(indexText) : [];
      } catch (_e) {
        remote = [];
      }
      const material = d.material_id ? await call("materials.get", { id: d.material_id }) : null;
      // 원장 검색·유사도 게이트용(원본 index_publication). 공개 index.json 항목(entry)에는 넣지 않는다.
      const ledger = {
        summary: S.publicationSummary(d.content),
        tags: material ? S.deriveTags(`${material.title || ""}\n${Array.from(String(material.body || "")).slice(0, 8000).join("")}`) : [],
        source_url: (material && material.url) || "",
        revision_id: d.revision_id || "",
      };
      return call("github.publish", {
        draftId,
        ledger,
        fingerprint: core.publicationFingerprint(d, s),
        repo,
        branch: s.branch,
        entry: payload.entry,
        files: core.publishFiles(payload, remote),
        pat,
        remember: !!(opts && opts.remember),
      });
    }

    return {
      settings, saveSettings, rubricAction, addMaterial,
      startAnalysis, analyze, replaceSource, forceAdopt, cancelAnalysis, jobFor, getRun,
      decide, createDraft, revise, restore, setDisplay, decoratedDraft,
      getEnrichment, sendEnrichment, applyEnrichment, enrichDraft,
      sourcesView, toggleSource, addSource, removeSource, collectNow,
      publicationState, publish,
    };
  }

  return { createWorkflow, NeedsPasteError };
});
