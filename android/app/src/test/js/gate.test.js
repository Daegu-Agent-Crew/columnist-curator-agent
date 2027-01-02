// 결정론 게이트(src/gates/linter.py · pre_filter.py 이식) 테스트. 실행: node --test android/app/src/test/js
const test = require("node:test");
const assert = require("node:assert/strict");
const core = require("../../main/assets/web/core.js");

const EVIDENCE_TEXT =
  "2024년 서울대 연구진은 물류 현장 37곳을 조사했다. 자동 분류기를 들인 창고의 오류율은 12% 줄었다.";

test("lint finds year, figure and organisation evidence", () => {
  const rep = core.lint(EVIDENCE_TEXT, []);
  assert.ok(rep.years.includes("2024년"));
  assert.ok(rep.figures.some((f) => f.startsWith("12")));
  assert.ok(rep.orgs.includes("연구진"));
  assert.equal(rep.hasEvidence, true);
  assert.equal(rep.evidenceStrength, 3);
});

test("lint without any figure has no evidence even with an organisation", () => {
  // "2023년" 은 Python 규칙에서도 수치로 잡히므로 연도 없는 문장으로 확인한다.
  const rep = core.lint("올해 이후 OpenAI 도 변화를 이야기한다.", []);
  assert.deepEqual(rep.figures, []);
  assert.ok(rep.orgs.includes("OpenAI"));
  assert.equal(rep.hasEvidence, false);
});

test("lint counts contrast phrase separately from banned phrases", () => {
  const rep = core.lint("이건 도구가 아니라 습관이다. 실패가 아니라 실험이다. 혁신적인 변화다.", [
    "가 아니라",
    "혁신적인",
  ]);
  assert.equal(rep.contrastCount, 2);
  assert.deepEqual(rep.bannedHits, ["혁신적인"]);
  assert.deepEqual(rep.hypeHits, ["혁신적인"]);
});

test("gate proceeds on evidenced, clean material", () => {
  const res = core.preFilter({ title: "창고 자동화", body: EVIDENCE_TEXT, url: "https://a.example/1" }, {
    bannedPhrases: [],
    existing: [],
  });
  assert.equal(res.verdict, "PROCEED");
  assert.equal(res.proceed, true);
});

test("gate silences a material whose URL is already stored", () => {
  const res = core.preFilter({ title: "x", body: EVIDENCE_TEXT, url: "https://a.example/1/" }, {
    bannedPhrases: [],
    existing: [{ id: "m1", url: "https://a.example/1", contentHash: "other" }],
  });
  assert.equal(res.verdict, "SILENT_DUPLICATE");
  assert.equal(res.details.matched, "m1");
});

test("gate silences identical text pasted twice by content hash", () => {
  const material = { title: "같은 글", body: EVIDENCE_TEXT, url: "" };
  const hash = core.contentHash(material);
  const res = core.preFilter(material, { bannedPhrases: [], existing: [{ id: "m9", url: "", contentHash: hash }] });
  assert.equal(res.verdict, "SILENT_DUPLICATE");
  assert.equal(res.details.by, "content_hash");
});

test("gate names missing evidence kinds when no figure exists", () => {
  const res = core.preFilter({ title: "생각", body: "요즘 모두가 자동화를 말한다. 방향이 중요하다." }, {
    bannedPhrases: [],
    existing: [],
  });
  assert.equal(res.verdict, "SILENT_CONSTITUTION");
  assert.match(res.reason, /수치/);
  assert.match(res.reason, /시기/);
});

test("gate lets qualitative material through when evidence is not required", () => {
  const res = core.preFilter({ title: "생각", body: "요즘 모두가 자동화를 말한다. 방향이 중요하다." }, {
    bannedPhrases: [],
    existing: [],
    requireEvidence: false,
  });
  assert.equal(res.verdict, "PROCEED");
});

test("gate rejects cliche-heavy text with weak evidence", () => {
  const body = "코닥과 노키아를 보라. 매출이 30% 줄었다는 말도 있다.";
  const res = core.preFilter({ title: "몰락", body }, { bannedPhrases: [], existing: [], requireEvidence: false });
  assert.equal(res.verdict, "SILENT_CONSTITUTION");
  assert.match(res.reason, /클리셰/);
});

test("content hash is stable and prefixed like the Python gate", () => {
  const h = core.contentHash({ title: "a", body: "b" });
  // WebView 에는 동기 SHA-256 이 없어 core.js 가 직접 구현한다 → Node crypto 로 교차 확인.
  const expected = require("node:crypto").createHash("sha256").update(" 한글 제목\n본문 😀 ".trim(), "utf8").digest("hex");
  assert.equal(core.contentHash({ title: " 한글 제목", body: "본문 😀 " }), "sha256:" + expected.slice(0, 32));
  assert.match(h, /^sha256:[0-9a-f]{32}$/);
});
