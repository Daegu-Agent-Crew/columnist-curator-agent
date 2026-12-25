// 데스크 화면 규칙(상태 표기·필터·20개 페이지·화면 이동) 테스트.
// 원본: mini_app/index.html statusOf · FILTERS · pageItems · rowHtml · openDetail · openDraft · goDesk · data-stat.
const test = require("node:test");
const assert = require("node:assert/strict");
const desk = require("../../main/assets/web/desk.js");

function mats(n, status = "new") {
  return Array.from({ length: n }, (_, i) => ({ id: "M-" + (i + 1), title: "글감 " + (i + 1), status, added_at: "2026-12-22T00:00:00Z" }));
}

// ------------------------------------------------------------------ 상태 표기
test("Android 상태를 원본 상태 키·문구·색조로 옮긴다", () => {
  assert.deepEqual(desk.statusOf({ status: "new" }), { key: "pending", ko: "분석 대기", tone: "" });
  assert.deepEqual(desk.statusOf({ status: "analyzed" }), { key: "ready", ko: "글쓰기 자료 준비", tone: "tone-good" });
  assert.deepEqual(desk.statusOf({ status: "drafted" }), { key: "approved", ko: "채택", tone: "tone-good" });
  assert.deepEqual(desk.statusOf({ status: "held" }), { key: "temp", ko: "보류", tone: "tone-mute" });
  assert.deepEqual(desk.statusOf({ status: "rejected" }), { key: "perm", ko: "앞으로 빼기", tone: "tone-mute" });
});

test("게이트·AI 보류는 판정 세부값으로 원본 건너뜀 분류를 고른다", () => {
  assert.equal(desk.statusOf({ status: "filtered", gate: { verdict: "SILENT_CONSTITUTION" } }).key, "con");
  assert.equal(desk.statusOf({ status: "filtered", gate: { verdict: "SILENT_CONSTITUTION" } }).ko, "현재 기준에서 보류");
  assert.equal(desk.statusOf({ status: "silent", analysis: { decision: "SILENT_DUPLICATE" } }).ko, "이미 쓴 이야기");
  assert.equal(desk.statusOf({ status: "silent", analysis: { decision: "SILENT_REJECTED" } }).key, "rej");
  assert.equal(desk.statusOf({ status: "silent", analysis: { decision: "SILENT" } }).key, "con");
});

// ------------------------------------------------------------------ 필터
test("필터 메뉴는 원본 순서·문구를 쓰고 상태별 개수를 센다", () => {
  assert.deepEqual(desk.FILTERS.map((f) => f[0]), ["all", "pending", "ready", "approved", "dup", "con", "rej", "temp", "perm", "invalidated"]);
  const items = [...mats(3, "new"), ...mats(2, "analyzed"), { status: "held" }];
  const counts = desk.filterCounts(items);
  assert.equal(counts.all, 6);
  assert.equal(counts.pending, 3);
  assert.equal(counts.ready, 2);
  assert.equal(counts.temp, 1);
  assert.equal(counts.perm || 0, 0);
});

test("filterItems 는 선택한 상태만 남기고 all 은 전부 둔다", () => {
  const items = [...mats(3, "new"), ...mats(2, "drafted")];
  assert.equal(desk.filterItems(items, "all").length, 5);
  assert.equal(desk.filterItems(items, "approved").length, 2);
  assert.equal(desk.filterItems(items, "perm").length, 0);
  assert.equal(desk.filterKo("ready"), "글쓰기 자료 준비");
  assert.equal(desk.filterKo("nope"), "전체");
});

// ------------------------------------------------------------------ 페이지
test("paginate 는 20개씩 자르고 범위 밖 페이지를 끝으로 당긴다", () => {
  const list = mats(45);
  const p1 = desk.paginate(list, 1);
  assert.equal(desk.PAGE_SIZE, 20);
  assert.equal(p1.items.length, 20);
  assert.deepEqual([p1.page, p1.pages, p1.start, p1.end, p1.total], [1, 3, 1, 20, 45]);
  const p3 = desk.paginate(list, 3);
  assert.deepEqual(p3.items.map((m) => m.id), ["M-41", "M-42", "M-43", "M-44", "M-45"]);
  assert.equal(desk.paginate(list, 99).page, 3);
  assert.equal(desk.paginate(list, 0).page, 1);
  const empty = desk.paginate([], 4);
  assert.deepEqual([empty.page, empty.pages, empty.start, empty.end, empty.items.length], [1, 1, 0, 0, 0]);
});

