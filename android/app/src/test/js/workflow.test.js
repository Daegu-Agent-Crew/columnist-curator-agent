// 편집 흐름(글감 추가 → 게이트 → 분석 → 방향 채택 → 초안 → 다시 쓰기 → 발행) 테스트.
// Kotlin 브리지는 메모리 가짜로 대신한다 — 실제 core.js 규칙을 그대로 통과시킨다.
const test = require("node:test");
const assert = require("node:assert/strict");
const core = require("../../main/assets/web/core.js");
const { createWorkflow } = require("../../main/assets/web/workflow.js");

const ARTICLE =
  "2024년 3월 쿠팡 물류센터 37곳 중 12곳이 야간 분류를 자동화했다. 현장 관리자 김민수 씨는 \"오분류가 절반으로 줄었다\"고 말했다.";

function fakeNative(overrides = {}) {
  const db = { materials: [], drafts: [], publications: [], settings: {} };
  const calls = [];
  let seq = 0;
  const handlers = {
    "settings.get": () => db.settings,
    "materials.list": () => db.materials.slice().reverse(),
    "materials.get": ({ id }) => db.materials.find((m) => m.id === id) || null,
    "materials.save": ({ material }) => {
      const doc = Object.assign({}, material);
      if (!doc.id) doc.id = "M-" + ++seq;
      const i = db.materials.findIndex((m) => m.id === doc.id);
      if (i >= 0) db.materials[i] = doc;
      else db.materials.push(doc);
      return doc;
    },
    // SqliteStore 와 같이 버전별 참조(references)와 초안별 표시(display)를 따로 둔다.
    "drafts.create": ({ materialId, title, angleLabel, content, note, references }) => {
      const d = { draft_id: "D-" + ++seq, material_id: materialId, title, angle_label: angleLabel, note, revisions: [], display: { source: false, quotes: false } };
      d.revisions.push({ rev_id: "R-" + ++seq, kind: "draft", content, note, references: references || null });
      d.content = content;
      d.revision_id = d.revisions[0].rev_id;
      d.references = references || null;
      db.drafts.push(d);
      return d;
    },
    "drafts.get": ({ id }) => db.drafts.find((x) => x.draft_id === id) || null,
    "drafts.addRevision": ({ draftId, kind, content, note, references, freezeLatest }) => {
      const d = db.drafts.find((x) => x.draft_id === draftId);
      const latest = d.revisions[d.revisions.length - 1];
      if (freezeLatest && !latest.references) latest.references = references;
      d.revisions.push({ rev_id: "R-" + ++seq, kind, content, note, references: references || null });
      d.content = content;
      d.revision_id = d.revisions[d.revisions.length - 1].rev_id;
      d.references = references || null;
      return d;
    },
    "drafts.setDisplay": ({ draftId, source, quotes, legacyReferences }) => {
      const d = db.drafts.find((x) => x.draft_id === draftId);
      d.display = { source, quotes };
      const latest = d.revisions[d.revisions.length - 1];
      if (!latest.references && legacyReferences) latest.references = d.references = legacyReferences;
      return d;
    },
    "publications.list": () => db.publications,
    "fetch.url": ({ url }) => ({ finalUrl: url, title: "원문 제목", text: ARTICLE, truncated: false }),
    "gemini.generate": () => {
      throw new Error("테스트가 Gemini 응답을 정하지 않았다");
    },
    "github.index": () => '[{"slug":"old","title":"Old","date":"2026-01-01"}]',
    "github.publish": (args) => ({ alreadyPublished: false, url: args.entry.url, commit: "c1", record: args.entry }),
  };
  Object.assign(handlers, overrides);
  const call = async (method, args = {}) => {
    calls.push({ method, args });
    if (!handlers[method]) throw new Error("없는 메서드 " + method);
    return handlers[method](args);
  };
  return { call, calls, db };
}

const BRIEF = JSON.stringify({
  decision: "ADOPT",
  reason: "현장 사례",
  title: "야간 분류 자동화 12곳",
  summary: "물류센터 일부가 야간 분류를 자동화했다.",
  facts: [{ person: "김민수", period: "2024년 3월", figure: "12곳", quote: "오분류가 절반으로 줄었다" }],
  claims: [{ text: "37곳 중 12곳이 자동화", source_quote: "37곳 중 12곳이 야간 분류를 자동화했다" }],
  angles: [{ id: 1, key: "field_case", title: "현장 증언", gist: "관리자 증언" }],
  counterargument: { text: "한 회사 사례", coverage: "engaged" },
  questions: ["a", "b", "c"],
});

