// 전체 원문 분석 작업·스타일 검토·자료 보강·출처 수집·붙여넣기 폴백 — 가짜 브리지로 흐름 전체를 검사한다.
const test = require("node:test");
const assert = require("node:assert/strict");
const { ARTICLE, DRAFT_TEXT, REVISED_TEXT, fakeNative, lastJson, core } = require("./helpers.js");
const { createWorkflow, NeedsPasteError } = require("../../main/assets/web/workflow.js");

function setup(overrides, opts) {
  const native = fakeNative(overrides, opts);
  const wf = createWorkflow({ call: native.call, core });
  return { native, wf };
}

async function pasted(wf, body, title) {
  return (await wf.addMaterial({ text: body || ARTICLE, title: title || "" })).material;
}

// ---------------------------------------------------------------- 전체 원문 분석
test("a long source is read chunk by chunk with progress and a full coverage trace", async () => {
  const { native, wf } = setup();
  const body = Array.from({ length: 600 }, (_, i) => `문단 ${i}: ${ARTICLE}`).join("\n").slice(0, 50000);
  assert.equal(body.length, 50000);
  const m = await pasted(wf, body);
  const progress = [];
  const started = await wf.startAnalysis(m.id, { onProgress: (j) => progress.push(j.progress) });
  assert.equal(started.job.total, 9);
  const saved = await started.promise;
  const reads = native.gemini.log.filter((l) => l.kind === "read");
  assert.deepEqual(reads.map((r) => lastJson(r.args.prompt).chunks.map((c) => c.chunk_id)), [[0, 1, 2, 3], [4, 5, 6, 7], [8]]);
  assert.ok(progress.includes("원문 9/9구간 확인 · 전체 요약과 글쓰기 제안 준비 중"));
  assert.equal(progress.at(-1), "분석 완료");
  assert.equal(saved.material_brief.part_notes.length, 9);
  const run = await wf.getRun(saved.analysis_run_id);
  assert.deepEqual(run.trace.chunks_read, [0, 1, 2, 3, 4, 5, 6, 7, 8]);
  assert.equal(run.trace.read_chars, 50000);
  assert.equal(run.input.source_sha256, core.sha256Hex(body));
  assert.deepEqual(run.trace.tool_calls.filter((t) => t.tool === "read_source_chunks").flatMap((t) => t.received_chunk_ids), [0, 1, 2, 3, 4, 5, 6, 7, 8]);
  assert.equal(wf.jobFor(m.id).status, "completed");
});

test("a source over 120,000 characters is refused before any model call", async () => {
  const { native, wf } = setup();
  const m = await native.call("materials.save", { material: { title: "big", body: "가".repeat(120001), status: "new", decisions: [] } });
  await assert.rejects(wf.startAnalysis(m.id), /120,000자/);
  assert.equal(native.gemini.log.length, 0);
});

test("a chunk the model skips twice fails the run without saving", async () => {
  const { native, wf } = setup({}, { gemini: { read: () => ({ model: "m", text: '{"parts":[]}' }) } });
  const m = await pasted(wf);
  await assert.rejects(wf.analyze(m.id), /모든 원문 구간의 요약/);
  assert.equal(native.gemini.log.filter((l) => l.kind === "read").length, 2);
  assert.equal(native.db.materials[0].status, "new");
});

test("cancelling stops after the in-flight response and stores nothing", async () => {
  let wfRef = null;
  const { native, wf } = setup({}, {
    gemini: {
      read: (a) => {
        wfRef.cancelAnalysis(wfRef.jobFor(native.db.materials[0].id).job_id);
        return { model: "m", text: JSON.stringify({ parts: lastJson(a.prompt).chunks.map((c) => ({ chunk_id: c.chunk_id, summary: "s" })) }) };
      },
    },
  });
  wfRef = wf;
  const m = await pasted(wf);
  await assert.rejects(wf.analyze(m.id), /분석을 취소했습니다/);
  assert.equal(native.gemini.log.filter((l) => l.kind === "synthesis").length, 0);
  assert.equal(native.db.materials[0].analysis, undefined);
  const run = Object.values(native.db.docs).find((d) => d.run_id);
  assert.equal(run.status, "cancelled");
  assert.equal(run.trace.outcome, "cancelled");
  assert.equal(wf.jobFor(m.id).status, "cancelled");
  assert.throws(() => wf.cancelAnalysis(run.run_id), /이미 끝난 분석/);
});

