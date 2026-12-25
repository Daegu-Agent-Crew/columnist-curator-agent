/*
 * 데스크 화면 규칙 — 상태 표기·필터·20개 페이지·화면 이동. 순수 함수만 둔다(DOM·브리지 없음).
 * WebView(window.CCADesk)와 Node 테스트(module.exports)가 같은 파일을 쓴다.
 * 원본: mini_app/index.html statusOf · FILTERS · pageItems · rowHtml · openDetail · openDraft · goDesk · data-stat.
 */
(function (root, factory) {
  const api = factory();
  if (typeof module !== "undefined" && module.exports) module.exports = api;
  else root.CCADesk = api;
})(typeof self !== "undefined" ? self : this, function () {
  "use strict";

  const PAGE_SIZE = 20;
  const TABS = ["inbox", "drafts", "publications"];
  const LISTS = ["inbox", "drafts", "pub"];

  function esc(v) {
    return String(v == null ? "" : v).replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c]);
  }

  // ---------------------------------------------------------------- 상태 표기
  const SILENT_KO = {
    SILENT_DUPLICATE: { key: "dup", ko: "이미 쓴 이야기" },
    SILENT_CONSTITUTION: { key: "con", ko: "현재 기준에서 보류" },
    SILENT_REJECTED: { key: "rej", ko: "앞으로 뺀 방향" },
  };

  function statusOf(m) {
    const st = (m && m.status) || "new";
    if (st === "invalidated") return { key: "invalidated", ko: "원문 바뀜 · 다시 확인", tone: "tone-warn" };
    if (st === "drafted") return { key: "approved", ko: "채택", tone: "tone-good" };
    if (st === "held") return { key: "temp", ko: "보류", tone: "tone-mute" };
    if (st === "rejected") return { key: "perm", ko: "앞으로 빼기", tone: "tone-mute" };
    if (st === "filtered" || st === "silent") {
      const detail = st === "filtered" ? m.gate && m.gate.verdict : m.analysis && m.analysis.decision;
      const s = SILENT_KO[String(detail || "")] || SILENT_KO.SILENT_CONSTITUTION;
      return { key: s.key, ko: s.ko, tone: "tone-mute" };
    }
    if (st === "analyzed") return { key: "ready", ko: "글쓰기 자료 준비", tone: "tone-good" };
    return { key: "pending", ko: "분석 대기", tone: "" };
  }

  // ---------------------------------------------------------------- 필터
  const FILTERS = [
    ["all", "전체"],
    ["pending", "아직 안 봄"],
    ["ready", "글쓰기 자료 준비"],
    ["approved", "채택"],
    ["dup", "이미 쓴 이야기"],
    ["con", "근거 부족·기준 미달"],
    ["rej", "앞으로 뺀 방향"],
    ["temp", "보류"],
    ["perm", "앞으로 빼기"],
    ["invalidated", "원문 바뀜"],
  ];
  const FILTER_KEYS = FILTERS.map((f) => f[0]);

  function filterCounts(items) {
    const counts = { all: items.length };
    items.forEach((m) => {
      const k = statusOf(m).key;
      counts[k] = (counts[k] || 0) + 1;
    });
    return counts;
  }

  function filterItems(items, key) {
    if (key === "all") return items.slice();
    return items.filter((m) => statusOf(m).key === key);
  }

  function filterKo(key) {
    const hit = FILTERS.find((f) => f[0] === key);
    return hit ? hit[1] : "전체";
  }

  function filterMenuHtml(items, current) {
    const counts = filterCounts(items);
    return FILTERS.map(
      ([key, ko]) =>
        `<button class="mitem${current === key ? " on" : ""}" type="button" role="menuitem" data-filter="${key}">` +
        `<span>${esc(ko)}</span><span class="cnt">${counts[key] || 0}</span></button>`,
    ).join("");
  }

  // ---------------------------------------------------------------- 페이지
  function paginate(list, page, size) {
    const per = size || PAGE_SIZE;
    const total = list.length;
    const pages = Math.max(1, Math.ceil(total / per));
    const cur = Math.max(1, Math.min(Number(page) || 1, pages));
    const from = (cur - 1) * per;
    return { items: list.slice(from, from + per), page: cur, pages, total, start: total ? from + 1 : 0, end: Math.min(from + per, total) };
  }

  function pagerHtml(name, info) {
    return (
      `<span class="page-status" tabindex="-1" role="status">전체 ${info.total}개 · ${info.start}–${info.end}개</span>` +
      `<span class="page-controls">` +
      `<button class="btn" type="button" data-list-page="${name}" data-page="${info.page - 1}" aria-label="이전 페이지"${info.page === 1 ? " disabled" : ""}>이전</button>` +
      `<span class="page-status">${info.page} / ${info.pages}</span>` +
      `<button class="btn" type="button" data-list-page="${name}" data-page="${info.page + 1}" aria-label="다음 페이지"${info.page === info.pages ? " disabled" : ""}>다음</button></span>`
    );
  }

  function pageOfIndex(index) {
    return index >= 0 ? Math.floor(index / PAGE_SIZE) + 1 : 1;
  }

  // ---------------------------------------------------------------- 목록 줄
  function kstStamp(iso) {
    const d = iso ? new Date(iso) : null;
    if (!d || isNaN(d.getTime())) return "";
    return d
      .toLocaleString("sv-SE", { timeZone: "Asia/Seoul", year: "numeric", month: "2-digit", day: "2-digit", hour: "2-digit", minute: "2-digit", hourCycle: "h23" })
      .replace(/-/g, ".");
  }

  function hostOf(url) {
    try {
      return new URL(url).hostname.replace(/^www\./, "");
    } catch (_e) {
      return "직접 입력";
    }
  }

  function rowHtml(m) {
    const st = statusOf(m);
    const when = m.added_at || m.created_at;
    const stamp = kstStamp(when);
    const date = stamp ? `<time datetime="${esc(when)}" title="앱에 추가된 일시 · 한국 시간">${esc(stamp)}</time>` : "일시 미기록";
    return (
      `<button class="row" type="button" data-open-material="${esc(m.id)}">` +
      `<span class="rowtext"><span class="row-meta"><span class="meta">${esc(m.url ? hostOf(m.url) : "직접 입력")} · ` +
      `<span class="st-flag ${esc(st.tone)}">${esc(st.ko)}</span></span>` +
      `<span class="meta row-date">${date}</span></span>` +
      `<span class="rowtitle">${esc(m.title || "(제목 없음)")}</span>` +
      `</span><span class="chev" aria-hidden="true">›</span></button>`
    );
  }

  function draftStateLabel(row) {
    if (row.published) return { ko: "발행 완료", tone: "tone-good" };
    return { ko: row.changed ? "발행 후 수정" : "작성 중", tone: "" };
  }

  /** 원본 draftReferencesHtml — 원문과 일치하는 출처·짧은 인용만 토글할 수 있다. */
  function draftReferencesHtml(d) {
    const refs = d.references || {};
    const display = d.display || {};
    const quotes = refs.quotes || [];
    const box = (field, on, off, label) =>
      `<label><input type="checkbox" autocomplete="off" data-draft-display="${esc(d.draft_id)}" data-field="${field}"${on ? " checked" : ""}${off ? " disabled" : ""}> ${label}</label>`;
    return (
      '<div class="draft-refs">' +
      '<span class="meta">초안에 포함 · 화면·복사·발행에 적용</span>' +
      '<div class="draft-refs-options">' +
      box("source", display.source, !refs.url && !(refs.sources || []).length, "출처") +
      box("quotes", display.quotes, !quotes.length, "짧은 인용") +
      "</div>" +
      (!quotes.length ? '<p class="meta">원문과 일치하는 인용이 없어 인용 토글을 사용할 수 없습니다.</p>' : "") +
      `<details><summary>별도 보관한 출처·인용</summary><p>${esc(refs.title || "원자료 없음")}</p>` +
      (refs.url ? `<p class="draft-refs-url">${esc(refs.url)}</p>` : "") +
      quotes.map((q) => `<p>“${esc(q)}”</p>`).join("") +
      "</details></div>"
    );
  }

  // ---------------------------------------------------------------- 화면 이동
  function initialState() {
    return { view: "desk", tab: "inbox", filter: "all", draftFilter: "all", inboxPage: 1, draftsPage: 1, pubPage: 1, pubQuery: "", detailId: null, openDraft: null };
  }

  function toDesk(s) {
    return Object.assign(s, { view: "desk", detailId: null });
  }

  function navigate(state, action) {
    const s = Object.assign({}, state);
    switch (action.type) {
      case "tab":
        if (!TABS.includes(action.tab)) return state;
        toDesk(s);
        s.tab = action.tab;
        s.openDraft = null;
        return s;
      case "settings":
        s.view = "settings";
        return s;
      case "filter":
        if (!FILTER_KEYS.includes(action.value)) return state;
        s.filter = action.value;
        s.inboxPage = 1;
        return s;
      case "draftFilter":
        if (!["all", "unpublished"].includes(action.value)) return state;
        s.draftFilter = action.value;
        s.draftsPage = 1;
        return s;
      case "page": {
        const n = Number(action.page);
        if (!LISTS.includes(action.list) || !Number.isFinite(n)) return state;
        s[action.list + "Page"] = Math.max(1, Math.floor(n));
        return s;
      }
      case "pubSearch":
        s.pubQuery = String(action.query || "").trim();
        s.pubPage = 1;
        return s;
      case "stat":
        toDesk(s);
        s.openDraft = null;
        if (action.stat === "pending") Object.assign(s, { tab: "inbox", filter: "pending", inboxPage: 1 });
        else if (action.stat === "unpublished") Object.assign(s, { tab: "drafts", draftFilter: "unpublished", draftsPage: 1 });
        else Object.assign(s, { tab: "publications", pubQuery: "", pubPage: 1 });
        return s;
      case "openMaterial": {
        const items = action.materials || [];
        const item = items.find((m) => m.id === action.id);
        if (item && s.filter !== "all" && statusOf(item).key !== s.filter) s.filter = "all";
        const index = filterItems(items, s.filter).findIndex((m) => m.id === action.id);
        if (index >= 0) s.inboxPage = pageOfIndex(index);
        return Object.assign(s, { view: "detail", tab: "inbox", detailId: action.id });
      }
      case "openDraft": {
        const drafts = action.drafts || [];
        const visible = () => drafts.filter((d) => s.draftFilter !== "unpublished" || !d.published);
        let index = visible().findIndex((d) => d.draft_id === action.id);
        if (index < 0 && s.draftFilter !== "all") {
          s.draftFilter = "all";
          index = visible().findIndex((d) => d.draft_id === action.id);
        }
        toDesk(s);
        return Object.assign(s, { tab: "drafts", draftsPage: pageOfIndex(index), openDraft: action.id });
      }
      case "toggleDraft":
        s.openDraft = s.openDraft === action.id ? null : action.id;
        return s;
      default:
        return state;
    }
  }

  /* Android 하드웨어 뒤로 가기: 상세·설정 → 데스크, 펼친 초안 → 접기, 그 밖은 앱(종료)에 맡긴다. */
  function back(state) {
    if (state.view !== "desk") return { handled: true, state: toDesk(Object.assign({}, state)) };
    if (state.openDraft) return { handled: true, state: Object.assign({}, state, { openDraft: null }) };
    return { handled: false, state };
  }

  return {
    PAGE_SIZE,
    FILTERS,
    statusOf, SILENT_KO,
    filterCounts,
    filterItems,
    filterKo,
    filterMenuHtml,
    paginate,
    pagerHtml,
    pageOfIndex,
    kstStamp,
    hostOf,
    rowHtml,
    draftStateLabel,
    draftReferencesHtml,
    initialState,
    navigate,
    back,
  };
});
