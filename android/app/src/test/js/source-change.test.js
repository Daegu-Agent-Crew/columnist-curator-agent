// 원문 교체 → 이전 채택 무효화(material_routes.py replace_source·invalidate)와
// 침묵 글감 직접 고르기(app.py derive_forced_pack·force_adopt) — 가짜 브리지로 흐름 전체를 검사한다.
const test = require("node:test");
const assert = require("node:assert/strict");
const { ARTICLE, fakeNative, fakeGemini, lastJson, core } = require("./helpers.js");
const M = require("../../main/assets/web/materials.js");
const desk = require("../../main/assets/web/desk.js");
const { createWorkflow } = require("../../main/assets/web/workflow.js");

const NEW_BODY = "2025년 1월 같은 물류센터 37곳 중 20곳이 주간 분류까지 자동화했다. 노조 대표 이영희 씨는 \"야간 인력이 30% 줄었다\"고 말했다.";

function setup(opts) {
  const native = fakeNative({}, opts);
  const wf = createWorkflow({ call: native.call, core });
  return { native, wf };
}

async function adoptedWithDraft(native, wf) {
  const m = (await wf.addMaterial({ text: ARTICLE })).material;
  await wf.analyze(m.id);
  const draft = await wf.createDraft(m.id, { angleId: 1 });
  return { material: native.db.materials[0], draft };
}

const holdSynthesis = (a) => {
  const { editorial_context: ctx, candidate_materials: cands } = lastJson(a.prompt);
  return {
    model: "m-syn",
    text: JSON.stringify({
      title: "주간 분류 자동화", source_kind: "뉴스·보고서", summary: "주간 분류도 자동화했다는 보도다.",
      materials: cands.slice(0, 1).map((c) => ({ title: c.title, kind: c.kind, content: c.content, source_quote: c.source_quote, chunk_id: c.chunk_id, caveat: "" })),
      suggestions: [],
      criteria: ctx.selection_criteria_ids.map((id) => ({ criterion_id: id, result: "needs_work", reason: "미달" })),
      recommendation: "hold", reason: "근거가 한 회사뿐이다", duplicate_of: [], limitations: [],
    }),
  };
};

// ---------------------------------------------------------------- 순수 규칙
test("deriveForcedPack matches mini_app derive_forced_pack output", () => {
  const body = "짧다. 2024년 3월 쿠팡 물류센터 37곳 중 12곳이 야간 분류를 자동화했다.   현장 관리자 김민수 씨는 \"오분류가 절반으로 줄었다\"고 말했다! " + "가".repeat(130) + "。 끝";
  // 기대값은 mini_app/app.py derive_forced_pack 을 그대로 실행해 얻었다(모르는 각도 키는 core_claim, 제목은 키 그대로).
  assert.deepEqual(M.deriveForcedPack({ title: "제목", body }, { angleStyles: ["field_case", "made_up"] }), {
    angles: [
      { id: 1, key: "field_case", title: "실명·시기로 확인되는 현장 사례", gist: "2024년 3월 쿠팡 물류센터 37곳 중 12곳이 야간 분류를 자동화했다.", derived: true },
      { id: 2, key: "core_claim", title: "made_up", gist: "현장 관리자 김민수 씨는 \"오분류가 절반으로 줄었다\"고 말했다!", derived: true },
      { id: 3, key: "decision_rule", title: "판단 기준을 어디에 둘 것인가", gist: "가".repeat(108) + "…", derived: true },
    ],
    questions: M.FORCED_DEFAULT_QUESTIONS,
  });
  const empty = M.deriveForcedPack({ title: "T", body: "" }, { angleStyles: [] });
  assert.deepEqual(empty.angles.map((a) => [a.key, a.gist]), [["measurement_gap", "T"], ["field_case", "T"], ["decision_rule", "T"]]);
  assert.equal(M.FORCED_DEFAULT_QUESTIONS.length, 3);
});

