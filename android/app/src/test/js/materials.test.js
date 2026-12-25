// 전체 자료 분석·결정 스냅숏·자료 보강·출처 수집 규칙(materials.js) — 원본 Python 규칙과 같은지 검사한다.
const test = require("node:test");
const assert = require("node:assert/strict");
const core = require("../../main/assets/web/core.js");
const M = require("../../main/assets/web/materials.js");

test("source is split into 6,000-character chunks and never truncated", () => {
  const chunks = M.sourceChunks("가".repeat(12001));
  assert.deepEqual(chunks.map((c) => [c.chunk_id, c.start, c.end]), [[0, 0, 6000], [1, 6000, 12000], [2, 12000, 12001]]);
  assert.throws(() => M.sourceChunks(" \n "), /비어 있습니다/);
  assert.throws(() => M.sourceChunks("x".repeat(120001)), /120,000자.*잘라 분석하지 않았습니다/);
});

test("batches keep chunk order and stay within the per-call budget", () => {
  const batches = M.planBatches(M.sourceChunks("a".repeat(50000)));
  assert.deepEqual(batches.map((b) => b.map((c) => c.chunk_id)), [[0, 1, 2, 3], [4, 5, 6, 7], [8]]);
  assert.ok(batches.every((b) => b.reduce((n, c) => n + c.text.length, 0) <= M.BATCH_CHARS));
});

test("quote location tolerates whitespace and literal escapes but not paraphrase", () => {
  const src = "첫 줄입니다.\n관리자는   오분류가 절반으로 줄었다고 말했다.";
  assert.equal(M.quoteLocation("오분류가 절반으로\\n줄었다고", src).status, "quote_found");
  assert.equal(M.quoteLocation("오분류가 반으로 줄었다", src).status, "needs_review");
  assert.match(M.quoteLocation("짧음", src).reason, /너무 짧아/);
});

test("read results must summarise every chunk in the batch", () => {
  const batch = M.sourceChunks("가".repeat(7000));
  assert.throws(() => M.normalizeReadResult({ parts: [{ chunk_id: 0, summary: "a" }] }, batch), /모든 원문 구간/);
  const ok = M.normalizeReadResult({ parts: [{ chunk_id: 1, summary: "b", candidates: [{ content: "c", source_quote: "q", kind: "이상한종류" }] }, { chunk_id: 0, summary: "a" }] }, batch);
  assert.deepEqual(ok.map((p) => p.chunk_id), [0, 1]);
  assert.equal(ok[1].candidates[0].kind, "관찰");
});

function ctx(overrides) {
  return Object.assign({ allowed_angles: ["field_case", "decision_rule"], selection_criteria_ids: ["cr_1_core_message"], published_ledger: [{ id: "2026-12-01-old", title: "old" }] }, overrides || {});
}

function rawBrief(extra) {
  return Object.assign({
    title: "자동화된 야간 분류",
    source_kind: "인터뷰·경험담",
    summary: "요약",
    materials: [{ title: "t", kind: "연구 결과", content: "12곳이 30% 줄였다", source_quote: "37곳 중 12곳이 야간 분류를", chunk_id: 0 }],
    suggestions: [{ title: "s", gist: "g", angle_key: "field_case", material_indices: [0], next_step: "n" }],
    criteria: [{ criterion_id: "cr_1_core_message", result: "pass", reason: "r" }],
    recommendation: "recommend",
    reason: "이유",
  }, extra || {});
}

const SOURCE = "2024년 3월 물류센터 37곳 중 12곳이 야간 분류를 자동화했다.";
const NOTES = [{ chunk_id: 0, summary: "구간 요약", candidates: [] }];

test("brief validation relocates quotes, flags unmatched numbers and demotes research claims", () => {
  const long = "가".repeat(6000) + SOURCE;
  const notes = [{ chunk_id: 0, summary: "구간 요약" }, { chunk_id: 1, summary: "둘째" }];
  const brief = M.validateBrief(rawBrief(), long, ctx(), notes);
  const mat = brief.materials[0];
  assert.equal(mat.chunk_id, 1, "범위 안의 잘못된 구간 번호는 실제 인용 위치로 고친다");
  assert.equal(mat.source_check.status, "needs_review");
  assert.match(mat.source_check.reason, /30%/);
  assert.equal(mat.kind, "발언");
  assert.match(mat.caveat, /연구로 검증된 결과인지/);
  assert.equal(brief.source_review_count, 1);
  assert.deepEqual(brief.part_notes, notes);
});

