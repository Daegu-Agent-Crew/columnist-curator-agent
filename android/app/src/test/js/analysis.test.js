// 분석 응답 파싱·검증, 주장-원문 대조(check_claim_sources 이식) 테스트.
const test = require("node:test");
const assert = require("node:assert/strict");
const core = require("../../main/assets/web/core.js");

const SOURCE =
  "2024년 3월 쿠팡 물류센터 37곳 중 12곳이 야간 분류를 자동화했다. 현장 관리자 김민수 씨는 \"오분류가 절반으로 줄었다\"고 말했다.";

const STYLES = ["measurement_gap", "field_case", "decision_rule"];

function rawBrief(overrides = {}) {
  return Object.assign(
    {
      decision: "ADOPT",
      reason: "실명·시기·수치가 있는 현장 사례",
      title: "야간 분류 자동화 37곳 중 12곳",
      summary: "쿠팡 물류센터 일부가 야간 분류를 자동화했고 오분류가 줄었다는 현장 증언이 있다.",
      facts: [{ person: "김민수", event_name: "야간 분류 자동화", period: "2024년 3월", figure: "37곳 중 12곳", quote: "오분류가 절반으로 줄었다" }],
      claims: [
        { text: "37곳 중 12곳이 자동화했다", status: "verified", source_quote: "37곳 중 12곳이 야간 분류를 자동화했다", evidence: [0] },
      ],
      angles: [{ id: 1, key: "field_case", title: "현장 증언", gist: "관리자 증언에서 출발" }],
      counterargument: { text: "표본이 한 회사뿐이다", coverage: "engaged" },
      questions: ["직접 본 오분류는?", "야간 인력은?", "비용은?"],
    },
    overrides,
  );
}

test("parseModelJson strips a markdown code fence", () => {
  assert.deepEqual(core.parseModelJson('```json\n{"a": 1}\n```'), { a: 1 });
});

test("parseModelJson extracts an object surrounded by prose", () => {
  assert.deepEqual(core.parseModelJson('결과입니다: {"a": [1, 2]} 끝'), { a: [1, 2] });
});

test("parseModelJson raises a BriefError for truncated JSON", () => {
  assert.throws(() => core.parseModelJson('{"summary": "잘린'), core.BriefError);
});

test("normalizeAnalysis keeps a valid ADOPT brief and pads angles to three", () => {
  const brief = core.normalizeAnalysis(rawBrief(), { source: SOURCE, url: "https://n.example/a", angleStyles: STYLES });
  assert.equal(brief.decision, "ADOPT");
  assert.equal(brief.angles.length, 3);
  assert.deepEqual(brief.angles.map((a) => a.id), [1, 2, 3]);
  assert.equal(brief.angles[1].key, "field_case"); // 두 번째 자리는 스타일 목록 순서로 채운다
  assert.equal(brief.facts[0].source_url, "https://n.example/a");
});

test("normalizeAnalysis replaces an unknown angle key with the preset style", () => {
  const brief = core.normalizeAnalysis(rawBrief({ angles: [{ key: "made_up", title: "t" }] }), {
    source: SOURCE,
    angleStyles: STYLES,
  });
  assert.equal(brief.angles[0].key, "measurement_gap");
});

test("normalizeAnalysis rejects an ADOPT brief without a summary", () => {
  assert.throws(
    () => core.normalizeAnalysis(rawBrief({ summary: "  " }), { source: SOURCE, angleStyles: STYLES }),
    (err) => err instanceof core.BriefError && /요약/.test(err.message),
  );
});

test("normalizeAnalysis rejects an unknown decision", () => {
  assert.throws(
    () => core.normalizeAnalysis(rawBrief({ decision: "MAYBE" }), { source: SOURCE, angleStyles: STYLES }),
    core.BriefError,
  );
});

test("normalizeAnalysis accepts a silent decision without angles", () => {
  const brief = core.normalizeAnalysis({ decision: "SILENT_CONSTITUTION", reason: "근거 없음" }, {
    source: SOURCE,
    angleStyles: STYLES,
  });
  assert.equal(brief.decision, "SILENT_CONSTITUTION");
  assert.equal(brief.reason, "근거 없음");
});

test("claim whose quote is in the source is marked quote_found", () => {
  const [claim] = core.checkClaimSources(rawBrief().claims, [], SOURCE);
  assert.equal(claim.source_check.status, "quote_found");
});

test("claim with a quote the source does not contain needs review", () => {
  const [claim] = core.checkClaimSources([{ text: "자동화가 확대됐다", source_quote: "전국 모든 센터가 자동화했다" }], [], SOURCE);
  assert.equal(claim.source_check.status, "needs_review");
  assert.match(claim.source_check.reason, /찾지 못했습니다/);
});

test("claim with a number missing from its quote needs review", () => {
  const [claim] = core.checkClaimSources(
    [{ text: "오분류가 80% 줄었다", source_quote: "오분류가 절반으로 줄었다" }],
    [],
    SOURCE,
  );
  assert.equal(claim.source_check.status, "needs_review");
  assert.deepEqual(claim.source_check.unmatched_numbers, ["80%"]);
});

test("claim quote matching tolerates literal \\n and spacing differences", () => {
  const [claim] = core.checkClaimSources(
    [{ text: "12곳", source_quote: "37곳 중\\n12곳이   야간 분류를" }],
    [],
    SOURCE,
  );
  assert.equal(claim.source_check.status, "quote_found");
});

test("claim falls back to fact quotes referenced by evidence index", () => {
  const facts = [{ quote: "오분류가 절반으로 줄었다" }];
  const [claim] = core.checkClaimSources([{ text: "오분류가 줄었다", evidence: [0] }], facts, SOURCE);
  assert.equal(claim.source_check.status, "quote_found");
});
