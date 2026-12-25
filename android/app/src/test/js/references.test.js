// 초안 출처·짧은 인용 분리(mini_app/app.py draft_references · draft_attachment_text · decorate_draft 이식) 테스트.
const test = require("node:test");
const assert = require("node:assert/strict");
const core = require("../../main/assets/web/core.js");

const BODY = "2024년 3월 쿠팡 물류센터 37곳 중 12곳이 야간 분류를 자동화했다.\n현장 관리자 김민수 씨는   \"오분류가 절반으로 줄었다\"고 말했다.";

function material(facts, extra) {
  return Object.assign({ title: "야간 분류", url: "https://news.example/a", body: BODY, analysis: { facts } }, extra || {});
}

test("draftReferences keeps only quotes found verbatim in the source", () => {
  const refs = core.draftReferences(material([{ quote: "오분류가 절반으로 줄었다" }, { quote: "생산성이 세 배 올랐다" }]));
  assert.deepEqual(refs.quotes, ["오분류가 절반으로 줄었다"]);
});

test("draftReferences matches across source whitespace and line breaks", () => {
  const refs = core.draftReferences(material([{ quote: "자동화했다. 현장 관리자 김민수 씨는 \"오분류가" }]));
  assert.deepEqual(refs.quotes, ["자동화했다. 현장 관리자 김민수 씨는 \"오분류가"]);
});

test("draftReferences shortens to eight words and 48 characters", () => {
  const refs = core.draftReferences(material([{ quote: "2024년 3월 쿠팡 물류센터 37곳 중 12곳이 야간 분류를 자동화했다." }]));
  assert.deepEqual(refs.quotes, ["2024년 3월 쿠팡 물류센터 37곳 중 12곳이 야간"]);
  assert.ok(BODY.replace(/\s+/g, " ").includes(refs.quotes[0]));
});

test("draftReferences prefers source_quote, dedupes and stops at two", () => {
  const refs = core.draftReferences(material([
    { source_quote: "야간 분류를 자동화했다", quote: "없는 말" },
    { quote: "야간 분류를 자동화했다" },
    { quote: "현장 관리자 김민수 씨는" },
    { quote: "쿠팡 물류센터" },
  ]));
  assert.deepEqual(refs.quotes, ["야간 분류를 자동화했다", "현장 관리자 김민수 씨는"]);
});

test("draftReferences drops non-http source URLs and falls back to the title", () => {
  const refs = core.draftReferences(material([], { url: "javascript:alert(1)", source_title: "원문 제목" }));
  assert.equal(refs.url, "");
  assert.equal(refs.title, "원문 제목");
  assert.deepEqual(core.draftReferences({}), { title: "원자료", url: "", quotes: [] });
});

test("attachment text follows the source and quote toggles", () => {
  const refs = { title: "원문", url: "https://news.example/a", quotes: ["가", "나"] };
  assert.equal(core.draftAttachmentText(refs, { source: false, quotes: false }), "");
  assert.equal(core.draftAttachmentText(refs, { source: true, quotes: false }), "출처: 원문 — https://news.example/a");
  assert.equal(core.draftAttachmentText(refs, { source: false, quotes: true }), "원문 발췌: “가” / “나”\n— 원문");
  assert.equal(core.draftAttachmentText(refs, { source: true, quotes: true }), "출처: 원문 — https://news.example/a\n원문 발췌: “가” / “나”");
  assert.equal(core.draftAttachmentText({ title: "t", url: "", quotes: [] }, { source: true, quotes: true }), "");
});

test("decorateDraft composes content from saved references and display", () => {
  const draft = { draft_id: "D", content: "본문", references: { title: "원문", url: "https://x.example/", quotes: ["가"] }, display: { source: true, quotes: false } };
  const d = core.decorateDraft(draft, material([{ quote: "쿠팡 물류센터" }]));
  assert.equal(d.attachment_text, "출처: 원문 — https://x.example/");
  assert.equal(d.composed_content, "본문\n\n출처: 원문 — https://x.example/");
  assert.equal(core.decorateDraft(Object.assign({}, draft, { display: null })).composed_content, "본문");
});

test("decorateDraft derives references from the material only when none were saved", () => {
  const d = core.decorateDraft({ draft_id: "D", content: "본문", references: null, display: { source: false, quotes: true } }, material([{ quote: "쿠팡 물류센터" }]));
  assert.deepEqual(d.references.quotes, ["쿠팡 물류센터"]);
  assert.equal(d.composed_content, "본문\n\n원문 발췌: “쿠팡 물류센터”\n— 야간 분류");
});

test("publication fingerprint changes when the display toggles change", () => {
  const s = core.defaultSettings();
  const base = { draft_id: "D", revision_id: "R", title: "t", content: "본문", references: { title: "원문", url: "https://x.example/", quotes: [] } };
  const off = core.decorateDraft(Object.assign({}, base, { display: { source: false, quotes: false } }));
  const on = core.decorateDraft(Object.assign({}, base, { display: { source: true, quotes: false } }));
  assert.notEqual(core.publicationFingerprint(off, s), core.publicationFingerprint(on, s));
  assert.equal(core.publicationFingerprint(off, s), core.publicationFingerprint(base, s));
});