test("settings changed during analysis discard the result", async () => {
  const { native, wf } = setup({}, {
    gemini: {
      synthesis: (a, log) => {
        native.db.settings = Object.assign({}, native.db.settings, { tone: "바뀐 톤" });
        return require("./helpers.js").fakeGemini().handler(a, log);
      },
    },
  });
  const m = await pasted(wf);
  await assert.rejects(wf.analyze(m.id), /분석 중 설정이나 글감 상태가 바뀌었습니다/);
  assert.equal(native.db.materials[0].analysis, undefined);
});

test("a held material is not sent to the model and the guard run is recorded", async () => {
  const { native, wf } = setup();
  const m = await pasted(wf);
  await wf.decide(m.id, "hold", "나중에");
  const started = await wf.startAnalysis(m.id);
  const result = await started.promise;
  assert.equal(result.blocked, true);
  assert.match(result.message, /보류한 자료입니다/);
  assert.equal(native.gemini.log.length, 0);
  const run = Object.values(native.db.docs).find((d) => d.run_id);
  assert.equal(run.status, "skipped");
  assert.equal(run.trace.engine, "code_guard");
  assert.equal(run.trace.model_called, false);
});

test("analysis needs a stored key and refuses a second concurrent run", async () => {
  const { native, wf } = setup();
  const m = await pasted(wf);
  native.db.secrets.gemini = false;
  await assert.rejects(wf.startAnalysis(m.id), /Gemini 키를 입력/);
  native.db.secrets.gemini = true;
  const first = await wf.startAnalysis(m.id);
  await assert.rejects(wf.startAnalysis(m.id), /자료 분석이 진행 중입니다/);
  await first.promise;
});

test("an adopted material cannot be reanalysed until the adoption is undone", async () => {
  const { native, wf } = setup();
  const m = await pasted(wf);
  await wf.analyze(m.id);
  await wf.createDraft(m.id, { angleId: 1 });
  await assert.rejects(wf.startAnalysis(m.id), /채택한 자료입니다/);
  assert.equal((await wf.decide(m.id, "restore")).status, "analyzed");
  void native;
});

test("an angle rejected twice disappears from the model's allowed directions", async () => {
  const { native, wf } = setup();
  const a = await pasted(wf, ARTICLE + " 가");
  const b = await pasted(wf, ARTICLE + " 나");
  await wf.decide(a.id, "hold", "", "field_case");
  await wf.decide(b.id, "hold", "", "field_case");
  const c = await pasted(wf, ARTICLE + " 다");
  const saved = await wf.analyze(c.id);
  const ctx = lastJson(native.gemini.log.find((l) => l.kind === "synthesis").args.prompt).editorial_context;
  assert.ok(!ctx.allowed_angles.includes("field_case"));
  assert.ok(ctx.rejected_angles.field_case);
  assert.notEqual(saved.analysis.angles[0].key, "field_case");
  await wf.createDraft(c.id, { angleId: 1 });
  assert.match(native.gemini.log.find((l) => l.kind === "draft").args.prompt, /\[학습된 편집 지침\]\n영구 제외 각도/);
});

test("a hold recommendation keeps summary and materials visible", async () => {
  const { native, wf } = setup({}, {
    gemini: {
      synthesis: (a, log) => {
        const res = require("./helpers.js").fakeGemini().handler(a, log);
        const brief = JSON.parse(res.text);
        Object.assign(brief, { recommendation: "hold", suggestions: [], reason: "기준 미달" });
        return { model: "m", text: JSON.stringify(brief) };
      },
    },
  });
  const m = await pasted(wf);
  const saved = await wf.analyze(m.id);
  assert.equal(saved.status, "silent");
  assert.equal(saved.analysis.decision, "SILENT_CONSTITUTION");
  assert.ok(saved.material_brief.materials.length >= 1);
  assert.ok(saved.analysis.facts.length >= 1);
  void native;
});