test("pagerHtml 은 원본 문구로 범위를 보이고 첫·끝에서 이전·다음을 막는다", () => {
  const html = desk.pagerHtml("inbox", desk.paginate(mats(45), 1));
  assert.match(html, /전체 45개 · 1–20개/);
  assert.match(html, /1 \/ 3/);
  assert.match(html, /data-list-page="inbox" data-page="0" aria-label="이전 페이지" disabled/);
  assert.match(html, /data-list-page="inbox" data-page="2" aria-label="다음 페이지">/);
  const last = desk.pagerHtml("drafts", desk.paginate(mats(45), 3));
  assert.match(last, /전체 45개 · 41–45개/);
  assert.match(last, /data-page="4" aria-label="다음 페이지" disabled/);
});

test("pageOfIndex 는 목록 위치가 들어 있는 페이지를 돌려준다", () => {
  assert.equal(desk.pageOfIndex(0), 1);
  assert.equal(desk.pageOfIndex(19), 1);
  assert.equal(desk.pageOfIndex(20), 2);
  assert.equal(desk.pageOfIndex(-1), 1);
});

// ------------------------------------------------------------------ 목록 줄
test("rowHtml 은 분류·상태 칩·한국 시간·제목을 원본 줄 구조로 만들고 이스케이프한다", () => {
  const html = desk.rowHtml({ id: "M-1", title: "<b>AI</b> 연구", status: "analyzed", added_at: "2026-12-21T15:30:00Z" });
  assert.match(html, /^<button class="row" type="button" data-open-material="M-1">/);
  assert.match(html, /<span class="st-flag tone-good">글쓰기 자료 준비<\/span>/);
  assert.match(html, /2026\.12\.22 00:30/); // UTC 15:30 → KST 다음 날 00:30
  assert.match(html, /&lt;b&gt;AI&lt;\/b&gt; 연구/);
  assert.match(html, /<span class="chev" aria-hidden="true">›<\/span>/);
  assert.match(desk.rowHtml({ id: "x", status: "new" }), /일시 미기록/);
  assert.match(desk.rowHtml({ id: "x", status: "new" }), /\(제목 없음\)/);
});

// ------------------------------------------------------------------ 화면 이동
test("초기 상태는 데스크·글감 탭·전체 필터·1페이지", () => {
  const s = desk.initialState();
  assert.deepEqual([s.view, s.tab, s.filter, s.draftFilter, s.inboxPage, s.draftsPage, s.pubPage], ["desk", "inbox", "all", "all", 1, 1, 1]);
});

test("필터를 바꾸면 글감 1페이지로 돌아간다", () => {
  let s = desk.navigate(desk.initialState(), { type: "page", list: "inbox", page: 3 });
  assert.equal(s.inboxPage, 3);
  s = desk.navigate(s, { type: "filter", value: "ready" });
  assert.deepEqual([s.filter, s.inboxPage], ["ready", 1]);
});

test("현황 카드는 원본처럼 해당 탭·필터로 바로 이동한다", () => {
  let s = Object.assign(desk.initialState(), { tab: "publications", inboxPage: 4, draftsPage: 2, pubQuery: "옛 검색" });
  const pending = desk.navigate(s, { type: "stat", stat: "pending" });
  assert.deepEqual([pending.view, pending.tab, pending.filter, pending.inboxPage], ["desk", "inbox", "pending", 1]);
  const unpub = desk.navigate(s, { type: "stat", stat: "unpublished" });
  assert.deepEqual([unpub.tab, unpub.draftFilter, unpub.draftsPage], ["drafts", "unpublished", 1]);
  const pub = desk.navigate(s, { type: "stat", stat: "published" });
  assert.deepEqual([pub.tab, pub.pubQuery, pub.pubPage], ["publications", "", 1]);
});

test("설정은 별도 화면이고 뒤로 가면 원래 탭의 데스크로 돌아온다", () => {
  let s = desk.navigate(desk.initialState(), { type: "tab", tab: "drafts" });
  s = desk.navigate(s, { type: "settings" });
  assert.equal(s.view, "settings");
  assert.equal(s.tab, "drafts");
  const back = desk.back(s);
  assert.equal(back.handled, true);
  assert.deepEqual([back.state.view, back.state.tab], ["desk", "drafts"]);
});

test("글감을 열면 필터에 안 맞을 때 전체로 풀고 그 글감이 있는 페이지를 기억한다", () => {
  const items = [...mats(25, "new"), { id: "M-X", status: "analyzed" }];
  let s = desk.navigate(desk.initialState(), { type: "filter", value: "pending" });
  s = desk.navigate(s, { type: "openMaterial", id: "M-X", materials: items });
  assert.deepEqual([s.view, s.tab, s.detailId, s.filter, s.inboxPage], ["detail", "inbox", "M-X", "all", 2]);
  const back = desk.back(s);
  assert.deepEqual([back.state.view, back.state.detailId, back.state.inboxPage], ["desk", null, 2]);
});

