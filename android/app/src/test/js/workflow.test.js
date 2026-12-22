// 편집 흐름(글감 추가 → 게이트 → 분석 → 방향 채택 → 초안 → 다시 쓰기 → 발행) 테스트.
// Kotlin 브리지는 메모리 가짜(helpers.js)로 대신한다 — 실제 core.js·rubric.js·materials.js 규칙을 그대로 통과시킨다.
const test = require("node:test");
const assert = require("node:assert/strict");
const core = require("../../main/assets/web/core.js");
const { createWorkflow } = require("../../main/assets/web/workflow.js");

const { ARTICLE, DRAFT_TEXT, REVISED_TEXT, fakeNative } = require("./helpers.js");

test("adding a URL fetches the page, runs the gate and stores the material", async () => {
  const native = fakeNative();
  const wf = createWorkflow({ call: native.call, core });
  const out = await wf.addMaterial({ url: "https://news.example/a" });
  assert.equal(out.duplicate, null);
  assert.equal(out.material.status, "new");
  assert.equal(out.material.source_title, "원문 제목");
  assert.equal(out.material.gate.verdict, "PROCEED");
  assert.match(out.material.content_hash, /^sha256:/);
  assert.deepEqual(native.calls.map((c) => c.method), ["settings.get", "materials.list", "fetch.media", "materials.save"]);
});

test("pasted text cannot attach a script URL to a material link", async () => {
  const native = fakeNative();
  const wf = createWorkflow({ call: native.call, core });
  await assert.rejects(wf.addMaterial({ url: "javascript:alert(1)", text: ARTICLE }), /http\/https/);
  assert.equal(native.db.materials.length, 0);
});

test("adding the same URL again returns the existing material without saving", async () => {
  const native = fakeNative();
  const wf = createWorkflow({ call: native.call, core });
  const first = await wf.addMaterial({ url: "https://news.example/a" });
  const second = await wf.addMaterial({ url: "https://news.example/a/" });
  assert.equal(second.duplicate.id, first.material.id);
  assert.equal(native.db.materials.length, 1);
  assert.ok(!native.calls.slice(4).some((c) => c.method === "fetch.media"), "URL 중복이면 다시 내려받지 않는다");
});

test("the essay preset does not demand numbers; turning on the evidence criterion for selection does", async () => {
  // 원본 selection_config: 선별 트랙의 ep_1_concrete_evidence 가 코드 게이트의 실증 요구를 정한다.
  const native = fakeNative();
  const wf = createWorkflow({ call: native.call, core });
  const loose = await wf.addMaterial({ title: "생각", text: "요즘 모두가 자동화를 말한다." });
  assert.equal(loose.material.status, "new");
  await wf.rubricAction({ action: "toggle_use", id: "ep_1_concrete_evidence", track: "select" });
  assert.equal((await wf.settings()).requireEvidence, true);
  const strict = await wf.addMaterial({ title: "생각2", text: "요즘 모두가 자동화를 이야기한다." });
  assert.equal(strict.material.status, "filtered");
  assert.match(strict.material.gate.reason, /실증 없음/);
});

test("adding requires a URL or a body", async () => {
  const wf = createWorkflow({ call: fakeNative().call, core });
  await assert.rejects(wf.addMaterial({ url: " ", text: " " }), /URL 또는 본문/);
});

test("analysis reads every chunk, validates the brief and stores it with a run record", async () => {
  const native = fakeNative();
  const wf = createWorkflow({ call: native.call, core });
  const { material } = await wf.addMaterial({ url: "https://news.example/a" });
  const analyzed = await wf.analyze(material.id);
  const reads = native.gemini.log.filter((l) => l.kind === "read");
  assert.equal(reads.length, 1);
  assert.ok(reads[0].args.prompt.includes(JSON.stringify(ARTICLE).slice(1, -1)));
  assert.equal(analyzed.status, "analyzed");
  assert.equal(analyzed.analysis.angles[0].key, "field_case");
  assert.equal(analyzed.analysis.claims[0].source_check.status, "quote_found");
  assert.equal(analyzed.material_brief.part_notes.length, 1);
  assert.equal(analyzed.analysis_meta.chunks_read, 1);
  assert.equal(analyzed.title, "야간 분류 자동화 12곳의 현장");
  const run = await wf.getRun(analyzed.analysis_run_id);
  assert.equal(run.status, "completed");
  assert.deepEqual(run.trace.chunks_read, [0]);
  assert.deepEqual(run.trace.tool_calls.map((t) => t.tool), ["read_source_chunks", "read_editorial_context"]);
  assert.equal(run.trace.deep_agents, false);
});