// ---------------------------------------------------------------- 평가 기준·스타일 검토
test("checked writing styles are written into the prompt and reviewed separately", async () => {
  const { native, wf } = setup();
  await wf.rubricAction({ action: "toggle_use", id: "fun_humor", track: "write" });
  await wf.rubricAction({ action: "override", id: "cr_1_core_message", prompt: "첫 문장에 숫자" });
  const m = await pasted(wf);
  await wf.analyze(m.id);
  const draft = await wf.createDraft(m.id, { angleId: 1 });
  const prompt = native.gemini.log.find((l) => l.kind === "draft").args.prompt;
  assert.match(prompt, /\[이번 글에 구현할 스타일 — 체크된 작성 항목\]\n/);
  assert.match(prompt, /유머 감각: 주제에 맞는 재치/);
  assert.match(prompt, /항목 프롬프트\(사용자 지정\): 첫 문장에 숫자/);
  const review = native.gemini.log.find((l) => l.kind === "styleReview");
  assert.equal(review.args.json, true);
  assert.deepEqual(Object.keys(lastJson(review.args.prompt).criteria), ["fun_humor"]);
  assert.equal(draft.rubric.fun_scores.fun_humor.status, "applied");
  assert.equal(draft.revisions[0].meta.score.fun_scores.fun_humor.status, "applied");
  assert.equal(native.gemini.log.filter((l) => l.kind === "styleRepair").length, 0);
});

test("a weak style triggers exactly one repair that is kept only if more styles pass", async () => {
  let reviews = 0;
  const { native, wf } = setup({}, {
    gemini: {
      styleReview: (a) => {
        reviews += 1;
        const { draft } = lastJson(a.prompt);
        const first = draft.split("\n")[0];
        const status = reviews === 1 ? "needs_work" : "applied";
        return { model: "m", text: JSON.stringify({ items: { fun_drip_punchline: { status, evidence: [first], reason: status === "applied" ? "반전" : "약함" } } }) };
      },
    },
  });
  await wf.rubricAction({ action: "toggle_use", id: "fun_drip_punchline", track: "write" });
  const m = await pasted(wf);
  await wf.analyze(m.id);
  const draft = await wf.createDraft(m.id, { angleId: 1 });
  assert.equal(native.gemini.log.filter((l) => l.kind === "styleRepair").length, 1);
  assert.equal(draft.content, REVISED_TEXT);
  assert.equal(draft.rubric.style_review.repair_used, true);
  assert.equal(draft.rubric.fun_scores.fun_drip_punchline.status, "applied");
});

test("a repair that does not help is discarded and the original draft kept", async () => {
  const { wf } = setup({}, {
    gemini: { styleReview: () => ({ model: "m", text: JSON.stringify({ items: { fun_humor: { status: "needs_work", evidence: [], reason: "없음" } } }) }) },
  });
  await wf.rubricAction({ action: "toggle_use", id: "fun_humor", track: "write" });
  const m = await pasted(wf);
  await wf.analyze(m.id);
  const draft = await wf.createDraft(m.id, { angleId: 1 });
  assert.equal(draft.content, DRAFT_TEXT);
  assert.equal(draft.rubric.style_review.repair_attempted, true);
  assert.equal(draft.rubric.style_review.repair_used, false);
});

test("a revision based on an outdated version is refused", async () => {
  const { native, wf } = setup();
  const m = await pasted(wf);
  await wf.analyze(m.id);
  const draft = await wf.createDraft(m.id, { angleId: 1 });
  // 다시 쓰는 도중 다른 버전이 생긴 상황을 만든다.
  native.db.drafts[0].revisions.push({ rev_id: "R-other", kind: "revise", content: "다른 곳에서 쓴 버전", note: "", references: null });
  await assert.rejects(wf.revise(draft.draft_id, "짧게"), /작성 중 초안이나 원자료가 바뀌었습니다/);
});

test("rewriting without an instruction uses the full draft prompt and current settings", async () => {
  const { native, wf } = setup();
  const m = await pasted(wf);
  await wf.analyze(m.id);
  const draft = await wf.createDraft(m.id, { angleId: 1 });
  const out = await wf.revise(draft.draft_id, "");
  assert.equal(native.gemini.log.filter((l) => l.kind === "draft").length, 2);
  assert.match(out.response_comment, /^현재 작성 설정으로 새로 썼습니다\./);
});

// ---------------------------------------------------------------- 자료 보강
test("sending only a body stages a candidate without calling the model", async () => {
  const { native, wf } = setup();
  const m = await pasted(wf);
  const out = await wf.sendEnrichment(m.id, { body: "창고 야간조에서 3개월 일했다", kind: "experience" });
  assert.equal(out.candidates.length, 1);
  assert.equal(out.candidates[0].kind, "experience");
  assert.equal(out.candidates[0].accepted, false);
  assert.match(out.notice, /보강 후보에 담았습니다/);
  assert.equal(native.gemini.log.length, 0);
  const again = await wf.sendEnrichment(m.id, { body: "창고 야간조에서 3개월 일했다", kind: "experience" });
  assert.equal(again.candidates.length, 1, "같은 자료는 다시 담지 않는다");
});