test("adding a URL fetches the page, runs the gate and stores the material", async () => {
  const native = fakeNative();
  const wf = createWorkflow({ call: native.call, core });
  const out = await wf.addMaterial({ url: "https://news.example/a" });
  assert.equal(out.duplicate, null);
  assert.equal(out.material.status, "new");
  assert.equal(out.material.source_title, "원문 제목");
  assert.equal(out.material.gate.verdict, "PROCEED");
  assert.match(out.material.content_hash, /^sha256:/);
  assert.deepEqual(native.calls.map((c) => c.method), ["settings.get", "materials.list", "fetch.url", "materials.save"]);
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
  assert.ok(!native.calls.slice(4).some((c) => c.method === "fetch.url"), "URL 중복이면 다시 내려받지 않는다");
});

test("pasted text without evidence is stored as filtered with the gate reason", async () => {
  const native = fakeNative();
  const wf = createWorkflow({ call: native.call, core });
  const out = await wf.addMaterial({ title: "생각", text: "요즘 모두가 자동화를 말한다." });
  assert.equal(out.material.status, "filtered");
  assert.match(out.material.gate.reason, /실증 없음/);
});

test("adding requires a URL or a body", async () => {
  const wf = createWorkflow({ call: fakeNative().call, core });
  await assert.rejects(wf.addMaterial({ url: " ", text: " " }), /URL 또는 본문/);
});

test("analysis sends the full source, validates the brief and stores it", async () => {
  let prompt = "";
  const native = fakeNative({
    "gemini.generate": (a) => {
      prompt = a.prompt;
      assert.equal(a.json, true);
      return { text: BRIEF, model: "gemini-3.1-flash-lite" };
    },
  });
  const wf = createWorkflow({ call: native.call, core });
  const { material } = await wf.addMaterial({ url: "https://news.example/a" });
  const analyzed = await wf.analyze(material.id);
  assert.ok(prompt.includes(ARTICLE));
  assert.equal(analyzed.status, "analyzed");
  assert.equal(analyzed.analysis.angles.length, 3);
  assert.equal(analyzed.analysis.claims[0].source_check.status, "quote_found");
  assert.equal(analyzed.analysis_meta.model, "gemini-3.1-flash-lite");
  assert.equal(analyzed.title, "야간 분류 자동화 12곳");
});

test("analysis keeps a title the user typed", async () => {
  const native = fakeNative({ "gemini.generate": () => ({ text: BRIEF, model: "m" }) });
  const wf = createWorkflow({ call: native.call, core });
  const { material } = await wf.addMaterial({ url: "https://news.example/a", title: "내가 정한 제목" });
  const analyzed = await wf.analyze(material.id);
  assert.equal(analyzed.title, "내가 정한 제목");
});

test("invalid model output leaves the material unanalysed and reports the error", async () => {
  const native = fakeNative({ "gemini.generate": () => ({ text: '{"decision":"ADOPT"}', model: "m" }) });
  const wf = createWorkflow({ call: native.call, core });
  const { material } = await wf.addMaterial({ url: "https://news.example/a" });
  await assert.rejects(wf.analyze(material.id), /요약/);
  assert.equal(native.db.materials[0].status, "new");
});

test("decide records hold, reject and restore", async () => {
  const native = fakeNative();
  const wf = createWorkflow({ call: native.call, core });
  const { material } = await wf.addMaterial({ url: "https://news.example/a" });
  assert.equal((await wf.decide(material.id, "hold")).status, "held");
  const rejected = await wf.decide(material.id, "reject", "이미 다룬 주제");
  assert.equal(rejected.status, "rejected");
  assert.equal(rejected.decisions.at(-1).reason, "이미 다룬 주제");
  assert.equal((await wf.decide(material.id, "restore")).status, "new");
  await assert.rejects(wf.decide(material.id, "explode"), /알 수 없는/);
});

test("drafting from an adopted angle stores a draft with lint notes", async () => {
  let draftPrompt = "";
  const native = fakeNative({
    "gemini.generate": (a) => {
      if (a.json) return { text: BRIEF, model: "m" };
      draftPrompt = a.prompt;
      return { text: "# 제목\n\n첫 문단은 게임체인저다.\n\n둘째 문단.", model: "m" };
    },
  });
  const wf = createWorkflow({ call: native.call, core });
  const { material } = await wf.addMaterial({ url: "https://news.example/a" });
  await wf.analyze(material.id);
  const draft = await wf.createDraft(material.id, { angleId: 1, note: "야간조 경험" });
  assert.match(draftPrompt, /야간조 경험/);
  assert.match(draftPrompt, /field_case — 현장 증언/);
  assert.equal(draft.content, "첫 문단은 게임체인저다.\n\n둘째 문단.");
  assert.equal(draft.angle_label, "현장 증언");
  assert.ok(draft.lint_problems.some((p) => p.includes("게임체인저")));
  assert.equal(native.db.materials[0].status, "drafted");
  assert.equal(native.db.materials[0].chosen_angle, 1);
});