test("초안을 열면 초안 탭의 해당 페이지에서 한 장만 펼친다", () => {
  const drafts = Array.from({ length: 23 }, (_, i) => ({ draft_id: "D-" + i, published: i === 22 }));
  let s = desk.navigate(desk.initialState(), { type: "stat", stat: "unpublished" });
  s = desk.navigate(s, { type: "openDraft", id: "D-22", drafts });
  assert.deepEqual([s.view, s.tab, s.openDraft, s.draftFilter, s.draftsPage], ["desk", "drafts", "D-22", "all", 2]);
  s = desk.navigate(s, { type: "toggleDraft", id: "D-22" });
  assert.equal(s.openDraft, null);
});

test("하드웨어 뒤로 가기: 펼친 초안을 먼저 접고, 데스크 첫 화면에서는 앱에 맡긴다", () => {
  let s = desk.navigate(desk.initialState(), { type: "openDraft", id: "D-1", drafts: [{ draft_id: "D-1" }] });
  let r = desk.back(s);
  assert.equal(r.handled, true);
  assert.equal(r.state.openDraft, null);
  r = desk.back(r.state);
  assert.equal(r.handled, false);
});

test("탭을 바꾸면 상세·펼침을 닫고 데스크로 돌아온다", () => {
  let s = desk.navigate(desk.initialState(), { type: "openMaterial", id: "M-1", materials: mats(1) });
  s = desk.navigate(s, { type: "tab", tab: "publications" });
  assert.deepEqual([s.view, s.tab, s.detailId], ["desk", "publications", null]);
});

test("알 수 없는 탭·페이지 값은 무시한다", () => {
  const s0 = desk.initialState();
  assert.equal(desk.navigate(s0, { type: "tab", tab: "settings" }).tab, "inbox");
  assert.equal(desk.navigate(s0, { type: "page", list: "inbox", page: "abc" }).inboxPage, 1);
  assert.equal(desk.navigate(s0, { type: "page", list: "evil", page: 2 }).inboxPage, 1);
});

test("draftStateLabel 은 원본 초안 상태 문구를 쓴다", () => {
  assert.deepEqual(desk.draftStateLabel({ published: true }), { ko: "발행 완료", tone: "tone-good" });
  assert.deepEqual(desk.draftStateLabel({ published: false, changed: true }), { ko: "발행 후 수정", tone: "" });
  assert.deepEqual(desk.draftStateLabel({ published: false, changed: false }), { ko: "작성 중", tone: "" });
});

// ------------------------------------------------------------------ 초안 출처·짧은 인용 (mini_app draftReferencesHtml)
test("출처·짧은 인용 토글은 저장된 표시 상태를 체크로 보여 준다", () => {
  const html = desk.draftReferencesHtml({ draft_id: "D-1", references: { title: "원문", url: "https://x.example/a", quotes: ["가"] }, display: { source: true, quotes: false } });
  assert.match(html, /초안에 포함 · 화면·복사·발행에 적용/);
  assert.match(html, /data-draft-display="D-1" data-field="source" checked> 출처/);
  assert.match(html, /data-draft-display="D-1" data-field="quotes"> 짧은 인용/);
  assert.match(html, /<summary>별도 보관한 출처·인용<\/summary><p>원문<\/p><p class="draft-refs-url">https:\/\/x.example\/a<\/p><p>“가”<\/p>/);
  assert.ok(!html.includes("disabled"));
});

test("원문과 일치하는 인용·출처가 없으면 토글을 끄고 이유를 알린다", () => {
  const html = desk.draftReferencesHtml({ draft_id: "D-1", references: { title: "", url: "", quotes: [] }, display: {} });
  assert.match(html, /data-field="source" disabled>/);
  assert.match(html, /data-field="quotes" disabled>/);
  assert.match(html, /원문과 일치하는 인용이 없어 인용 토글을 사용할 수 없습니다\./);
  assert.match(html, /원자료 없음/);
});

test("출처·인용 표시 영역은 HTML 을 이스케이프한다", () => {
  const html = desk.draftReferencesHtml({ draft_id: "D\"1", references: { title: "<b>", url: "", quotes: ["<i>"] }, display: {} });
  assert.ok(!html.includes("<b>") && !html.includes("<i>"));
  assert.match(html, /data-draft-display="D&quot;1"/);
});