test("a question gets an AI note candidate linked to the material sent with it", async () => {
  const { native, wf } = setup();
  const m = await pasted(wf);
  const out = await wf.sendEnrichment(m.id, { message: "부족한 근거는?", body: "다른 센터 자료: 5곳 중 1곳", direction: "현장 비교" });
  assert.deepEqual(out.messages.map((x) => x.role), ["user", "assistant"]);
  const note = out.candidates.find((c) => c.kind === "ai_note");
  assert.match(note.note, /AI 해석·제안입니다/);
  assert.deepEqual(note.related_ids, [out.candidates.find((c) => c.kind === "excerpt").id]);
  const prompt = native.gemini.log.find((l) => l.kind === "enrich").args.prompt;
  assert.match(prompt, /인터넷 검색 도구는 없다/);
  assert.match(prompt, /선택 방향: 현장 비교/);
  assert.match(prompt, /\[보강 자료 — 원자료와 구분\]/);
  assert.ok(prompt.includes(ARTICLE));
});

test("a failed AI reply keeps the staged candidate", async () => {
  const { native, wf } = setup({}, { gemini: { enrich: () => { throw new Error("HTTP 503"); } } });
  const m = await pasted(wf);
  await assert.rejects(wf.sendEnrichment(m.id, { message: "질문", body: "보탤 본문" }), /가져온 보강 후보는 보존했습니다/);
  assert.equal(native.db.docs["enrichment:" + m.id].candidates.length, 1);
});

test("a conversation that changed meanwhile is not overwritten", async () => {
  const { native, wf } = setup();
  const m = await pasted(wf);
  const orig = native.call;
  const wrapped = async (method, args) => {
    const out = await orig(method, args);
    if (method === "gemini.generate" && args.prompt.startsWith("당신은 현재 글감만")) {
      await orig("docs.put", { key: "enrichment:" + m.id, doc: { messages: [], candidates: [], version: 0 } });
    }
    return out;
  };
  const wf2 = createWorkflow({ call: wrapped, core });
  await assert.rejects(wf2.sendEnrichment(m.id, { message: "질문" }), /대화 중 자료가 바뀌었습니다/);
  assert.equal(native.db.docs["enrichment:" + m.id].messages.length, 0);
});

test("enrichment URLs are fetched through the guarded media fetcher", async () => {
  const { native, wf } = setup({
    "fetch.media": ({ url }) => (url.includes("blocked") ? { status: "fetch_blocked", note: "로그인 벽 또는 차단입니다." } : { status: "ok", body: "추가 원문", title: "추가", source_url: url, note: "" }),
  });
  const m = await pasted(wf);
  const out = await wf.sendEnrichment(m.id, { url: "https://more.example/a" });
  assert.equal(out.candidates[0].kind, "source");
  assert.equal(out.candidates[0].url, "https://more.example/a");
  await assert.rejects(wf.sendEnrichment(m.id, { url: "https://blocked.example/" }), /로그인 벽 또는 차단입니다\. 원문 링크를 넣거나/);
  void native;
});

test("accepted supplements feed later drafts and can be removed again", async () => {
  const { native, wf } = setup();
  const m = await pasted(wf);
  await wf.analyze(m.id);
  const staged = await wf.sendEnrichment(m.id, { url: "https://more.example/a" });
  const cid = staged.candidates[0].id;
  const added = await wf.applyEnrichment(m.id, cid, "add");
  assert.equal(added.candidates[0].accepted, true);
  assert.equal(native.db.materials[0].supplements.length, 1);
  await wf.createDraft(m.id, { angleId: 1 });
  const prompt = native.gemini.log.find((l) => l.kind === "draft").args.prompt;
  assert.match(prompt, /자료 ID: [0-9a-f]+ \| 구분: 추가 출처/);
  const refs = native.calls.find((c) => c.method === "drafts.create").args.references;
  assert.deepEqual(refs.sources, [{ title: "원문 제목", url: "https://more.example/a" }]);
  await wf.decide(m.id, "restore");
  const removed = await wf.applyEnrichment(m.id, cid, "remove");
  assert.equal(removed.candidates[0].accepted, false);
  assert.equal(native.db.materials[0].supplements.length, 0);
});