test("brief validation rejects missing coverage, wrong criteria, disallowed angles and fake duplicates", () => {
  assert.throws(() => M.validateBrief(rawBrief(), SOURCE, ctx(), []), /모든 원문 구간/);
  assert.throws(() => M.validateBrief(rawBrief({ criteria: [] }), SOURCE, ctx(), NOTES), /평가 항목/);
  assert.throws(() => M.validateBrief(rawBrief(), SOURCE, ctx({ allowed_angles: ["decision_rule"] }), NOTES), /글쓰기 방향/);
  assert.throws(() => M.validateBrief(rawBrief({ suggestions: [] }), SOURCE, ctx(), NOTES), /추천에 연결된/);
  assert.throws(() => M.validateBrief(rawBrief({ recommendation: "duplicate", suggestions: [], duplicate_of: ["nope"] }), SOURCE, ctx(), NOTES), /이전 글/);
  assert.ok(M.validateBrief(rawBrief({ recommendation: "duplicate", suggestions: [], duplicate_of: ["2026-12-01-old"] }), SOURCE, ctx(), NOTES));
  assert.throws(() => M.validateBrief(rawBrief({ materials: [Object.assign(rawBrief().materials[0], { chunk_id: 99 })] }), SOURCE, ctx(), NOTES), /근거 구간 번호/);
});

test("held briefs keep their summary and materials as analysis facts", () => {
  const brief = M.validateBrief(rawBrief({ recommendation: "hold", suggestions: [] }), SOURCE, ctx(), NOTES);
  const a = M.briefToAnalysis(brief, ctx(), "https://x.example", SOURCE);
  assert.equal(a.decision, "SILENT_CONSTITUTION");
  assert.equal(a.facts.length, 1);
  assert.equal(a.angles.length, 0);
});

test("snapshot promotes an angle after two holds or one permanent rejection and undo cancels", () => {
  const mats = [
    { id: "a", decisions: [{ action: "hold", angle_key: "field_case", reason: "약함" }] },
    { id: "b", decisions: [{ action: "hold", angle_key: "field_case", reason: "또" }] },
    { id: "c", decisions: [{ action: "reject", angle_key: "decision_rule" }, { action: "restore" }] },
    { id: "d", decisions: [{ action: "hold", angle_key: "risk_framing" }] },
  ];
  const snap = M.computeSnapshot(mats);
  assert.deepEqual(Object.keys(snap.rejected_angles), ["field_case"]);
  assert.deepEqual(Object.keys(snap.temp_rejected), ["d"], "승격된 각도의 보류는 개별 보류에서 빠진다");
  assert.match(M.directiveText(snap.rejected_angles), /`field_case` — 2회 거절 \(a, b\): 또/);
  const perm = M.computeSnapshot([{ id: "e", decisions: [{ action: "reject", angle_key: "core_claim" }] }]);
  assert.ok(perm.rejected_angles.core_claim.permanent);
});

test("editorial context drops rejected angles and uses the selection track", () => {
  const s = M.effectiveSettings(Object.assign(core.defaultSettings(), { rejectedKeywords: ["코인"] }));
  const c = M.editorialContext(s, [{ slug: "p1", title: "발행" }], { rejected_angles: { field_case: {} }, temp_rejected: {} });
  assert.ok(!c.allowed_angles.includes("field_case"));
  assert.deepEqual(c.selection_criteria_ids, s.rubric.select);
  assert.equal(c.criteria_definitions.length, s.rubric.select.length);
  assert.deepEqual(c.published_ledger, [{ id: "p1", title: "발행", date: "" }]);
  assert.equal(s.requireEvidence, false);
});

test("blocked reasons mirror the original guard order", () => {
  const snap = { temp_rejected: { m2: {} }, rejected_angles: {} };
  const c = { allowed_angles: ["x"], rejected_keywords: ["코인"] };
  assert.equal(M.blockedReason({ id: "m1", body: "같다" }, [{ id: "m0", body: "같다" }], snap, c)[0], "SILENT_DUPLICATE");
  assert.match(M.blockedReason({ id: "m2", body: "b" }, [], snap, c)[1], /보류한 자료/);
  assert.match(M.blockedReason({ id: "m3", title: "코인 이야기", body: "b" }, [], snap, c)[1], /'코인'/);
  assert.match(M.blockedReason({ id: "m4", body: "b" }, [], snap, { allowed_angles: [], rejected_keywords: [] })[1], /허용한 글쓰기 방향이 없어/);
  assert.equal(M.blockedReason({ id: "m5", body: "b" }, [], snap, c), null);
});

test("enrichment input limits match the original", () => {
  assert.throws(() => M.enrichmentInput({}), /질문, URL 또는/);
  assert.throws(() => M.enrichmentInput({ message: "x".repeat(3001) }), /3,000자/);
  assert.throws(() => M.enrichmentInput({ body: "x".repeat(60001) }), /60,000자/);
  assert.throws(() => M.enrichmentInput({ body: "x", kind: "ai_note" }), /자료 종류/);
  assert.throws(() => M.enrichmentInput({ url: "file:///etc/passwd" }), /http\/https/);
  assert.equal(M.enrichmentInput({ body: " 본문 ", title: "t".repeat(300) }).title.length, 200);
});