test("an invalidation drops earlier adopt/force decisions and stays pending until a new decision", () => {
  const base = { analysis: { decision: "ADOPT" } };
  const adopt = { action: "adopt", angle: 1, angle_key: "field_case", at: "1" };
  const inval = { action: "invalidate", at: "2" };
  assert.equal(M.statusFromDecisions(Object.assign({}, base, { decisions: [adopt] })), "drafted");
  assert.equal(M.statusFromDecisions(Object.assign({}, base, { decisions: [adopt, inval] })), "invalidated");
  // 무효화 뒤 '되돌리기'가 이전 채택을 되살리지 않는다.
  assert.equal(M.statusFromDecisions(Object.assign({}, base, { decisions: [adopt, inval, { action: "restore" }] })), "invalidated");
  assert.equal(M.statusFromDecisions(Object.assign({}, base, { decisions: [adopt, inval, { action: "adopt", angle: 2, at: "3" }] })), "drafted");
  const forcedThenUndone = [inval, { action: "force", pack: { angles: [], questions: [] }, at: "3" }, { action: "restore" }];
  assert.equal(M.statusFromDecisions({ analysis: { decision: "SILENT_CONSTITUTION" }, decisions: forcedThenUndone }), "invalidated");
  assert.deepEqual(M.computeSnapshot([Object.assign({ id: "A" }, base, { decisions: [adopt, inval] })]).approvals, {});
});

test("the desk shows '원문 바뀜 · 다시 확인' and the invalidated filter counts it", () => {
  const st = desk.statusOf({ status: "invalidated" });
  assert.equal(st.ko, "원문 바뀜 · 다시 확인");
  assert.equal(st.key, "invalidated");
  assert.equal(desk.filterCounts([{ status: "invalidated" }, { status: "new" }]).invalidated, 1);
});

// ---------------------------------------------------------------- 원문 교체
test("replacing the source requires explicit confirmation and calls no model without it", async () => {
  const { native, wf } = setup();
  const { material } = await adoptedWithDraft(native, wf);
  const before = native.gemini.log.length;
  await assert.rejects(wf.replaceSource(material.id, NEW_BODY, {}), /확인/);
  await assert.rejects(wf.replaceSource(material.id, material.body, { confirm: true }), /같습니다/);
  await assert.rejects(wf.replaceSource(material.id, "가".repeat(120001), { confirm: true }), /120,000자/);
  assert.equal(native.gemini.log.length, before);
  assert.deepEqual(native.db.materials[0], material);
});

test("a successful replacement swaps the source, invalidates the approval and leaves drafts untouched", async () => {
  const { native, wf } = setup();
  const { material, draft } = await adoptedWithDraft(native, wf);
  const draftBefore = JSON.parse(JSON.stringify(native.db.drafts[0]));
  assert.equal(material.status, "drafted");
  const started = await wf.replaceSource(material.id, NEW_BODY, { confirm: true });
  const saved = await started.promise;
  assert.equal(saved.body, NEW_BODY);
  assert.equal(saved.status, "invalidated");
  assert.equal(saved.chosen_angle, null);
  assert.ok(saved.analysis && saved.analysis.angles.length);
  const inval = saved.decisions[saved.decisions.length - 1];
  assert.equal(inval.action, "invalidate");
  assert.deepEqual(inval.diff, [`원문 ${ARTICLE.length}자 → ${NEW_BODY.length}자`]);
  assert.equal(inval.previous_source_sha256, core.sha256Hex(ARTICLE));
  assert.deepEqual(inval.drafts_before, [draft.draft_id]);
  assert.deepEqual(M.computeSnapshot(native.db.materials).approvals, {});
  assert.deepEqual(native.db.drafts[0], draftBefore, "기존 초안은 그대로");
  assert.equal(M.draftFromPreviousSource(saved, draft.draft_id), true);
  const callsBeforeOldRevise = native.gemini.log.length;
  await assert.rejects(wf.revise(draft.draft_id, "다시 써 줘"), /교체 전 원문/);
  assert.equal(native.gemini.log.length, callsBeforeOldRevise, "오래된 초안에 새 원문을 섞어 모델을 부르지 않는다");
  // 다시 고르기(초안 쓰기) 전까지 다시 확인 상태가 유지되고, 고르면 풀린다.
  const next = await wf.createDraft(saved.id, { angleId: 1 });
  assert.equal(native.db.materials[0].status, "drafted");
  assert.equal(M.draftFromPreviousSource(native.db.materials[0], next.draft_id), false);
  const run = native.db.docs["run:" + saved.analysis_run_id];
  assert.equal(run.status, "completed");
  assert.equal(run.trace.replace_source, true);
});