test("applying a candidate to a draft writes a new version with the fixed instruction", async () => {
  const { native, wf } = setup();
  const m = await pasted(wf);
  await wf.analyze(m.id);
  const draft = await wf.createDraft(m.id, { angleId: 1 });
  const out = await wf.sendEnrichment(m.id, { message: "보탤 점?", body: "추가 증언" });
  const note = out.candidates.find((c) => c.kind === "ai_note");
  const saved = await wf.enrichDraft(draft.draft_id, note.id);
  assert.deepEqual(saved.revisions.map((r) => r.kind), ["draft", "enrich"]);
  const prompt = native.gemini.log.filter((l) => l.kind === "revise").at(-1).args.prompt;
  assert.match(prompt, /선택한 보강 자료와 제안을 검토하여 관련 부분만 초안에 반영해 주세요/);
  assert.match(prompt, /구분: AI 제안 · 사실 검증 전/);
  assert.match(prompt, /구분: 사용자 제공 본문/, "관련 자료도 함께 넣는다");
  assert.equal(native.db.materials[0].supplements, undefined, "초안 반영은 글감의 반영 자료를 바꾸지 않는다");
});

test("enrichment caps candidates at 40", async () => {
  const { native, wf } = setup();
  const m = await pasted(wf);
  native.db.docs["enrichment:" + m.id] = { messages: [], version: 1, candidates: Array.from({ length: 40 }, (_, i) => ({ id: "c" + i, kind: "excerpt", body: "x" })) };
  await assert.rejects(wf.sendEnrichment(m.id, { body: "새 자료" }), /40개/);
});

// ---------------------------------------------------------------- 수집·붙여넣기 폴백
test("collect now stores new items, marks duplicates and remembers what it saw", async () => {
  const items = [
    { id: "1", title: "새 글 하나", url: "https://news.hada.io/topic?id=1", summary: "요약1" },
    { id: "2", title: "이미 있는 글", url: "https://dup.example/a/", summary: "" },
    { id: "3", title: "막힌 글", url: "https://blocked.example/b", summary: "피드 요약3" },
  ];
  const { native, wf } = setup({
    "sources.fetch": ({ source }) => ({ items: source.id === "geeknews" ? items : [], error: "" }),
    "fetch.media": ({ url }) =>
      url.includes("blocked")
        ? { status: "fetch_blocked", note: "로그인 벽 또는 차단입니다." }
        : { status: "ok", title: "원문", body: ARTICLE, source_url: "https://orig.example/1", topic_url: url, original_url: "https://orig.example/1", method: "geeknews_original" },
  });
  await native.call("materials.save", { material: { title: "기존", url: "https://dup.example/a", body: "b", decisions: [] } });
  const report = await wf.collectNow();
  assert.equal(report.message, "신규 2건 (요약만 1건) · 중복 1건 · 오류 0건");
  assert.equal(report.duplicates[0].seen_in, "글감 목록에 있음");
  const collected = native.db.materials.filter((m) => m.origin === "collected");
  assert.equal(collected.length, 2);
  assert.equal(collected[0].url, "https://orig.example/1");
  assert.equal(collected[0].topic_url, "https://news.hada.io/topic?id=1");
  assert.equal(collected[0].status, "new");
  assert.equal(collected[0].gate.verdict, "UNJUDGED");
  assert.equal(collected[1].collect.summary_only, true);
  assert.equal(native.gemini.log.length, 0, "수집만으로 AI 분석을 실행하지 않는다");
  const second = await wf.collectNow();
  assert.equal(second.summary.new, 0);
  assert.equal(second.summary.duplicates, 3);
  const view = await wf.sourcesView();
  assert.equal(view.last_run.summary.duplicates, 3);
});

test("collect reports feed errors per source and needs an enabled source", async () => {
  const { wf } = setup({ "sources.fetch": () => ({ items: [], error: "피드를 가져오지 못했습니다(HTTP 500)." }) });
  const report = await wf.collectNow();
  assert.equal(report.summary.errors, 1);
  await wf.toggleSource("geeknews", false);
  const none = await wf.collectNow();
  assert.equal(none.ok, false);
  assert.match(none.message, /켜진 출처가 없습니다/);
});

