// 평가 기준표·작성 스타일 — mini_app/app.py 의 루브릭 규칙과 같은지 검사한다.
const test = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const R = require("../../main/assets/web/rubric.js");

const APP_PY = path.join(__dirname, "../../../../../mini_app/app.py");

test("embedded rubric data is identical to mini_app RUBRIC_JSON", () => {
  const src = fs.readFileSync(APP_PY, "utf8");
  const m = src.match(/RUBRIC_JSON = r"""([\s\S]*?)"""/);
  assert.ok(m, "app.py 에서 RUBRIC_JSON 을 찾지 못했다");
  assert.deepEqual(R.RUBRIC, JSON.parse(m[1]));
});

test("style writing instructions match mini_app STYLE_WRITING", () => {
  const src = fs.readFileSync(APP_PY, "utf8");
  for (const [id, text] of Object.entries(R.STYLE_WRITING)) {
    assert.ok(src.includes(`"${id}": "${text}"`), id);
  }
});

test("columnist preset defaults to the essay genre with both tracks on", () => {
  const s = R.defaultState("columnist_builder");
  assert.equal(s.genre, "essay");
  assert.deepEqual(s.select, R.RUBRIC.genre_presets.essay.default_checked_subcriteria);
  assert.deepEqual(s.write, s.select);
  assert.equal(R.normalizeState(null, "newsletter_curator").genre, "blog");
});

test("legacy checked-only state is migrated to both tracks and unknown ids dropped", () => {
  const s = R.normalizeState({ genre: "report", checked: ["cr_1_core_message", "nope"], fun: ["fun_humor"] });
  assert.deepEqual(s.select, ["cr_1_core_message", "fun_humor"]);
  assert.deepEqual(s.write, ["cr_1_core_message", "fun_humor"]);
});

test("a track left with only fun items is refilled from the genre defaults", () => {
  const s = R.normalizeState({ genre: "essay", select: ["fun_humor"], write: ["cr_1_core_message"] });
  assert.ok(s.select.includes("fun_humor"));
  assert.ok(s.select.includes("ls_1_macro_outline"));
});

test("weights renormalize inside a category when a subcriterion is turned off", () => {
  const s = R.normalizeState({ genre: "essay", select: ["cr_1_core_message", "cr_2_sentence_rhythm"], write: ["cr_1_core_message"] });
  const w = R.weights(s, "select");
  const sub = w.categories.clarity_readability.subweights;
  assert.equal(sub.cr_1_core_message + sub.cr_2_sentence_rhythm, 1);
  assert.equal(w.weight_sum, 1);
  assert.deepEqual(Object.keys(R.weights(s, "write").categories), ["clarity_readability"]);
});

test("toggle_use refuses to switch off the last standard item of a track", () => {
  const s = R.normalizeState({ genre: "essay", select: ["cr_1_core_message"], write: ["cr_1_core_message"] });
  assert.throws(() => R.applyAction(s, { action: "toggle_use", id: "cr_1_core_message", track: "write" }), /작성에 쓰는 항목은 최소 1개/);
  const r = R.applyAction(s, { action: "toggle_use", id: "fun_humor", track: "write" });
  assert.deepEqual(r.state.write, ["cr_1_core_message", "fun_humor"]);
  assert.match(r.message, /유머 감각 작성 켬 · 선별 1 · 작성 1/);
});

test("override and memo actions clamp lengths and can be cleared", () => {
  let s = R.defaultState();
  s = R.applyAction(s, { action: "override", id: "fun_humor", prompt: "x".repeat(700) }).state;
  assert.equal(s.overrides.fun_humor.length, 600);
  s = R.applyAction(s, { action: "override", id: "fun_humor", prompt: "  " }).state;
  assert.equal(s.overrides.fun_humor, undefined);
  s = R.applyAction(s, { action: "memo", memo: "y".repeat(1300) }).state;
  assert.equal(s.memo.length, 1200);
  assert.throws(() => R.applyAction(s, { action: "use_genre", genre: "poem" }), /장르는/);
  assert.throws(() => R.applyAction(s, { action: "override", id: "evil" }), /알 수 없는 항목/);
});

test("rubric prompt carries purpose, overrides, cap rules and the global memo", () => {
  let s = R.normalizeState({ genre: "report", select: ["ep_1_concrete_evidence"], write: ["ep_1_concrete_evidence", "fun_humor"], overrides: { ep_1_concrete_evidence: "숫자 두 개 이상" }, memo: "존댓말 금지" });
  const p = R.rubricPrompt(s, true, "write");
  assert.match(p, /^\[평가 루브릭 v2\.0\.0-calibrated · 통과 기준 89\.0점 · 용도: 초안 작성·자체 채점\]/);
  assert.match(p, /항목 프롬프트\(사용자 지정\): 숫자 두 개 이상/);
  assert.match(p, /상한 규칙:/);
  assert.match(p, /\[선택한 재미\/스타일 — 본문에 반영하며 표준 점수와 별도 검토\]/);
  assert.match(p, /\[전체 추가 지침 — 이 글에서 항상 지킨다\]\n존댓말 금지/);
  assert.match(R.rubricPrompt(s, true, "select"), /용도: 글 선별/);
  s = R.normalizeState({ genre: "essay", select: ["cr_1_core_message"], write: ["cr_1_core_message"] });
  assert.doesNotMatch(R.rubricPrompt(s, false, "write"), /상한 규칙/);
  assert.match(R.rubricPrompt(s, false, "write"), /· 기준: /);
});