test("analysis keeps a title the user typed", async () => {
  const native = fakeNative();
  const wf = createWorkflow({ call: native.call, core });
  const { material } = await wf.addMaterial({ url: "https://news.example/a", title: "내가 정한 제목" });
  const analyzed = await wf.analyze(material.id);
  assert.equal(analyzed.title, "내가 정한 제목");
});

test("invalid model output leaves the material unanalysed and records the failure", async () => {
  const native = fakeNative({}, { gemini: { synthesis: () => ({ text: '{"title":"x"}', model: "m" }) } });
  const wf = createWorkflow({ call: native.call, core });
  const { material } = await wf.addMaterial({ url: "https://news.example/a" });
  await assert.rejects(wf.analyze(material.id), /형식이 올바르지 않습니다/);
  assert.equal(native.db.materials[0].status, "new");
  assert.equal(native.gemini.log.filter((l) => l.kind === "synthesis").length, 2, "종합 단계는 한 번 다시 시도한다");
  const runKey = Object.keys(native.db.docs).find((k) => k.startsWith("run:"));
  assert.equal(native.db.docs[runKey].status, "failed");
});

test("decide records hold, reject and restore", async () => {
  const native = fakeNative();
  const wf = createWorkflow({ call: native.call, core });
  const { material } = await wf.addMaterial({ url: "https://news.example/a" });
  assert.equal((await wf.decide(material.id, "hold")).status, "held");
  const rejected = await wf.decide(material.id, "reject", "이미 다룬 주제");
  assert.equal(rejected.status, "rejected");
  assert.equal(rejected.decisions.at(-1).reason, "이미 다룬 주제");
  // 원본 undo: 마지막 유효 결정만 취소한다 — 앞의 보류는 남는다.
  assert.equal((await wf.decide(material.id, "restore")).status, "held");
  assert.equal((await wf.decide(material.id, "restore")).status, "new");
  await assert.rejects(wf.decide(material.id, "explode"), /알 수 없는/);
});