test("sources can be toggled, added and removed with validation", async () => {
  const { wf } = setup();
  let view = await wf.addSource({ id: "my-blog", name: "내 블로그", type: "rss", url: "https://blog.example/feed" });
  assert.ok(view.sources.find((s) => s.id === "my-blog").enabled);
  await assert.rejects(wf.addSource({ id: "my-blog", type: "rss", url: "https://x.example" }), /같은 출처 id/);
  await assert.rejects(wf.addSource({ id: "x", type: "rss", url: "http://insecure.example" }), /https/);
  view = await wf.toggleSource("aitimes", true);
  assert.ok(view.sources.find((s) => s.id === "aitimes").enabled);
  view = await wf.removeSource("my-blog");
  assert.ok(!view.sources.some((s) => s.id === "my-blog"));
});

test("a YouTube page without captions asks for pasted text with the diagnosis", async () => {
  const { native, wf } = setup({
    "fetch.media": () => ({ status: "no_captions", media: "youtube", title: "영상", note: "자막을 받지 못했습니다 — 유튜브 페이지 O · 자막 트랙 X(자막 트랙 0개). 본문을 붙여 넣어 주세요.", diagnostics: [{ step: "page", ok: true }] }),
  });
  await assert.rejects(wf.addMaterial({ url: "https://youtu.be/abcdefghijk" }), (e) => e instanceof NeedsPasteError && /자막 트랙/.test(e.message) && e.info.title === "영상");
  assert.equal(native.db.materials.length, 0);
});

test("a GeekNews topic is stored with the followed original and its topic link", async () => {
  const { native, wf } = setup({
    "fetch.media": () => ({ status: "ok", media: "web", title: "Original", body: ARTICLE, source_url: "https://orig.example/a", topic_url: "https://news.hada.io/topic?id=9", original_url: "https://orig.example/a", method: "geeknews_original", note: "" }),
  });
  const { material } = await wf.addMaterial({ url: "https://news.hada.io/topic?id=9" });
  assert.equal(material.url, "https://orig.example/a");
  assert.equal(material.topic_url, "https://news.hada.io/topic?id=9");
  const again = await wf.addMaterial({ url: "https://news.hada.io/topic?id=9" });
  assert.equal(again.duplicate.id, material.id, "토픽 주소로 다시 넣어도 중복으로 본다");
  void native;
});

test("a material too similar to an already-published post is blocked before any model call", async () => {
  const { native, wf } = setup();
  native.db.publications = [{
    slug: "2026-12-10-night-sort", draft_id: "D-old", title: "쿠팡 물류센터 야간 분류 자동화",
    summary: "쿠팡 물류센터 야간 분류 자동화 사례를 정리했다.",
    tags: [], published_at: "2026-12-10T09:00:00+09:00", target: "o/r:main:docs/posts/2026-12-10-night-sort.md",
  }];
  const m = await pasted(wf, ARTICLE, "쿠팡 물류센터 야간 분류 자동화 사례");
  const result = await (await wf.startAnalysis(m.id)).promise;
  assert.equal(result.blocked, true);
  assert.equal(result.detail, "SILENT_DUPLICATE");
  assert.match(result.message, /^기발행 2026-12-10-night-sort '쿠팡 물류센터 야간 분류 자동화'와 논점 중복\(문장 유사도 0\.\d\d\(제목 /);
  assert.equal(result.existing_id, m.id, "막힌 글감을 그대로 보여 준다(다른 글감으로 이동하지 않음)");
  assert.equal(native.gemini.log.length, 0);
  const run = Object.values(native.db.docs).find((d) => d.run_id);
  assert.equal(run.trace.engine, "code_guard");
  assert.equal(run.trace.similarity.matched, "2026-12-10-night-sort");
  assert.equal(run.trace.similarity.by, "ngram");
});

test("an unrelated published post does not block analysis", async () => {
  const { native, wf } = setup();
  native.db.publications = [{ slug: "2026-12-01-coffee", title: "커피 원두 고르는 법", summary: "로스팅 날짜와 산지를 본다.", tags: [], published_at: "2026-12-01" }];
  const m = await pasted(wf);
  const saved = await (await wf.startAnalysis(m.id)).promise;
  assert.ok(!saved.blocked);
  assert.ok(native.gemini.log.length > 0);
});
