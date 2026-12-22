// 분석·초안·다시 쓰기 프롬프트 테스트 — 편집 설정과 원문 전체가 실제로 모델에 전달되는지 확인한다.
const test = require("node:test");
const assert = require("node:assert/strict");
const core = require("../../main/assets/web/core.js");

const settings = core.defaultSettings();

test("default settings mirror the columnist_builder preset", () => {
  assert.equal(settings.audience, "AI 자동화로 일하는 1인 개발자·기획자");
  assert.deepEqual(settings.angleStyles, ["measurement_gap", "field_case", "decision_rule"]);
  assert.ok(settings.bannedPhrases.includes("게임체인저"));
  assert.equal(settings.requireEvidence, true);
  assert.equal(settings.repo, "Daegu-Agent-Crew/columnist-curator-agent");
});

test("analysis prompt carries the whole source up to the 120,000 character cap", () => {
  const tail = "마지막문장표지";
  const body = "가".repeat(50000) + tail;
  const prompt = core.buildAnalysisPrompt({ title: "긴 글", body, url: "" }, settings, []);
  assert.ok(prompt.includes(tail), "Python 빠른 분석의 3,500자 절단을 따르지 않는다");
  const huge = core.buildAnalysisPrompt({ title: "t", body: "나".repeat(130000) + tail }, settings, []);
  assert.ok(!huge.includes(tail));
  assert.ok(huge.includes("120,000자"));
});

test("analysis prompt lists published ledger entries for duplicate judgement", () => {
  const prompt = core.buildAnalysisPrompt({ title: "t", body: "b" }, settings, [
    { slug: "2026-12-01-ai", title: "이미 쓴 글", draft_id: "d1" },
  ]);
  assert.match(prompt, /이미 쓴 글/);
  assert.match(prompt, /SILENT_DUPLICATE/);
});

test("analysis prompt switches the evidence rule off for qualitative presets", () => {
  const prompt = core.buildAnalysisPrompt({ title: "t", body: "b" }, Object.assign({}, settings, { requireEvidence: false }), []);
  assert.match(prompt, /수치·시기가 없다는 이유만으로 제외하지 않는다/);
});

test("draft prompt marks unverified claims and includes rules, angle and note", () => {
  const material = {
    title: "야간 분류",
    url: "https://n.example/a",
    body: "37곳 중 12곳이 야간 분류를 자동화했다.",
    analysis: {
      facts: [{ person: "김민수", period: "2024년", figure: "12곳", quote: "", event_name: "", source_url: "" }],
      claims: [
        { text: "12곳이 자동화", source_quote: "37곳 중 12곳이 야간 분류를 자동화했다" },
        { text: "비용이 30% 줄었다", source_quote: "" },
      ],
      counterargument: { text: "한 회사 사례뿐", coverage: "engaged" },
      questions: ["q1", "q2", "q3"],
      angles: [{ id: 2, key: "field_case", title: "현장 증언", gist: "관리자 말에서 출발" }],
    },
  };
  const prompt = core.buildDraftPrompt(material, 2, "내 경험: 창고 야간조 3개월", settings);
  assert.match(prompt, /\[근거 구절 찾음\] 12곳이 자동화/);
  assert.match(prompt, /\[원문 확인 필요\] 비용이 30% 줄었다/);
  assert.match(prompt, /field_case — 현장 증언: 관리자 말에서 출발/);
  assert.match(prompt, /창고 야간조 3개월/);
  assert.match(prompt, /첫 문단에서 가장 날카로운 핵심 주장/);
  assert.match(prompt, /37곳 중 12곳이 야간 분류를 자동화했다\./);
});

test("revision prompt includes the current body and the instruction", () => {
  const prompt = core.buildRevisionPrompt("현재 본문", "두 번째 문단을 줄여 줘", settings);
  assert.match(prompt, /현재 본문/);
  assert.match(prompt, /두 번째 문단을 줄여 줘/);
});

test("revision prompt without an instruction rewrites with current settings", () => {
  const prompt = core.buildRevisionPrompt("현재 본문", "  ", settings);
  assert.match(prompt, /현재 편집 설정으로 다시/);
});

test("cleanDraft drops a leading title line and code fences", () => {
  assert.equal(core.cleanDraft("```\n# 제목\n\n첫 문단.\n\n둘째 문단.\n```"), "첫 문단.\n\n둘째 문단.");
});

test("lintPackText flags banned phrases and contrast overuse in a draft", () => {
  const problems = core.lintPackText("A가 아니라 B. C가 아니라 D. E가 아니라 F. 게임체인저다.", settings.bannedPhrases);
  assert.ok(problems.some((p) => p.includes("게임체인저")));
  assert.ok(problems.some((p) => p.includes("대비 구문 과다(3회)")));
});