test("a failed replacement analysis keeps the old source and approvals", async () => {
  const { native, wf } = setup({ gemini: { read: () => ({ model: "m", text: '{"parts":[]}' }) } });
  const m = await native.call("materials.save", {
    material: { title: "t", body: ARTICLE, status: "drafted", analysis: { decision: "ADOPT", reason: "r", angles: [{ id: 1, key: "field_case", title: "t", gist: "g" }], facts: [], claims: [], questions: [] }, decisions: [{ action: "adopt", angle: 1, angle_key: "field_case", reason: "", at: "x" }] },
  });
  const started = await wf.replaceSource(m.id, NEW_BODY, { confirm: true });
  await assert.rejects(started.promise, /모든 원문 구간의 요약/);
  assert.deepEqual(native.db.materials[0], m);
  assert.equal(Object.values(native.db.docs).find((d) => d.run_id).status, "failed");
});

test("a completed replacement stays successful when only its run log cannot be stored", async () => {
  const native = fakeNative();
  const call = (method, args) => method === "docs.put" && args.key.startsWith("run:")
    ? Promise.reject(new Error("기록 저장 실패")) : native.call(method, args);
  const wf = createWorkflow({ call, core });
  const m = await native.call("materials.save", { material: { title: "t", body: ARTICLE, status: "new", decisions: [] } });
  const started = await wf.replaceSource(m.id, NEW_BODY, { confirm: true });
  const saved = await started.promise;
  assert.equal(saved.body, NEW_BODY);
  assert.equal(started.job.status, "running");
  assert.equal(wf.jobFor(m.id).status, "completed");
  assert.match(wf.jobFor(m.id).progress, /실행 기록 저장 실패/);
});

test("a cancelled replacement keeps the old source and approvals", async () => {
  let wfRef = null;
  const { native, wf } = setup({
    gemini: {
      read: (a) => {
        wfRef.cancelAnalysis(wfRef.jobFor(native.db.materials[0].id).job_id);
        return { model: "m", text: JSON.stringify({ parts: lastJson(a.prompt).chunks.map((c) => ({ chunk_id: c.chunk_id, summary: "s" })) }) };
      },
    },
  });
  wfRef = wf;
  const m = await native.call("materials.save", { material: { title: "t", body: ARTICLE, status: "new", decisions: [] } });
  const started = await wf.replaceSource(m.id, NEW_BODY, { confirm: true });
  await assert.rejects(started.promise, /분석을 취소했습니다/);
  assert.deepEqual(native.db.materials[0], m);
});

test("a replacement whose material changed meanwhile is discarded", async () => {
  let native;
  let replacing = false;
  const env = setup({
    gemini: {
      synthesis: (a, log) => {
        if (!replacing) return fakeGemini().handler(a, log);
        const cur = native.db.materials[0];
        native.db.materials[0] = Object.assign({}, cur, { supplements: [{ id: "S1" }], updated_at: "2026-12-22T01:00:00.000Z" });
        return fakeGemini().handler(a, log);
      },
    },
  });
  native = env.native;
  const { material } = await adoptedWithDraft(native, env.wf);
  replacing = true;
  const started = await env.wf.replaceSource(material.id, NEW_BODY, { confirm: true });
  await assert.rejects(started.promise, /분석 중 설정이나 글감 상태가 바뀌었습니다/);
  assert.equal(native.db.materials[0].body, ARTICLE);
  assert.equal(native.db.materials[0].status, "drafted");
  assert.ok(!native.db.materials[0].decisions.some((d) => d.action === "invalidate"));
});

