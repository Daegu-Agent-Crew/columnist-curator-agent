// 화면 조각(panels.js) — 원본 문구·버튼 상태·이스케이프를 검사한다.
const test = require("node:test");
const assert = require("node:assert/strict");
const P = require("../../main/assets/web/panels.js");
const R = require("../../main/assets/web/rubric.js");

test("job panel shows chunk progress, cancel while running and export afterwards", () => {
  const running = P.jobPanelHtml({ job_id: "J1", run_id: "J1", status: "running", read: 3, total: 9, progress: "원문 3/9구간 확인" });
  assert.match(running, /원문 3\/9구간/);
  assert.match(running, /<progress class="jobbar" max="100" value="33"/);
  assert.match(running, /data-action="cancel-analysis" data-value="J1">분석 취소</);
  assert.doesNotMatch(running, /JSON 기록 내려받기/);
  const done = P.jobPanelHtml({ job_id: "J1", run_id: "J1", status: "cancelled", read: 3, total: 9, progress: "분석을 취소했습니다." });
  assert.match(done, /분석 취소됨/);
  assert.match(done, /data-action="export-run" data-value="J1">JSON 기록 내려받기</);
  assert.equal(P.jobPanelHtml(null), "");
});

test("brief panel escapes model text and shows coverage, checks and criteria names", () => {
  const m = {
    source_title: "원제",
    analysis_meta: { chars: 7000, chunks: 2, chunks_read: 2, model: "m" },
    material_brief: {
      summary: "<script>x</script>", recommendation: "hold", reason: "기준 미달", source_kind: "뉴스·보고서",
      materials: [{ title: "t", kind: "수치", content: "c", source_quote: "q", chunk_id: 1, caveat: "주의", source_check: { status: "needs_review", reason: "인용 구절에서 확인되지 않은 수치: 30%" } }],
      criteria: [{ criterion_id: "ep_1_concrete_evidence", result: "needs_work", reason: "수치 없음" }],
      limitations: ["자막 일부"], part_notes: [{ chunk_id: 0, summary: "a" }, { chunk_id: 1, summary: "b" }], source_review_count: 1,
    },
  };
  const html = P.briefHtml(m);
  assert.ok(!html.includes("<script>x"));
  assert.match(html, /현재 기준에서 보류 · 기준 미달/);
  assert.match(html, /2\/2구간 모두 읽음/);
  assert.match(html, /원문 확인 필요 · 구간 2 — 인용 구절에서 확인되지 않은 수치: 30%/);
  assert.match(html, /보완 필요<\/span> <b>구체적 수치·사례·출처 제시<\/b>/);
  assert.match(html, /구간 1 · a/);
  assert.match(html, /한계/);
});

test("enrichment panel disables draft application without drafts and labels candidates", () => {
  const state = { version: 2, messages: [{ role: "assistant", text: "답", at: "2026-12-22T00:00:00Z" }], candidates: [{ id: "c1", kind: "ai_note", title: "q", body: "b", note: "AI 해석", accepted: false }, { id: "c2", kind: "source", title: "s", url: "https://e.example", body: "x", note: "n", accepted: true }] };
  const html = P.enrichmentHtml({ supplements: [{ id: "c2" }] }, state, { message: "<b>", kind: "experience" }, [], false, "", true);
  assert.match(html, /<details class="sourcefold enrichment" id="enrichmentPanel" open>/);
  assert.match(html, /1개 반영/);
  assert.match(html, /AI 제안 · 사실 검증 전 · 보강 후보/);
  assert.match(html, /추가 출처 · 반영됨/);
  assert.match(html, /data-enrich-draft="c1" disabled/);
  assert.match(html, /data-enrich-apply="c2" data-mode="remove">자료에서 빼기/);
  assert.match(html, /&lt;b&gt;<\/textarea>/);
  assert.match(html, /<option value="experience" selected>/);
  assert.match(html, /질문 없이 자료만 보내면 AI 호출 없이/);
  const busy = P.enrichmentHtml({}, state, {}, [{ draft_id: "D1" }, { draft_id: "D2" }], true, "", false);
  assert.match(busy, /처리 중…/);
  assert.match(busy, /id="enrichDraft"/);
});

test("draft score panel separates the rule score from the style review", () => {
  const html = P.draftScoreHtml({ score: { total: 84.25, verdict: "FAIL", threshold: 89, priority_fixes: ["cr_1: 첫 문장"], fun_scores: { fun_humor: { name: "유머 감각", status: "needs_work", reason: "약함", evidence: [] } }, style_review: { repair_attempted: true, repair_used: false } } });
  assert.match(html, /루브릭 FAIL 84\.3/);
  assert.match(html, /통과 기준 89\.0/);
  assert.match(html, /재미나 사실 정확성을 보장하는 점수가 아닙니다/);
  assert.match(html, /보완 필요<\/span> <b>유머 감각<\/b>/);
  assert.match(html, /원래 본문을 유지했습니다/);
  assert.equal(P.draftScoreHtml(null), "");
});

test("rubric settings expose genre chips, two-track toggles and an override editor", () => {
  const html = P.rubricSettingsHtml(R.view(R.defaultState()), "fun_humor");
  assert.match(html, /data-genre="essay" aria-pressed="true">에세이·칼럼/);
  assert.match(html, /data-use-id="cr_1_core_message" data-use-track="select" aria-pressed="true">선별/);
  assert.match(html, /data-use-id="fun_humor" data-use-track="write" aria-pressed="false">작성/);
  assert.match(html, /data-rubric-prompt="fun_humor"/);
  assert.match(html, /id="rubricMemo"/);
});

test("sources panel lists toggles, the last run and links duplicates to materials", () => {
  const html = P.sourcesHtml({
    sources: [{ id: "geeknews", name: "GeekNews", type: "rss", url: "https://news.hada.io/rss/news", enabled: true, limit: 5 }],
    last_run: { at: "2026-12-22T00:00:00Z", message: "신규 1건 · 중복 1건 · 오류 0건", sources: [{ name: "GeekNews", fetched: 2, new: 1, duplicates: 1, error: "" }], new: [{ material_id: "M1", title: "새 글", url: "u", summary_only: true }], duplicates: [{ title: "옛 글", material_id: "M0", location: "글감 목록에 있음" }, { title: "본 글", material_id: null, location: "수집 기록에만 있음" }] },
  }, false, "");
  assert.match(html, /data-source-toggle="geeknews" checked/);
  assert.match(html, /지금 가져오기/);
  assert.match(html, /data-open-material="M1"/);
  assert.match(html, /요약만 확보/);
  assert.match(html, /data-open-material="M0"/);
  assert.match(html, /본 글 · 수집 기록에만 있음/);
  assert.match(P.sourcesHtml({ sources: [], last_run: {} }, true, "진행"), /가져오는 중…/);
});

test("backup import summary says what was added, skipped and never imported", () => {
  assert.equal(
    P.importSummaryText({ materials: 2, drafts: 1, revisions: 3, publications: 1, docs: 4, settings: true, skipped: 5, dropped_secret_keys: 2 }),
    "백업을 가져왔습니다: 글감 2 · 초안 1(버전 3) · 발행 기록 1 · 대화·실행 기록 4 · 설정 · 이미 같은 항목 5개 건너뜀 · 키처럼 보이는 설정 2개 제외",
  );
  assert.equal(P.importSummaryText({ materials: 0, drafts: 0, revisions: 0, publications: 0, docs: 0, settings: false, skipped: 3, dropped_secret_keys: 0 }),
    "새로 가져올 항목이 없습니다 · 이미 같은 항목 3개 건너뜀");
});
