// 기발행 원장 n-gram 유사도 게이트(mini_app/app.py similarity_match · phase1_gate 3단계 이식) 대조 테스트.
// 기대값은 원본 Python 함수를 그대로 실행해 만든 fixtures/similarity-golden.json(scripts/similarity-golden.py).
const test = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const { execFileSync } = require("node:child_process");
const S = require("../../main/assets/web/similarity.js");

const FIXTURE = path.join(__dirname, "fixtures", "similarity-golden.json");
const golden = JSON.parse(fs.readFileSync(FIXTURE, "utf8"));
const GENERATOR = path.join(__dirname, "../../../../scripts/similarity-golden.py");

// Android 원장 id 는 slug 다(원본은 POST-해시). 원본 출력의 id 를 slug 로 바꿔 대조한다.
const toSlug = (value) => JSON.parse(JSON.stringify(value).replace(/POST-[0-9a-f]{12}/g, (id) => golden.post_ids[id]));
const androidPubs = golden.publications.map((r, i) => ({
  slug: r.draft_id, draft_id: "D-" + i, title: r.title, summary: r.summary, tags: r.tags,
  source_url: r.source_url, published_at: r.published_at, target: r.target,
}));

test("fixture still matches the original mini_app functions when Python is available", (t) => {
  let fresh;
  try {
    fresh = execFileSync("python3", [GENERATOR], { encoding: "utf8", stdio: ["ignore", "pipe", "pipe"] });
  } catch (e) {
    t.skip("python3 또는 원본 mini_app 을 실행할 수 없음: " + String(e.message).split("\n")[0]);
    return;
  }
  assert.deepEqual(JSON.parse(fresh), golden);
});

test("normalisation and content tokens match the original, including unicode edge cases", () => {
  for (const c of golden.norm) {
    assert.equal(S.normalize(c.text), c.norm, JSON.stringify(c.text));
    assert.deepEqual([...S.contentTokens(c.text)].sort(), c.tokens.slice().sort(), JSON.stringify(c.text));
  }
});

test("text similarity matches the original score exactly", () => {
  for (const c of golden.text) assert.equal(S.textSimilarity(c.a, c.b), c.score, `${c.a} / ${c.b}`);
});

test("single ledger comparisons match rule, scores, overlap and reason", () => {
  for (const c of golden.match) {
    assert.deepEqual(S.similarityMatch(c.article, c.entry, c.threshold), c.result, c.article.title);
    assert.equal(S.similarityReason(c.result), c.reason);
  }
});

test("ledger ranking order matches the original stable sort", () => {
  for (const c of golden.ranking) assert.deepEqual(S.ledgerSimilarity(c.article, golden.ledger, 2), c.rows, c.article.title);
});

test("publication gate blocks or passes exactly like the original phase-1 ledger step", () => {
  for (const c of golden.gate) {
    const gate = S.publicationGate({ title: c.title, body: c.body }, androidPubs, c.threshold);
    const label = `${c.title.slice(0, 30)} (t=${c.threshold})`;
    assert.deepEqual(S.publicationLedger(androidPubs, c.title).map((e) => e.id), c.ledger_ids, label);
    assert.equal(!gate.proceed, c.blocked, label);
    assert.equal(gate.reason, toSlug(c.reason), label);
    assert.deepEqual(gate.detail, toSlug(c.detail), label);
  }
});

test("ledger summary is the whitespace-collapsed first 400 characters of the published body", () => {
  for (const c of golden.summary) assert.equal(S.publicationSummary(c.body), c.summary);
});

test("an empty ledger never blocks", () => {
  assert.deepEqual(S.publicationGate({ title: "무엇이든", body: "본문" }, [], 2), { proceed: true, reason: "", detail: { boundary: [] } });
});

test("rounding follows Python, including exact half-way values", () => {
  for (const c of golden.rounding) {
    assert.equal(S.pyRound(c.x, 6), c.r6, String(c.x));
    assert.equal(S.pyFixed(c.x, 2), c.f2, String(c.x));
  }
});