// ---------------------------------------------------------------- 직접 고르기
async function silentMaterial(native) {
  return native.call("materials.save", {
    material: {
      title: "침묵 글감", body: ARTICLE, status: "silent", decisions: [],
      analysis: { decision: "SILENT_CONSTITUTION", reason: "근거 부족", summary: "s", angles: [], facts: [], claims: [], questions: [] },
    },
  });
}

test("force adopting a silent material opens a deterministic 3-angle pack without a model call and can be undone", async () => {
  const { native, wf } = setup();
  native.db.settings = { angleStyles: ["field_case", "decision_rule", "counter_view"] };
  const m = await silentMaterial(native);
  const out = await wf.forceAdopt(m.id);
  assert.equal(native.gemini.log.length, 0);
  assert.equal(out.status, "analyzed");
  assert.equal(out.chosen_angle, 1);
  assert.deepEqual(out.analysis, m.analysis, "원래 분석은 그대로 보존");
  const rec = out.decisions[out.decisions.length - 1];
  assert.equal(rec.action, "force");
  assert.equal(rec.from_verdict, "SILENT_CONSTITUTION");
  assert.equal(rec.enrich, "derived");
  assert.deepEqual(rec.pack, M.deriveForcedPack(m, native.db.settings));
  const view = M.viewMaterial(out);
  assert.deepEqual(view.analysis.angles.map((a) => a.key), ["field_case", "decision_rule", "counter_view"]);
  assert.equal(view.analysis.questions.length, 3);
  assert.equal(view.analysis.forced.from_verdict, "SILENT_CONSTITUTION");
  assert.equal(desk.statusOf(out).key, "ready");
  await assert.rejects(wf.startAnalysis(m.id), /직접 고른 자료/);
  const draft = await wf.createDraft(m.id, { angleId: 2 });
  assert.equal(draft.angle_label, "판단 기준을 어디에 둘 것인가");
  assert.equal(native.db.materials[0].status, "drafted");
  await wf.decide(m.id, "restore");
  assert.equal(native.db.materials[0].status, "analyzed");
  const undone = await wf.decide(m.id, "restore");
  assert.equal(undone.status, "silent");
  assert.equal(M.viewMaterial(undone).analysis.angles.length, 0);
  assert.deepEqual(undone.decisions.map((d) => d.action), ["force", "adopt", "restore", "restore"], "이력은 남는다");
});

test("force adopt is refused for materials that are not silent", async () => {
  const { native, wf } = setup();
  const m = await native.call("materials.save", { material: { title: "t", body: ARTICLE, status: "analyzed", decisions: [], analysis: { decision: "ADOPT", angles: [{ id: 1 }] } } });
  await assert.rejects(wf.forceAdopt(m.id), /침묵/);
  assert.equal(native.db.materials[0].decisions.length, 0);
});

test("force adopt on a silent material whose source changed needs an explicit acknowledgement", async () => {
  const { native, wf } = setup({ gemini: { synthesis: holdSynthesis } });
  const m = await native.call("materials.save", {
    material: { title: "t", user_title: true, body: ARTICLE, status: "drafted", analysis: { decision: "ADOPT", reason: "r", angles: [{ id: 1, key: "field_case", title: "t", gist: "g" }], facts: [], claims: [], questions: [] }, decisions: [{ action: "adopt", angle: 1, angle_key: "field_case", reason: "", at: "x" }] },
  });
  const saved = await (await wf.replaceSource(m.id, NEW_BODY, { confirm: true })).promise;
  assert.equal(saved.status, "invalidated");
  assert.equal(saved.analysis.decision, "SILENT_CONSTITUTION");
  await assert.rejects(wf.forceAdopt(m.id), /원문이 바뀌/);
  assert.equal(native.db.materials[0].status, "invalidated");
  const out = await wf.forceAdopt(m.id, { confirmSourceChange: true });
  assert.equal(out.status, "analyzed");
  const rec = out.decisions[out.decisions.length - 1];
  assert.equal(rec.acknowledged_source_change, true);
  assert.equal(rec.source_sha256, core.sha256Hex(NEW_BODY));
  assert.equal((await wf.decide(m.id, "restore")).status, "invalidated");
});