test("drafting from an adopted angle stores a draft with lint notes and a rubric score", async () => {
  const native = fakeNative({}, { gemini: { draft: () => ({ model: "m", text: "# 제목\n\n첫 문단은 게임체인저다. 2024년 물류센터 12곳의 변화가 출발점이다.\n\n둘째 문단." }) } });
  const wf = createWorkflow({ call: native.call, core });
  const { material } = await wf.addMaterial({ url: "https://news.example/a" });
  await wf.analyze(material.id);
  const draft = await wf.createDraft(material.id, { angleId: 1, note: "야간조 경험" });
  const prompt = native.gemini.log.find((l) => l.kind === "draft").args.prompt;
  assert.match(prompt, /야간조 경험/);
  assert.match(prompt, /field_case — 현장 증언/);
  assert.match(prompt, /\[이 글을 채점할 루브릭 — 체크된 항목만\]\n\[평가 루브릭 v2\.0\.0-calibrated/);
  assert.equal(draft.content, "첫 문단은 게임체인저다. 2024년 물류센터 12곳의 변화가 출발점이다.\n\n둘째 문단.");
  assert.equal(draft.angle_label, "현장 증언");
  assert.ok(draft.lint_problems.some((p) => p.includes("게임체인저")));
  assert.equal(draft.revisions[0].meta.score.total, draft.rubric.standard_total_score);
  assert.equal(native.db.materials[0].status, "drafted");
  assert.equal(native.db.materials[0].chosen_angle, 1);
});

test("drafting requires an analysed material or the writer's own direction", async () => {
  const wf = createWorkflow({ call: fakeNative().call, core });
  const { material } = await wf.addMaterial({ url: "https://news.example/a" });
  await assert.rejects(wf.createDraft(material.id, { angleId: 1, note: "" }), /분석/);
});

test("revising and restoring append new revisions instead of overwriting", async () => {
  const native = fakeNative();
  const wf = createWorkflow({ call: native.call, core });
  const { material } = await wf.addMaterial({ url: "https://news.example/a" });
  await wf.analyze(material.id);
  const draft = await wf.createDraft(material.id, { angleId: 1, note: "" });
  const revised = await wf.revise(draft.draft_id, "더 짧게");
  assert.equal(revised.content, REVISED_TEXT);
  assert.match(revised.response_comment, /^도입을 줄였습니다 · 원문 전체 참조 · 현재 설정 적용 · 루브릭 [\d.]+ → [\d.]+ \([+-][\d.]+\)$/);
  const restored = await wf.restore(draft.draft_id, draft.revisions[0].rev_id);
  assert.deepEqual(restored.revisions.map((r) => r.kind), ["draft", "revise", "restore"]);
  assert.equal(restored.content, DRAFT_TEXT);
});

test("publishing merges the remote index and sends only docs/posts files", async () => {
  let sent = null;
  const native = fakeNative({
    "github.publish": (args) => {
      sent = args;
      return { alreadyPublished: false, url: args.entry.url, commit: "c1", record: args.entry };
    },
  });
  const wf = createWorkflow({ call: native.call, core, today: () => "2026-12-22" });
  const draft = await native.call("drafts.create", { materialId: "M-x", title: "Night Post", angleLabel: "a", content: "본문", note: "" });
  const result = await wf.publish(draft.draft_id, { pat: "github_pat_typed", remember: false });
  assert.equal(result.url, "https://daegu-agent-crew.github.io/columnist-curator-agent/posts/2026-12-22-night-post.html");
  assert.ok(sent.files.every((f) => f.path.startsWith("docs/posts/")));
  assert.equal(JSON.parse(sent.files[2].text).length, 2);
  assert.equal(sent.pat, "github_pat_typed");
  assert.equal(sent.fingerprint, core.publicationFingerprint(draft, core.defaultSettings()));
  assert.equal(sent.repo, "Daegu-Agent-Crew/columnist-curator-agent");
  // 원장 검색·유사도용 요약은 기기 원장에만 남기고 공개 index.json 항목에는 넣지 않는다.
  assert.deepEqual(sent.ledger, { summary: "본문", tags: [], source_url: "", revision_id: draft.revision_id });
  assert.equal(sent.entry.summary, undefined);
  assert.ok(!sent.files[2].text.includes("summary"));
});

test("publishing refuses a malformed target repository before any network call", async () => {
  const native = fakeNative({ "settings.get": () => ({ repo: "not a repo" }) });
  const wf = createWorkflow({ call: native.call, core, today: () => "2026-12-22" });
  const draft = await native.call("drafts.create", { materialId: "M", title: "t", angleLabel: "", content: "본문", note: "" });
  await assert.rejects(wf.publish(draft.draft_id, { pat: "p" }), /owner\/repository/);
  assert.ok(!native.calls.some((c) => c.method.startsWith("github.")));
});

test("settings merge stored values over preset defaults", async () => {
  const native = fakeNative({ "settings.get": () => ({ tone: "짧고 건조하게", requireEvidence: true }) });
  const s = await createWorkflow({ call: native.call, core }).settings();
  assert.equal(s.tone, "짧고 건조하게");
  assert.equal(s.requireEvidence, false, "실증 요구는 저장값이 아니라 선별 트랙에서 계산한다");
  assert.equal(s.rubric.genre, "essay");
  assert.equal(s.audience, core.defaultSettings().audience);
});

// ---------------------------------------------------------------- 출처·짧은 인용
async function draftedWorkflow(extra) {
  const native = fakeNative(extra || {});
  const wf = createWorkflow({ call: native.call, core, today: () => "2026-12-22" });
  const { material } = await wf.addMaterial({ url: "https://news.example/a" });
  await wf.analyze(material.id);
  const draft = await wf.createDraft(material.id, { angleId: 1, note: "" });
  return { native, wf, material, draft };
}

test("a new draft stores only source-matching short quotes outside its prose", async () => {
  const { native, draft } = await draftedWorkflow();
  const sent = native.calls.find((c) => c.method === "drafts.create").args.references;
  assert.deepEqual(sent, { title: "원문 제목", url: "https://news.example/a", quotes: ["2024년 3월 쿠팡 물류센터 37곳 중 12곳이 야간"] });
  assert.equal(draft.content, DRAFT_TEXT);
});

test("revising snapshots fresh references and restore reuses the old version's", async () => {
  const { native, wf, draft } = await draftedWorkflow();
  await wf.revise(draft.draft_id, "더 짧게");
  const rev = native.calls.filter((c) => c.method === "drafts.addRevision").at(-1).args;
  assert.deepEqual(rev.references.quotes, ["2024년 3월 쿠팡 물류센터 37곳 중 12곳이 야간"]);
  assert.equal(rev.freezeLatest, true);
  await wf.restore(draft.draft_id, draft.revisions[0].rev_id);
  const res = native.calls.filter((c) => c.method === "drafts.addRevision").at(-1).args;
  assert.deepEqual(res.references, draft.revisions[0].references);
  assert.notEqual(res.freezeLatest, true);
});

test("restoring a version saved before references existed borrows no newer quotes", async () => {
  const native = fakeNative();
  const wf = createWorkflow({ call: native.call, core });
  const draft = await native.call("drafts.create", { materialId: "M-x", title: "t", angleLabel: "", content: "옛 본문", note: "" });
  await native.call("drafts.addRevision", { draftId: draft.draft_id, kind: "revise", content: "새 본문", note: "", references: { title: "t", url: "https://x.example/", quotes: ["가"] } });
  await wf.restore(draft.draft_id, draft.revisions[0].rev_id);
  assert.deepEqual(native.calls.at(-1).args.references, { title: "", url: "", quotes: [] });
});

test("display toggles persist and change the composed text and fingerprint", async () => {
  const { native, wf, draft } = await draftedWorkflow();
  const s = await wf.settings();
  const before = await wf.decoratedDraft(draft.draft_id);
  assert.equal(before.composed_content, DRAFT_TEXT);
  const after = await wf.setDisplay(draft.draft_id, "quotes", true);
  assert.deepEqual(native.db.drafts[0].display, { source: false, quotes: true });
  assert.equal(after.composed_content, DRAFT_TEXT + "\n\n원문 발췌: “2024년 3월 쿠팡 물류센터 37곳 중 12곳이 야간”\n— 원문 제목");
  assert.notEqual(core.publicationFingerprint(after, s), core.publicationFingerprint(before, s));
});

test("turning on display for a legacy draft freezes the material's current references", async () => {
  const native = fakeNative();
  const wf = createWorkflow({ call: native.call, core });
  const m = await native.call("materials.save", { material: { title: "원문", url: "https://x.example/a", body: "가나다 라마바 사아자" } });
  const draft = await native.call("drafts.create", { materialId: m.id, title: "t", angleLabel: "", content: "본문", note: "" });
  await wf.setDisplay(draft.draft_id, "source", true);
  const args = native.calls.find((c) => c.method === "drafts.setDisplay").args;
  assert.deepEqual(args.legacyReferences, { title: "원문", url: "https://x.example/a", quotes: [] });
  assert.equal(args.source, true);
  assert.equal(args.quotes, false);
});

test("setDisplay rejects unknown fields", async () => {
  const { wf, draft } = await draftedWorkflow();
  await assert.rejects(wf.setDisplay(draft.draft_id, "body", true), /출처·인용/);
});

test("publishing sends the composed text and its fingerprint", async () => {
  let sent = null;
  const { native, wf, draft } = await draftedWorkflow({
    "github.publish": (args) => {
      sent = args;
      return { alreadyPublished: false, url: args.entry.url, commit: "c1", record: args.entry };
    },
  });
  await wf.setDisplay(draft.draft_id, "source", true);
  await wf.publish(draft.draft_id, { pat: "p" });
  assert.ok(sent.files[0].text.includes(DRAFT_TEXT + "\n\n출처: 원문 제목 — https://news.example/a"));
  const decorated = core.decorateDraft(native.db.drafts[0], native.db.materials[0]);
  assert.equal(sent.fingerprint, core.publicationFingerprint(decorated, await wf.settings()));
});
