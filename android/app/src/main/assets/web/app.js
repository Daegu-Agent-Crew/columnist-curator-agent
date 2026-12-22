/* 화면 — 글감 / 초안 / 발행 / 설정. 순서는 workflow.js, 규칙은 core.js, 저장·네트워크는 Kotlin 브리지. */
(function () {
  "use strict";
  const core = window.CCACore;
  const call = window.CCABridge.call;
  const wf = window.CCAWorkflow.createWorkflow({ call, core });
  const esc = core.escapeHtml;
  const view = document.getElementById("view");
  const PAGE = 20;
  const STATUS = {
    new: ["분석 대기", "new"],
    filtered: ["게이트 보류", "filtered"],
    analyzed: ["분석 완료", "analyzed"],
    silent: ["AI 보류", "silent"],
    held: ["보류", "held"],
    rejected: ["제외", "rejected"],
    drafted: ["초안 있음", "drafted"],
  };
  const state = { tab: "materials", detail: null, filter: "all", draftFilter: "all", shown: PAGE, addOpen: false, pubQuery: "" };

  // ------------------------------------------------------------------ 공통
  let toastTimer = null;
  function toast(message, isError) {
    const el = document.getElementById("toast");
    el.textContent = message;
    el.className = "toast" + (isError ? " error" : "");
    el.hidden = false;
    clearTimeout(toastTimer);
    toastTimer = setTimeout(() => (el.hidden = true), isError ? 6000 : 3000);
  }

  async function busy(el, fn) {
    el.classList.add("busy");
    try {
      return await fn();
    } catch (e) {
      toast(e.message || String(e), true);
      return undefined;
    } finally {
      el.classList.remove("busy");
    }
  }

  function kst(iso) {
    if (!iso) return "";
    const d = new Date(iso);
    if (isNaN(d)) return String(iso);
    return d.toLocaleString("ko-KR", { timeZone: "Asia/Seoul", year: "numeric", month: "2-digit", day: "2-digit", hour: "2-digit", minute: "2-digit" });
  }

  function host(url) {
    try {
      return new URL(url).hostname;
    } catch (_e) {
      return "직접 입력";
    }
  }

  function badge(status) {
    const [label, cls] = STATUS[status] || [status, ""];
    return `<span class="badge ${cls}">${esc(label)}</span>`;
  }

  function copyText(text) {
    const ta = document.createElement("textarea");
    ta.value = text;
    document.body.appendChild(ta);
    ta.select();
    let ok = false;
    try {
      ok = document.execCommand("copy");
    } catch (_e) {
      ok = false;
    }
    ta.remove();
    toast(ok ? "복사했습니다" : "복사하지 못했습니다. 길게 눌러 직접 복사해 주세요", !ok);
  }

  async function draftStates(drafts) {
    const s = await wf.settings();
    return drafts.map((d) => {
      const fp = core.publicationFingerprint(d, s);
      const pub = d.publication;
      return { draft: d, published: !!(pub && pub.fingerprint === fp), changed: !!(pub && pub.fingerprint !== fp) };
    });
  }

  // ------------------------------------------------------------------ 상단 현황
  async function renderStats() {
    const [materials, drafts, pubs] = await Promise.all([call("materials.list"), call("drafts.list"), call("publications.list", { query: "", limit: 1000 })]);
    const waiting = (await draftStates(drafts)).filter((x) => !x.published).length;
    const todo = materials.filter((m) => m.status === "new").length;
    document.getElementById("stats").innerHTML =
      `<button data-go="materials" data-filter="new"><b>${todo}</b><span>분석할 글감</span></button>` +
      `<button data-go="drafts" data-filter="waiting"><b>${waiting}</b><span>발행 대기 초안</span></button>` +
      `<button data-go="publications"><b>${pubs.length}</b><span>발행한 글</span></button>`;
  }

  // ------------------------------------------------------------------ 글감
  async function renderMaterials() {
    const all = await call("materials.list");
    const filters = { all: () => true, new: (m) => m.status === "new", analyzed: (m) => m.status === "analyzed", drafted: (m) => m.status === "drafted", parked: (m) => ["filtered", "silent", "held", "rejected"].includes(m.status) };
    const list = all.filter(filters[state.filter] || filters.all);
    const options = [["all", "전체"], ["new", "분석 대기"], ["analyzed", "분석 완료"], ["drafted", "초안 있음"], ["parked", "보류·제외"]]
      .map(([v, l]) => `<option value="${v}"${state.filter === v ? " selected" : ""}>${l}</option>`)
      .join("");
    view.innerHTML =
      `<div class="card"><button class="btn ghost" data-action="toggle-add">${state.addOpen ? "－ 접기" : "＋ 글감 추가"}</button>` +
      `<div id="add-box"${state.addOpen ? "" : " hidden"}>` +
      `<label for="add-url">URL</label><input id="add-url" type="url" inputmode="url" placeholder="https://…" autocomplete="off">` +
      `<label for="add-title">제목(선택 — 비우면 원문·AI 제목)</label><input id="add-title" type="text" autocomplete="off">` +
      `<label for="add-text">본문 붙여넣기(선택 — 넣으면 URL 을 내려받지 않음)</label><textarea id="add-text"></textarea>` +
      `<div class="row"><button class="btn" data-action="add">추가</button></div></div></div>` +
      `<div class="row"><select id="filter">${options}</select></div>` +
      (list.length ? "" : `<div class="empty">글감이 없습니다.</div>`) +
      list
        .slice(0, state.shown)
        .map(
          (m) =>
            `<div class="card item" data-open-material="${esc(m.id)}"><h3>${esc(m.title)}</h3>` +
            `<div>${badge(m.status)}<span class="meta">${esc(host(m.url))} · ${esc(kst(m.added_at || m.created_at))}</span></div></div>`,
        )
        .join("") +
      (list.length > state.shown ? `<div class="row"><button class="btn ghost" data-action="more">더 보기 (${list.length - state.shown})</button></div>` : "");
  }

  function claimHtml(c) {
    const check = c.source_check || {};
    return `<li>${esc(c.text)} <div class="check ${esc(check.status)}">${check.status === "quote_found" ? "근거 구절 찾음" : "원문 확인 필요"} — ${esc(check.reason)}</div></li>`;
  }

  async function renderMaterialDetail(id) {
    const m = await call("materials.get", { id });
    if (!m) {
      state.detail = null;
      return render();
    }
    const drafts = (await call("drafts.list")).filter((d) => d.material_id === id);
    const a = m.analysis;
    let html = `<button class="back" data-action="back">‹ 글감 목록</button><div class="card"><h3>${esc(m.title)}</h3>` +
      `<div>${badge(m.status)}<span class="meta">${esc(kst(m.added_at || m.created_at))}</span></div>` +
      (m.url ? `<div class="meta"><a href="${esc(m.url)}">${esc(m.source_title || m.url)}</a></div>` : "") +
      (m.truncated ? `<div class="meta">원문이 길어 앞 120,000자만 저장했습니다.</div>` : "") +
      (m.gate && !m.gate.proceed ? `<p class="meta">코드 게이트: ${esc(m.gate.reason)} — 그래도 분석할 수 있습니다.</p>` : "") +
      `<div class="row"><button class="btn" data-action="analyze">${a ? "다시 분석" : "AI 분석"}</button>` +
      `<button class="btn ghost" data-action="decide" data-value="hold">보류</button>` +
      `<button class="btn danger" data-action="decide" data-value="reject">제외</button>` +
      (["held", "rejected"].includes(m.status) ? `<button class="btn ghost" data-action="decide" data-value="restore">되돌리기</button>` : "") +
      `</div></div>`;
    if (a) {
      html += `<div class="card"><h3>요약</h3><div class="body">${esc(a.summary || a.reason)}</div>` +
        `<div class="meta">판정 ${esc(a.decision)} · ${esc(a.reason)}</div>` +
        (m.analysis_meta ? `<div class="meta">엔진 gemini-rest · ${esc(m.analysis_meta.model)} · 원문 ${esc(m.analysis_meta.chars)}자 전달</div>` : "") +
        `</div>`;
      if (a.facts && a.facts.length) {
        html += `<div class="card"><h3>원문 재료</h3><ul>` +
          a.facts.map((f) => `<li>${esc([f.period, f.person, f.event_name, f.figure].filter(Boolean).join(" · "))}${f.quote ? ` — “${esc(f.quote)}”` : ""}</li>`).join("") +
          `</ul>` + (a.claims && a.claims.length ? `<h3>핵심 주장</h3><ul>${a.claims.map(claimHtml).join("")}</ul>` : "") + `</div>`;
      }
      if (a.angles && a.angles.length) {
        html += `<div class="card"><h3>AI 제안 방향</h3>` +
          a.angles.map((g) => `<div class="angle"><b>${esc(g.title)}</b> <span class="meta">${esc(g.key)}</span><div>${esc(g.gist)}</div>` +
            `<div class="row"><button class="btn" data-action="draft" data-value="${esc(g.id)}">이 방향으로 초안</button></div></div>`).join("") +
          (a.counterargument && a.counterargument.text ? `<p><b>반론</b> ${esc(a.counterargument.text)}</p>` : "") +
          (a.questions && a.questions.length ? `<p><b>질문</b></p><ul>${a.questions.map((q) => `<li>${esc(q)}</li>`).join("")}</ul>` : "") +
          `</div>`;
      }
    }
    html += `<div class="card"><label for="note">작가 메모 · 내 방향 (초안에 함께 전달)</label><textarea id="note" placeholder="내 경험, 강조할 관점"></textarea>` +
      `<div class="row"><button class="btn ghost" data-action="draft" data-value="">내 방향으로 쓰기</button></div></div>`;
    if (drafts.length) {
      html += `<div class="card"><h3>이 글감의 초안</h3>` + drafts.map((d) => `<div class="item" data-open-draft="${esc(d.draft_id)}">› ${esc(d.angle_label || "초안")} · ${esc(kst(d.updated_at))}</div>`).join("") + `</div>`;
    }
    html += `<div class="card"><details><summary>원문 전체 (${esc(String(m.body || "").length)}자)</summary><div class="body">${esc(m.body)}</div></details></div>`;
    view.innerHTML = html;
  }

  // ------------------------------------------------------------------ 초안
  async function renderDrafts() {
    const rows = await draftStates(await call("drafts.list"));
    const list = state.draftFilter === "waiting" ? rows.filter((r) => !r.published) : rows;
    view.innerHTML =
      `<div class="row"><select id="draft-filter"><option value="all"${state.draftFilter === "all" ? " selected" : ""}>전체</option>` +
      `<option value="waiting"${state.draftFilter === "waiting" ? " selected" : ""}>발행 대기</option></select></div>` +
      (list.length ? "" : `<div class="empty">초안이 없습니다. 글감에서 방향을 골라 초안을 만드세요.</div>`) +
      list
        .slice(0, state.shown)
        .map(
          ({ draft: d, published, changed }) =>
            `<div class="card item" data-open-draft="${esc(d.draft_id)}"><h3>${esc(d.title)}</h3>` +
            `<div>${published ? '<span class="badge ok">발행 완료</span>' : changed ? '<span class="badge warn">발행 후 변경</span>' : '<span class="badge">발행 대기</span>'}` +
            `<span class="meta">${esc(d.angle_label || "-")} · 버전 ${d.revisions.length} · ${esc(kst(d.updated_at))}</span></div></div>`,
        )
        .join("") +
      (list.length > state.shown ? `<div class="row"><button class="btn ghost" data-action="more">더 보기</button></div>` : "");
  }

  async function renderDraftDetail(id) {
    const d = await call("drafts.get", { id });
    if (!d) {
      state.detail = null;
      return render();
    }
    const s = await wf.settings();
    const [{ published, changed }] = await draftStates([d]);
    const secrets = await call("secrets.status");
    const problems = core.lintPackText(d.content, s.bannedPhrases);
    const revs = d.revisions.slice().reverse();
    view.innerHTML =
      `<button class="back" data-action="back">‹ 초안 목록</button>` +
      `<div class="card"><h3>${esc(d.title)}</h3><div class="meta">${esc(d.angle_label || "-")} · ${esc(d.draft_id)}</div>` +
      `<div class="body">${esc(d.content)}</div>` +
      (problems.length ? `<ul class="problems">${problems.map((p) => `<li>${esc(p)}</li>`).join("")}</ul>` : "") +
      `<div class="row"><button class="btn ghost" data-action="copy">복사</button>` +
      (d.material_id ? `<button class="btn ghost" data-open-material="${esc(d.material_id)}">원 글감</button>` : "") + `</div></div>` +
      `<div class="card"><label for="instruction">다시 쓰기 요청(비우면 현재 설정으로 다시 작성)</label><textarea id="instruction"></textarea>` +
      `<div class="row"><button class="btn" data-action="revise">다시 쓰기</button></div></div>` +
      `<div class="card"><h3>버전 (${revs.length})</h3>` +
      revs.map((r, i) => `<div class="angle"><span class="badge">${esc(r.kind)}</span><span class="meta">${esc(kst(r.created_at))} ${esc(r.note || "")}</span>` +
        `<details><summary>본문 보기</summary><div class="body">${esc(r.content)}</div></details>` +
        (i === 0 ? `<div class="meta">현재 버전</div>` : `<div class="row"><button class="btn ghost" data-action="restore" data-value="${esc(r.rev_id)}">이 버전 복원</button></div>`) +
        `</div>`).join("") + `</div>` +
      `<div class="card"><h3>GitHub Pages 발행</h3>` +
      `<div class="meta">대상 ${esc(s.repo)} · ${esc(s.branch)} · docs/posts/</div>` +
      (published
        ? `<p><span class="badge ok">발행 완료</span> <a href="${esc(d.publication.url)}">${esc(d.publication.url)}</a></p>`
        : `${changed ? `<p class="meta">이전 발행 이후 내용이 바뀌었습니다: <a href="${esc(d.publication.url)}">이전 글</a></p>` : ""}` +
          `<label for="pat">GitHub PAT (이번 발행에만 사용${secrets.pat ? " · 비우면 저장된 PAT" : ""})</label>` +
          `<input id="pat" type="password" autocomplete="off" autocapitalize="off" spellcheck="false" class="secret">` +
          `<label><input id="remember" type="checkbox"> 발행에 성공하면 이 기기에 PAT 저장</label>` +
          `<label><input id="confirm-publish" type="checkbox"> 공개 저장소에 글이 올라가는 외부 발행임을 확인했습니다</label>` +
          `<div class="row"><button class="btn" data-action="publish" disabled>${changed ? "변경 내용 발행" : "발행"}</button></div>`) +
      `</div>`;
  }

  // ------------------------------------------------------------------ 발행 기록
  async function renderPublications() {
    const pubs = await call("publications.list", { query: state.pubQuery, limit: state.shown });
    view.innerHTML =
      `<div class="row"><input id="pub-query" type="text" placeholder="제목 검색" value="${esc(state.pubQuery)}"><button class="btn ghost" data-action="pub-search">검색</button></div>` +
      (pubs.length ? "" : `<div class="empty">발행한 글이 없습니다.</div>`) +
      pubs.map((p) => `<div class="card"><h3>${esc(p.title)}</h3><div class="meta">${esc(kst(p.published_at))} · ${esc(p.target || "")}</div>` +
        `<div class="row"><a href="${esc(p.url)}">${esc(p.url)}</a></div>` +
        (p.draft_id ? `<div class="row"><button class="btn ghost" data-open-draft="${esc(p.draft_id)}">원래 초안</button></div>` : "") + `</div>`).join("") +
      (pubs.length >= state.shown ? `<div class="row"><button class="btn ghost" data-action="more">더 보기</button></div>` : "");
  }

  // ------------------------------------------------------------------ 설정
  async function renderSettings() {
    const s = await wf.settings();
    const secrets = await call("secrets.status");
    const styleBoxes = Object.entries(core.ANGLE_STYLES)
      .map(([k, label]) => `<label><input type="checkbox" class="style" value="${esc(k)}"${s.angleStyles.includes(k) ? " checked" : ""}> ${esc(label)} <span class="meta">${esc(k)}</span></label>`)
      .join("");
    view.innerHTML =
      `<div class="card"><h3>Gemini 키</h3><div class="meta">${secrets.gemini ? "저장됨 — 값은 다시 보여 주지 않습니다" : "저장된 키 없음"}</div>` +
      `<input id="gemini-key" type="password" autocomplete="off" autocapitalize="off" spellcheck="false" class="secret" placeholder="AIza…">` +
      `<div class="row"><button class="btn" data-action="secret-save" data-value="gemini">저장</button><button class="btn danger" data-action="secret-clear" data-value="gemini">지우기</button></div></div>` +
      `<div class="card"><h3>GitHub PAT</h3><div class="meta">${secrets.pat ? "저장됨" : "저장 안 함 — 발행할 때마다 입력"}</div>` +
      `<input id="pat-key" type="password" autocomplete="off" autocapitalize="off" spellcheck="false" class="secret" placeholder="github_pat_…">` +
      `<div class="row"><button class="btn" data-action="secret-save" data-value="pat">저장</button><button class="btn danger" data-action="secret-clear" data-value="pat">지우기</button></div></div>` +
      `<div class="card"><h3>편집 설정</h3>` +
      `<label for="s-audience">독자층</label><input id="s-audience" type="text" value="${esc(s.audience)}">` +
      `<label for="s-tone">톤</label><input id="s-tone" type="text" value="${esc(s.tone)}">` +
      `<label for="s-banned">금지 구문(쉼표로 구분)</label><input id="s-banned" type="text" value="${esc(s.bannedPhrases.join(", "))}">` +
      `<label><input id="s-evidence" type="checkbox"${s.requireEvidence ? " checked" : ""}> 실명·시기·수치 실증 요구(끄면 정성적 자료도 통과)</label>` +
      `<label>각도 스타일(체크한 순서대로 1·2·3)</label>${styleBoxes}` +
      `<label for="s-directive">전체 지침</label><textarea id="s-directive">${esc(s.directive)}</textarea></div>` +
      `<div class="card"><h3>발행 대상</h3>` +
      `<label for="s-repo">저장소(owner/repository)</label><input id="s-repo" type="text" value="${esc(s.repo)}" autocapitalize="off">` +
      `<label for="s-branch">브랜치</label><input id="s-branch" type="text" value="${esc(s.branch)}" autocapitalize="off">` +
      `<label for="s-pages">Pages 기본 주소</label><input id="s-pages" type="url" value="${esc(s.pagesBase)}">` +
      `<div class="row"><button class="btn" data-action="settings-save">설정 저장</button></div></div>` +
      `<div class="card"><h3>백업</h3><div class="meta">글감·초안·버전·발행 기록·설정을 JSON 으로 내보냅니다. 키·PAT 는 포함하지 않습니다.</div>` +
      `<div class="row"><button class="btn ghost" data-action="export">JSON 내보내기</button></div><textarea id="export-box" hidden readonly></textarea></div>`;
  }

  // ------------------------------------------------------------------ 라우팅
  async function render() {
    document.querySelectorAll("#tabs button").forEach((b) => b.classList.toggle("on", b.dataset.tab === state.tab));
    try {
      if (state.detail && state.detail.kind === "material") await renderMaterialDetail(state.detail.id);
      else if (state.detail && state.detail.kind === "draft") await renderDraftDetail(state.detail.id);
      else if (state.tab === "materials") await renderMaterials();
      else if (state.tab === "drafts") await renderDrafts();
      else if (state.tab === "publications") await renderPublications();
      else await renderSettings();
      await renderStats();
    } catch (e) {
      view.innerHTML = `<div class="card">화면을 불러오지 못했습니다: ${esc(e.message || e)}</div>`;
    }
  }

  function go(tab, filter) {
    state.tab = tab;
    state.detail = null;
    state.shown = PAGE;
    if (tab === "materials" && filter) state.filter = filter;
    if (tab === "drafts" && filter) state.draftFilter = filter;
    render();
    window.scrollTo(0, 0);
  }

  function open(kind, id) {
    state.detail = { kind, id };
    state.tab = kind === "material" ? "materials" : "drafts";
    render();
    window.scrollTo(0, 0);
  }

  const value = (id) => (document.getElementById(id) || {}).value || "";

  const actions = {
    "toggle-add": () => {
      state.addOpen = !state.addOpen;
      document.getElementById("add-box").hidden = !state.addOpen;
      document.querySelector('[data-action="toggle-add"]').textContent = state.addOpen ? "－ 접기" : "＋ 글감 추가";
    },
    add: async () => {
      const out = await wf.addMaterial({ url: value("add-url"), title: value("add-title"), text: value("add-text") });
      if (out.duplicate) {
        toast("이미 저장한 글감입니다 — 해당 글감을 엽니다");
        return open("material", out.duplicate.id);
      }
      toast(out.material.status === "filtered" ? `저장했지만 게이트 보류: ${out.material.gate.reason}` : "글감을 추가했습니다");
      open("material", out.material.id);
    },
    more: () => {
      state.shown += PAGE;
      render();
    },
    back: () => window.CCAApp.back(),
    analyze: async () => {
      toast("원문 전체를 Gemini 로 분석하는 중…");
      await wf.analyze(state.detail.id);
      toast("분석을 저장했습니다");
      render();
    },
    decide: async (btn) => {
      const action = btn.dataset.value;
      let reason = "";
      if (action === "reject") {
        reason = window.prompt("제외 이유(선택)") || "";
      }
      await wf.decide(state.detail.id, action, reason);
      render();
    },
    draft: async (btn) => {
      toast("초안을 쓰는 중…");
      const angleId = btn.dataset.value ? Number(btn.dataset.value) : null;
      const draft = await wf.createDraft(state.detail.id, { angleId, note: value("note") });
      if (draft.lint_problems.length) toast("초안 저장 · 검사 메모: " + draft.lint_problems.join(" / "));
      open("draft", draft.draft_id);
    },
    revise: async () => {
      toast("새 버전을 쓰는 중…");
      await wf.revise(state.detail.id, value("instruction"));
      toast("새 버전을 저장했습니다");
      render();
    },
    restore: async (btn) => {
      await wf.restore(state.detail.id, btn.dataset.value);
      toast("선택한 버전을 새 버전으로 복원했습니다");
      render();
    },
    copy: async () => {
      const d = await call("drafts.get", { id: state.detail.id });
      copyText(d.content);
    },
    publish: async () => {
      if (!document.getElementById("confirm-publish").checked) return toast("외부 발행 확인란을 먼저 체크해 주세요", true);
      toast("GitHub 에 올리는 중…");
      const res = await wf.publish(state.detail.id, { pat: value("pat"), remember: document.getElementById("remember").checked });
      toast(res.alreadyPublished ? "이미 발행한 버전입니다" : "발행했습니다 · " + res.url);
      render();
    },
    "pub-search": () => {
      state.pubQuery = value("pub-query");
      state.shown = PAGE;
      render();
    },
    "secret-save": async (btn) => {
      const name = btn.dataset.value;
      const input = document.getElementById(name === "gemini" ? "gemini-key" : "pat-key");
      if (!input.value.trim()) return toast("빈 값은 저장하지 않습니다. 지우려면 지우기를 누르세요", true);
      await call("secrets.set", { name, value: input.value });
      input.value = "";
      toast("저장했습니다");
      render();
    },
    "secret-clear": async (btn) => {
      if (!window.confirm("저장된 값을 지울까요?")) return;
      await call("secrets.clear", { name: btn.dataset.value });
      toast("지웠습니다");
      render();
    },
    "settings-save": async () => {
      const styles = [...document.querySelectorAll("input.style:checked")].map((el) => el.value);
      await wf.saveSettings({
        audience: value("s-audience").trim(),
        tone: value("s-tone").trim(),
        bannedPhrases: value("s-banned").split(",").map((x) => x.trim()).filter(Boolean),
        requireEvidence: document.getElementById("s-evidence").checked,
        angleStyles: styles.length ? styles : core.defaultSettings().angleStyles,
        directive: value("s-directive").trim(),
        repo: value("s-repo"),
        branch: value("s-branch"),
        pagesBase: value("s-pages").trim(),
      });
      toast("설정을 저장했습니다");
      render();
    },
    export: async () => {
      const box = document.getElementById("export-box");
      box.value = await call("backup.export");
      box.hidden = false;
      copyText(box.value);
    },
  };

  document.addEventListener("click", (ev) => {
    const tab = ev.target.closest("#tabs button");
    if (tab) return go(tab.dataset.tab);
    const stat = ev.target.closest("[data-go]");
    if (stat) return go(stat.dataset.go, stat.dataset.filter);
    const action = ev.target.closest("[data-action]");
    if (action) {
      ev.preventDefault();
      const fn = actions[action.dataset.action];
      if (fn) busy(action.closest(".card") || action, () => fn(action));
      return;
    }
    const m = ev.target.closest("[data-open-material]");
    if (m) return open("material", m.dataset.openMaterial);
    const d = ev.target.closest("[data-open-draft]");
    if (d) return open("draft", d.dataset.openDraft);
  });

  document.addEventListener("change", (ev) => {
    if (ev.target.id === "filter") {
      state.filter = ev.target.value;
      state.shown = PAGE;
      render();
    } else if (ev.target.id === "draft-filter") {
      state.draftFilter = ev.target.value;
      state.shown = PAGE;
      render();
    } else if (ev.target.id === "confirm-publish") {
      const btn = document.querySelector('[data-action="publish"]');
      if (btn) btn.disabled = !ev.target.checked;
    }
  });

  document.addEventListener("keydown", (ev) => {
    // 한 줄 입력의 Enter 는 실행, 한글 조합 중 Enter 는 무시(데스크톱 미니앱과 같은 규칙).
    if (ev.key !== "Enter" || ev.isComposing || ev.target.tagName !== "INPUT") return;
    if (ev.target.id === "add-url" || ev.target.id === "add-title") {
      ev.preventDefault();
      document.querySelector('[data-action="add"]').click();
    } else if (ev.target.id === "pub-query") {
      ev.preventDefault();
      actions["pub-search"]();
    }
  });

  window.CCAApp = {
    back() {
      if (state.detail) {
        state.detail = null;
        render();
        return true;
      }
      return false;
    },
  };

  render();
})();