test("supplements are labelled apart from the original source in prompts", () => {
  const text = M.supplementPrompt([{ id: "c1", kind: "experience", title: "내 메모", url: "", note: "직접", body: "창고에서 일했다" }]);
  assert.match(text, /\[보강 자료 — 원자료와 구분\]/);
  assert.match(text, /구분: 내 경험·메모/);
  assert.match(text, /출처: 별도 URL 없음/);
  assert.match(text, /AI 제안은 검증된 사실이나 인용 근거가 아니다/);
  assert.equal(M.supplementPrompt([]), "");
});

test("applying candidates enforces the 12-item and 120,000-character caps", () => {
  const material = { body: "a".repeat(100000), supplements: [] };
  const state = { messages: [], version: 3, candidates: [{ id: "c1", kind: "excerpt", body: "b".repeat(30000) }, { id: "c2", kind: "excerpt", body: "c" }] };
  assert.throws(() => M.applyCandidate(material, state, "c1", "add"), /120,000자/);
  const added = M.applyCandidate(material, state, "c2", "add");
  assert.equal(added.material.supplements.length, 1);
  assert.equal(added.material.supplements[0].accepted, undefined);
  assert.equal(added.state.candidates[1].accepted, true);
  const removed = M.applyCandidate(added.material, added.state, "c2", "remove");
  assert.equal(removed.material.supplements.length, 0);
  const deleted = M.applyCandidate(removed.material, removed.state, "c2", "delete");
  assert.equal(deleted.state.candidates.length, 1);
  assert.throws(() => M.applyCandidate(material, state, "zz", "add"), /찾을 수 없습니다/);
  const many = { body: "x", supplements: Array.from({ length: 12 }, (_, i) => ({ id: "s" + i, body: "y" })) };
  assert.throws(() => M.applyCandidate(many, state, "c2", "add"), /최대 12개/);
});

test("collection URLs drop tracking parameters and trailing slashes", () => {
  assert.equal(M.normalizeCollectUrl("HTTPS://News.Hada.io/topic/?id=5&utm_source=x&ref=y"), "https://news.hada.io/topic?id=5");
  assert.equal(M.normalizeTitle("Hello, 세계! _ 2026"), "hello세계2026");
});

test("duplicates are found by URL or title against materials and past runs", () => {
  const idx = M.knownIndex([{ id: "m1", url: "https://a.example/x/", title: "A" }], { "url:https://b.example/y": { title: "B" } });
  assert.equal(M.duplicateOf({ url: "https://a.example/x?utm_medium=z" }, idx).material_id, "m1");
  assert.equal(M.duplicateOf({ url: "https://b.example/y" }, idx).where, "수집 기록에만 있음");
  assert.equal(M.duplicateOf({ url: "https://c.example/", title: "a" }, idx).material_id, "m1");
  assert.equal(M.duplicateOf({ url: "https://c.example/", title: "new" }, idx), null);
});

test("collected items fall back to the feed summary and say so", () => {
  const src = { id: "geeknews", name: "GeekNews", type: "rss" };
  const m = M.collectedMaterial(src, { id: "1", title: "피드 제목", url: "https://news.hada.io/topic?id=1", summary: "피드 요약" }, { status: "fetch_blocked", note: "차단입니다." }, "2026-12-22T00:00:00Z");
  assert.equal(m.body, "피드 요약");
  assert.equal(m.collect.summary_only, true);
  assert.match(m.source_note, /피드 요약으로 담았습니다/);
  const ok = M.collectedMaterial(src, { id: "2", title: "t", url: "https://news.hada.io/topic?id=2" }, { status: "ok", body: "원문 본문", title: "원문", source_url: "https://orig.example/a", topic_url: "https://news.hada.io/topic?id=2", original_url: "https://orig.example/a" }, "x");
  assert.equal(ok.url, "https://orig.example/a");
  assert.equal(ok.topic_url, "https://news.hada.io/topic?id=2");
  assert.equal(ok.origin, "collected");
});

test("sources are validated before saving", () => {
  assert.equal(M.validateSource({ id: "my-feed", type: "rss", url: "https://e.example/rss", limit: 99 }).limit, 20);
  assert.throws(() => M.validateSource({ id: "Bad Id", type: "rss", url: "https://e.example" }), /id/);
  assert.throws(() => M.validateSource({ id: "x", type: "ftp", url: "https://e.example" }), /종류/);
  assert.throws(() => M.validateSource({ id: "x", type: "rss", url: "http://e.example" }), /https/);
  assert.throws(() => M.validateSource({ id: "x", type: "github", url: "https://gitlab.com/a/b" }), /GitHub/);
  assert.equal(M.sourcesOf({}).find((s) => s.id === "geeknews").enabled, true);
});