test("style writing prompt only appears for styles checked for writing", () => {
  const s = R.defaultState();
  assert.equal(R.styleWritingPrompt(s), "");
  const on = R.applyAction(s, { action: "toggle_use", id: "fun_drip_punchline", track: "write" }).state;
  assert.match(R.styleWritingPrompt(on), /드립력·펀치라인: 설명이나 비유를/);
  const custom = R.applyAction(on, { action: "override", id: "fun_drip_punchline", prompt: "마지막 문단에 반전 한 줄" }).state;
  assert.match(R.styleWritingPrompt(custom), /드립력·펀치라인: 마지막 문단에 반전 한 줄/);
});

test("style review accepts applied only with evidence copied from the draft", () => {
  const s = R.normalizeState({ genre: "essay", select: ["cr_1_core_message"], write: ["cr_1_core_message", "fun_humor", "fun_drip_punchline", "fun_storytelling_hook"] });
  const draft = "첫 문장은 고양이처럼 조용히 들어온다.\n\n둘째 문단이다.";
  const raw = {
    items: {
      fun_humor: { status: "applied", evidence: ["첫 문장은 고양이처럼 조용히 들어온다."], reason: "비유" },
      fun_drip_punchline: { status: "applied", evidence: ["본문에 없는 문장입니다만"], reason: "?" },
      fun_storytelling_hook: { status: "not_applicable", evidence: [], reason: "" },
    },
  };
  const r = R.normalizeStyleReview(s, raw, draft, "", "m1");
  assert.equal(r.fun_humor.status, "applied");
  assert.equal(r.fun_drip_punchline.status, "needs_work");
  assert.match(r.fun_drip_punchline.reason, /찾지 못했습니다/);
  assert.equal(r.fun_storytelling_hook.status, "needs_work");
  assert.equal(R.normalizeStyleReview(s, { nope: 1 }, draft, "", "m").fun_humor.status, "unchecked");
  assert.equal(R.normalizeStyleReview(s, raw, draft, "훅은 빼 주세요", "m").fun_storytelling_hook.status, "not_applicable");
});

test("a repaired draft is accepted only when strictly more styles pass", () => {
  const a = { x: { status: "applied" }, y: { status: "needs_work" } };
  assert.equal(R.acceptRepair(a, { x: { status: "applied" }, y: { status: "applied" } }), true);
  assert.equal(R.acceptRepair(a, { x: { status: "needs_work" }, y: { status: "applied" } }), false);
  assert.equal(R.acceptRepair(a, { x: { status: "applied" }, y: { status: "unchecked" } }), false);
});

test("deterministic evaluation flags tone mixing and lists priority fixes", () => {
  const s = R.normalizeState({ genre: "report", select: R.RUBRIC.genre_presets.report.default_checked_subcriteria, write: R.RUBRIC.genre_presets.report.default_checked_subcriteria });
  const text = "이 글은 중요합니다. 사실상 매우 중요한 일이다.";
  const a = R.evaluate(s, text);
  const b = R.evaluate(s, text);
  assert.deepEqual(a, b);
  assert.equal(a.signals.tone_mixed, true);
  assert.equal(a.category_scores.audience_conciseness.subcriteria.ac_1_tone_consistency.score, 45);
  assert.equal(a.category_scores.evidence_persuasiveness.subcriteria.ep_1_concrete_evidence.score, 40);
  assert.equal(a.verdict, "FAIL");
  assert.equal(a.priority_fixes.length, 3);
  const good = R.evaluate(R.defaultState(), "2024년 3월 쿠팡은 물류센터 37곳 중 12곳을 자동화했다. 그러나 오분류는 50% 줄었다.\n\n따라서 현장은 바뀌었다.\n\n하지만 비용은 3배였다.\n\n결국 관리자는 판단을 바꿨다.\n\n예를 들어 야간조는 2명이 줄었다.");
  assert.ok(good.standard_total_score > a.standard_total_score);
});

test("settings view exposes per-item tracks, weights and counts", () => {
  const v = R.view(R.defaultState());
  assert.equal(v.categories.length, 4);
  assert.equal(v.fun_criteria.length, 4);
  assert.equal(v.counts.select, R.RUBRIC.genre_presets.essay.default_checked_subcriteria.length);
  assert.ok(v.fun_criteria.find((f) => f.id === "fun_storytelling_hook").recommended);
  assert.deepEqual(R.criteriaDefinitions(R.defaultState()).map((d) => d.id), R.defaultState().select);
});