test("drafting requires an analysed material or the writer's own direction", async () => {
  const wf = createWorkflow({ call: fakeNative().call, core });
  const { material } = await wf.addMaterial({ url: "https://news.example/a" });
  await assert.rejects(wf.createDraft(material.id, { angleId: 1, note: "" }), /분석/);
});

test("revising and restoring append new revisions instead of overwriting", async () => {
  const native = fakeNative({
    "gemini.generate": (a) => (a.json ? { text: BRIEF, model: "m" } : { text: a.prompt.includes("[현재 초안]") ? "고친 본문" : "첫 본문", model: "m" }),
  });
  const wf = createWorkflow({ call: native.call, core });
  const { material } = await wf.addMaterial({ url: "https://news.example/a" });
  await wf.analyze(material.id);
  const draft = await wf.createDraft(material.id, { angleId: 1, note: "" });
  const revised = await wf.revise(draft.draft_id, "더 짧게");
  assert.equal(revised.content, "고친 본문");
  const restored = await wf.restore(draft.draft_id, draft.revisions[0].rev_id);
  assert.deepEqual(restored.revisions.map((r) => r.kind), ["draft", "revise", "restore"]);
  assert.equal(restored.content, "첫 본문");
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
});

test("publishing refuses a malformed target repository before any network call", async () => {
  const native = fakeNative({ "settings.get": () => ({ repo: "not a repo" }) });
  const wf = createWorkflow({ call: native.call, core, today: () => "2026-12-22" });
  const draft = await native.call("drafts.create", { materialId: "M", title: "t", angleLabel: "", content: "본문", note: "" });
  await assert.rejects(wf.publish(draft.draft_id, { pat: "p" }), /owner\/repository/);
  assert.ok(!native.calls.some((c) => c.method.startsWith("github.")));
});

test("settings merge stored values over preset defaults", async () => {
  const native = fakeNative({ "settings.get": () => ({ tone: "짧고 건조하게", requireEvidence: false }) });
  const s = await createWorkflow({ call: native.call, core }).settings();
  assert.equal(s.tone, "짧고 건조하게");
  assert.equal(s.requireEvidence, false);
  assert.equal(s.audience, core.defaultSettings().audience);
});

// ---------------------------------------------------------------- 출처·짧은 인용
async function draftedWorkflow(extra) {
  const native = fakeNative(Object.assign({
    "gemini.generate": (a) => (a.json ? { text: BRIEF, model: "m" } : { text: a.prompt.includes("[현재 초안]") ? "고친 본문" : "첫 본문", model: "m" }),
  }, extra || {}));
  const wf = createWorkflow({ call: native.call, core, today: () => "2026-12-22" });
  const { material } = await wf.addMaterial({ url: "https://news.example/a" });
  await wf.analyze(material.id);
  const draft = await wf.createDraft(material.id, { angleId: 1, note: "" });
  return { native, wf, material, draft };
}

test("a new draft stores only source-matching short quotes outside its prose", async () => {
  const { native, draft } = await draftedWorkflow();
  const sent = native.calls.find((c) => c.method === "drafts.create").args.references;
  assert.deepEqual(sent, { title: "원문 제목", url: "https://news.example/a", quotes: ["오분류가 절반으로 줄었다"] });
  assert.equal(draft.content, "첫 본문");
});

test("revising snapshots fresh references and restore reuses the old version's", async () => {
  const { native, wf, draft } = await draftedWorkflow();
  await wf.revise(draft.draft_id, "더 짧게");
  const rev = native.calls.filter((c) => c.method === "drafts.addRevision").at(-1).args;
  assert.deepEqual(rev.references.quotes, ["오분류가 절반으로 줄었다"]);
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
  assert.equal(before.composed_content, "첫 본문");
  const after = await wf.setDisplay(draft.draft_id, "quotes", true);
  assert.deepEqual(native.db.drafts[0].display, { source: false, quotes: true });
  assert.equal(after.composed_content, "첫 본문\n\n원문 발췌: “오분류가 절반으로 줄었다”\n— 원문 제목");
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
  assert.ok(sent.files[0].text.includes("첫 본문\n\n출처: 원문 제목 — https://news.example/a"));
  const decorated = core.decorateDraft(native.db.drafts[0], native.db.materials[0]);
  assert.equal(sent.fingerprint, core.publicationFingerprint(decorated, await wf.settings()));
});
