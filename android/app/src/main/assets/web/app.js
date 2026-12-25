/* 화면 — 원본 mini_app 데스크(현황·글감/초안/발행 탭·상세·설정 별도 화면). 화면 이동·필터·페이지 규칙은 desk.js,
 * 편집 순서는 workflow.js, 편집 규칙은 core.js, 저장·네트워크는 Kotlin 브리지. */
(function () {
  "use strict";
  const core = window.CCACore;
  const desk = window.CCADesk;
  const panels = window.CCAPanels;
  const rubric = window.CCARubric;
  const M = window.CCAMaterials;
  const call = window.CCABridge.call;
  const wf = window.CCAWorkflow.createWorkflow({ call, core });
  const esc = core.escapeHtml;
  const $ = (id) => document.getElementById(id);
  let state = desk.initialState();
  let data = { materials: [], drafts: [], pubs: [] };
  let displaySaving = false; // 출처·인용 토글 저장 중에는 복사·발행·다른 토글을 막는다(원본 S.displaySaving).
  // 화면을 다시 그려도 입력·펼침 상태를 잃지 않게 글감별로 보관한다(원본 enrichInputs·enrichOpen).
  const ui = { enrichOpen: {}, enrichInputs: {}, enrichState: {}, enrichMsg: {}, enrichBusy: {}, notes: {}, rubricEdit: null, collectBusy: false, collectStatus: "" };

  // ------------------------------------------------------------------ 공통
  let toastTimer = null;
  function toast(message, isError) {
    const el = $("toast");
    el.textContent = message;
    el.className = "toast show" + (isError ? " error" : "");
    clearTimeout(toastTimer);
    toastTimer = setTimeout(() => (el.className = "toast"), isError ? 6000 : 3000);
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

  const kst = (iso) => desk.kstStamp(iso) || String(iso || "");
  const isHttp = (url) => /^https?:\/\//i.test(String(url || ""));

  function copyText(text) {
    const ta = document.createElement("textarea");
    ta.value = text;
    ta.setAttribute("readonly", "");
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

  async function draftStates(drafts, materials) {
    const s = await wf.settings();
    return drafts.map((raw) => {
      // 발행 지문은 화면·복사·발행과 같은 본문(출처·짧은 인용 포함)으로 계산한다.
      const d = core.decorateDraft(raw, raw.references ? null : materials.find((m) => m.id === raw.material_id));
      const fp = core.publicationFingerprint(d, s);
      const pub = d.publication;
      return { draft: d, draft_id: d.draft_id, published: !!(pub && pub.fingerprint === fp), changed: !!(pub && pub.fingerprint !== fp) };
    });
  }

  async function load() {
    const [materials, drafts, pubs] = await Promise.all([call("materials.list"), call("drafts.list"), call("publications.list", { query: "", limit: 1000 })]);
    data = { materials, drafts: await draftStates(drafts, materials), pubs };
  }

  function closeMenus() {
    ["filterMenu", "dotsMenu"].forEach((id) => ($(id).hidden = true));
    ["filterBtn", "dotsBtn"].forEach((id) => $(id).setAttribute("aria-expanded", "false"));
  }

  function toggleMenu(menuId, btnId) {
    const willOpen = $(menuId).hidden;
    closeMenus();
    if (willOpen) {
      $(menuId).hidden = false;
      $(btnId).setAttribute("aria-expanded", "true");
    }
  }

  function setPager(name, info) {
    const pager = $(name + "Pager");
    pager.hidden = !info.total;
    pager.innerHTML = desk.pagerHtml(name, info);
  }

  // ------------------------------------------------------------------ 상단 현황 · 탭
  function renderSummary() {
    $("pendingCount").textContent = data.materials.filter((m) => desk.statusOf(m).key === "pending").length;
    $("unpublishedCount").textContent = data.drafts.filter((r) => !r.published).length;
    $("publishedCount").textContent = data.pubs.length;
    $("draftCount").textContent = data.drafts.length ? String(data.drafts.length) : "";
  }

  function renderTabs() {
    document.querySelectorAll(".tab").forEach((t) => {
      const on = t.dataset.tab === state.tab;
      t.classList.toggle("on", on);
      t.setAttribute("aria-selected", on ? "true" : "false");
    });
    $("tab-inbox").hidden = state.tab !== "inbox";
    $("tab-drafts").hidden = state.tab !== "drafts";
    $("tab-publications").hidden = state.tab !== "publications";
    $("inboxTools").hidden = state.tab !== "inbox";
  }

  // ------------------------------------------------------------------ 글감
  function renderInbox() {
    $("filterMenu").innerHTML = desk.filterMenuHtml(data.materials, state.filter);
    const cur = $("filterCur");
    cur.hidden = state.filter === "all";
    cur.textContent = state.filter === "all" ? "" : "· " + desk.filterKo(state.filter);
    $("filterBtn").classList.toggle("on", state.filter !== "all");
    const info = desk.paginate(desk.filterItems(data.materials, state.filter), state.inboxPage);
    state.inboxPage = info.page;
    setPager("inbox", info);
    $("inboxList").innerHTML = info.items.length
      ? info.items.map(desk.rowHtml).join("")
      : `<div class="empty">${state.filter === "all" ? "글감이 없습니다.<br>위에서 URL로 하나 추가해 보세요." : "이 상태의 글감이 없습니다."}</div>`;
  }

  function claimHtml(c) {
    const check = c.source_check || {};
    return `<div class="claim">${esc(c.text)}<div class="check ${esc(check.status)}">${check.status === "quote_found" ? "근거 구절 찾음" : "원문 확인 필요"} — ${esc(check.reason)}</div></div>`;
  }

  function dotsMenuHtml(m) {
    const live = M.liveDecisions(m).live;
    const last = live[live.length - 1];
    const forced = !!(last && last.action === "force");
    const restore = ["held", "rejected"].includes(m.status) || forced;
    const verdict = m.analysis ? String(m.analysis.decision || "") : m.gate && !m.gate.proceed ? "SILENT" : "";
    const canForce = verdict.startsWith("SILENT") && !live.length;
    return (
      (canForce ? `<button class="mitem" type="button" role="menuitem" data-action="force-adopt">직접 고르기</button><div class="msep"></div>` : "") +
      `<button class="mitem" type="button" role="menuitem" data-action="decide" data-value="hold"${m.status === "held" ? " disabled" : ""}>보류</button>` +
      `<button class="mitem danger" type="button" role="menuitem" data-action="decide" data-value="reject"${m.status === "rejected" ? " disabled" : ""}>앞으로 빼기</button>` +
      (restore ? `<div class="msep"></div><button class="mitem" type="button" role="menuitem" data-action="decide" data-value="restore">${forced ? "직접 고르기 되돌리기" : "되돌리기"}</button>` : "")
    );
  }

  /** 원문 교체 뒤 다시 고르기 전까지 보여 주는 경고(원본 warnHtml). */
  function invalidatedHtml(m) {
    const { pendingInvalidation } = M.liveDecisions(m);
    if (!pendingInvalidation) return "";
    const rec = (m.decisions || []).filter((d) => d.action === "invalidate").pop();
    const diff = (rec.diff || []).map((d) => `<li>${esc(d)}</li>`).join("");
    return `<div class="warn" id="invalidatedWarn"><div class="wlab">원문이 바뀌었습니다</div><p class="wtext">${esc(rec.reason)} 바뀐 원문으로 다시 분석했습니다. 방향을 다시 골라 초안을 쓰거나 보류해 주세요. 이전 초안·발행 기록은 그대로 남습니다.</p>${diff ? `<ul>${diff}</ul>` : ""}</div>`;
  }

  function replaceSourceHtml(m, running) {
    return (
      `<details class="sourcefold" id="replaceFold"><summary>원문 바꾸기<span>새 본문으로 다시 분석</span></summary>` +
      `<div class="replacebox"><p class="whisper">새 원문 전체를 다시 분석해 성공했을 때만 원문을 바꿉니다. 실패·취소되면 지금 원문과 채택이 그대로 남습니다. 이미 쓴 초안·발행 기록은 바뀌지 않고 '이전 원문 기준'으로 표시됩니다.</p>` +
      `<textarea id="replace-body" class="customin" aria-label="바꿀 원문" placeholder="바뀐 원문 전체를 붙여 넣으세요"${running ? " disabled" : ""}></textarea>` +
      `<label class="check-line"><input id="confirm-replace" type="checkbox"${running ? " disabled" : ""}> 원문을 바꾸면 이전 채택·고른 방향이 해제되는 것을 확인했습니다</label>` +
      `<button class="btn primary" type="button" data-action="replace-source" disabled>새 원문으로 분석 후 바꾸기</button></div></details>`
    );
  }

  async function renderDetail() {
    const id = state.detailId;
    const raw = await call("materials.get", { id });
    const m = raw && M.viewMaterial(raw);
    if (!m) {
      state = desk.back(state).state;
      return renderDesk();
    }
    const st = desk.statusOf(m);
    const a = m.analysis;
    const drafts = data.drafts.filter((r) => r.draft.material_id === id);
    const job = wf.jobFor(id);
    const running = !!(job && job.status === "running");
    $("dotsMenu").innerHTML = dotsMenuHtml(m);
    const prov = [m.url ? desk.hostOf(m.url) : "직접 입력", kst(m.added_at || m.created_at)].filter(Boolean).map(esc).join(" · ");
    let html =
      `<h1 class="dtitle">${esc(m.title || "(제목 없음)")}</h1>` +
      `<p class="dmeta">${prov}</p>` +
      (m.url && isHttp(m.url) ? `<p class="dmeta"><a href="${esc(m.url)}">${esc(m.source_title || m.url)}</a></p>` : "") +
      `<div class="flags"><span class="flag ${esc(st.tone)}">${esc(st.ko)}</span>${a && a.forced ? `<span class="flag tone-warn">직접 고름 · ${esc(desk.SILENT_KO && desk.SILENT_KO[a.forced.from_verdict] ? desk.SILENT_KO[a.forced.from_verdict].ko : a.forced.from_verdict)}에서</span>` : ""}</div>` +
      invalidatedHtml(m) +
      panels.sourceNotesHtml(m) +
      (m.truncated ? `<div class="warn"><div class="wlab">원문 일부만 저장</div><p class="wtext">원문이 길어 앞 120,000자만 저장했습니다. 분석 결과의 한계에도 표시합니다.</p></div>` : "") +
      (m.gate && !m.gate.proceed ? `<div class="warn"><div class="wlab">코드 게이트 보류</div><p class="wtext">${esc(m.gate.reason)} — 그래도 분석할 수 있습니다.</p></div>` : "") +
      panels.jobPanelHtml(job);
    if (m.material_brief) html += panels.briefHtml(m);
    else if (a) {
      html +=
        `<section class="claimblock"><h2>요약</h2><p class="brief-summary">${esc(a.summary || a.reason)}</p>` +
        `<p class="whisper">판정 ${esc(a.decision)} · ${esc(a.reason)}</p>` +
        (m.analysis_meta ? `<p class="whisper">엔진 ${esc(m.analysis_meta.engine)} · ${esc(m.analysis_meta.model)} · 원문 ${esc(m.analysis_meta.chars)}자 전달</p>` : "") +
        `</section>`;
      if (a.facts && a.facts.length) {
        html +=
          `<section class="claimblock"><h2>원문 재료</h2><ul class="facts">` +
          a.facts.map((f) => `<li>${esc([f.period, f.person, f.event_name, f.figure].filter(Boolean).join(" · "))}${f.quote ? `<div class="fquote">“${esc(f.quote)}”</div>` : ""}</li>`).join("") +
          `</ul></section>`;
      }
      if (a.claims && a.claims.length) html += `<section class="claimblock"><h2>핵심 주장</h2>${a.claims.map(claimHtml).join("")}</section>`;
    }
    const angles = (a && a.angles) || [];
    const silentReason = a && a.decision.startsWith("SILENT") && !angles.length ? `<p class="whisper">새 글쓰기 제안을 만들지 않았습니다: ${esc(a.reason)} 내 방향을 적어 쓰거나, 오른쪽 <b>···</b> 메뉴의 <b>직접 고르기</b>로 원문에서 방향과 질문을 엽니다.</p>` :
      a && a.forced ? `<p class="whisper">직접 고르기로 연 방향입니다. AI 판정이 아니라 원문 문장에서 만든 기본 방향·질문입니다.</p>` : "";
    html +=
      `<section class="angleblock"><h3 class="ah">${a && a.forced ? "직접 고른 방향" : angles.length ? "AI 제안 방향" : "쓸 방향"}</h3>${silentReason}<div class="angles">` +
      angles
        .map(
          (g, i) =>
            `<label class="angle${i === 0 ? " on" : ""}"><input type="radio" name="angle" value="${esc(g.id)}"${i === 0 ? " checked" : ""}>` +
            `<span class="dot" aria-hidden="true"></span><span class="atext"><strong>${esc(g.title)}</strong><span class="gist">${esc(g.gist)}</span>` +
            (g.next_step ? `<span class="gist">다음 확인: ${esc(g.next_step)}</span>` : "") +
            `</span><span class="n">${esc(core.ANGLE_STYLES[g.key] || g.key)}</span></label>`,
        )
        .join("") +
      `<label class="angle${angles.length ? "" : " on"}"><input type="radio" name="angle" value=""${angles.length ? "" : " checked"}>` +
      `<span class="dot" aria-hidden="true"></span><span class="atext"><strong>＋ 내 방향 쓰기</strong><span class="gist">아래 메모를 방향으로 삼아 씁니다.</span></span></label>` +
      `</div>` +
      `<textarea id="note" class="customin" aria-label="작가 메모 · 내 방향" placeholder="작가 메모 · 내 방향 (초안에 함께 전달) — 내 경험, 강조할 관점">${esc(ui.notes[id] || "")}</textarea>` +
      (a && a.counterargument && a.counterargument.text ? `<div class="counter"><b>반론</b> ${esc(a.counterargument.text)}</div>` : "") +
      (a && a.questions && a.questions.length ? `<ol class="questions">${a.questions.map((q) => `<li>${esc(q)}</li>`).join("")}</ol>` : "") +
      `</section>`;
    const collectedFresh = m.origin === "collected" && !a;
    html += collectedFresh
      ? `<div class="ctazone"><button class="bigbtn" type="button" data-action="analyze"${running ? " disabled" : ""}>수집 자료 분석</button><p class="pcaption">${esc(m.source_note || "수집한 자료를 읽고 글쓰기 방향을 제안합니다.")}</p></div>` +
        `<div class="secondary"><button class="linkbtn" type="button" data-action="draft">내 방향으로 바로 초안 쓰기</button><button class="linkbtn" type="button" data-action="decide" data-value="hold">나중에</button></div>`
      : `<div class="ctazone"><button class="bigbtn" type="button" data-action="draft"${running ? " disabled" : ""}>이 방향으로 초안 쓰기</button>` +
        `<p class="pcaption">원문 전체·반영한 보강 자료·저장된 작성 기준(평가 기준표·스타일)을 사용합니다.</p></div>` +
        `<div class="secondary"><button class="linkbtn" type="button" data-action="analyze"${running ? " disabled" : ""}>${a ? "전체 자료로 다시 분석" : "AI 분석"}</button>` +
        `<button class="linkbtn" type="button" data-action="decide" data-value="hold">나중에</button></div>`;
    if (drafts.length) {
      html +=
        `<section class="claimblock"><h2>이 글감의 초안</h2><div class="list">` +
        drafts.map((r) => `<button class="row" type="button" data-open-draft="${esc(r.draft_id)}"><span class="rowtext"><span class="rowtitle">${esc(r.draft.angle_label || "초안")}${M.draftFromPreviousSource(m, r.draft_id) ? ` <span class="flag tone-mute">이전 원문 기준</span>` : ""}</span><span class="meta">${esc(kst(r.draft.updated_at))}</span></span><span class="chev" aria-hidden="true">›</span></button>`).join("") +
        `</div></section>`;
    }
    html += panels.enrichmentHtml(m, ui.enrichState[id], ui.enrichInputs[id], drafts.map((r) => r.draft), !!ui.enrichBusy[id], ui.enrichMsg[id], !!ui.enrichOpen[id]);
    html += panels.runsHtml(m);
    html += replaceSourceHtml(m, running);
    html += `<details class="sourcefold"><summary>원문 전체<span>${esc(String(m.body || "").length)}자</span></summary><div class="sourcebody">${esc(m.body)}</div></details>`;
    $("detailBody").innerHTML = html;
  }

  // ------------------------------------------------------------------ 초안
  const KIND_KO = { draft: "초안", revise: "다시 쓰기", restore: "복원", enrich: "보강 반영" };

  async function draftBodyHtml(row) {
    const d = row.draft;
    const s = await wf.settings();
    const secrets = await call("secrets.status");
    const problems = core.lintPackText(d.content, s.bannedPhrases);
    const revs = d.revisions.slice().reverse();
    const material = d.material_id ? await call("materials.get", { id: d.material_id }) : null;
    const previousSource = !!material && M.draftFromPreviousSource(material, d.draft_id);
    return (
      (previousSource ? `<div class="warn" id="previousSourceWarn"><div class="wlab">이전 원문 기준</div><p class="wtext">이 초안${d.publication ? "과 발행 기록" : ""}은 원문을 바꾸기 전 원문으로 썼습니다. 내용은 그대로 보존합니다. 현재 원문으로 새 초안을 만든 뒤 다시 써 주세요.</p></div>` : "") +
      `<div class="drow"><span class="meta">최신 초안 v${revs.length || 1} · ${esc(d.angle_label || "-")}</span>` +
      `<span class="push"><button class="btn" type="button" data-action="copy">복사</button>` +
      (d.material_id ? `<button class="btn" type="button" data-open-material="${esc(d.material_id)}">원 글감</button>` : "") +
      `</span></div>` +
      `<div class="pubrow"><div class="pubmsg">GitHub Pages 대상 ${esc(s.repo)} · ${esc(s.branch)} · docs/posts/</div>` +
      (row.published
        ? `<div class="pubmsg">발행 완료 · <a href="${esc(d.publication.url)}">${esc(d.publication.url)}</a></div>`
        : (row.changed ? `<div class="pubmsg">이전 발행 이후 내용이 바뀌었습니다: <a href="${esc(d.publication.url)}">이전 글</a></div>` : "") +
          `<div class="field"><label for="pat">GitHub PAT (이번 발행에만 사용${secrets.pat ? " · 비우면 저장된 PAT" : ""})</label>` +
          `<input id="pat" type="password" autocomplete="off" autocapitalize="off" spellcheck="false" class="secret"></div>` +
          `<label class="check-line"><input id="remember" type="checkbox"> 발행에 성공하면 이 기기에 PAT 저장</label>` +
          `<label class="check-line"><input id="confirm-publish" type="checkbox"> 공개 저장소에 글이 올라가는 외부 발행임을 확인했습니다</label>` +
          `<button class="btn primary" type="button" data-action="publish" disabled>${row.changed ? "변경 내용 GitHub Pages에 발행" : "GitHub Pages에 발행"}</button>`) +
      `</div>` +
      `<div class="draft-text">${esc(d.content)}</div>` +
      (problems.length ? `<ul class="problems">${problems.map((p) => `<li>${esc(p)}</li>`).join("")}</ul>` : "") +
      panels.draftScoreHtml((revs.find((r) => r.meta) || {}).meta) +
      `<div class="draft-attachment draft-text" aria-live="polite">${esc(d.attachment_text || "")}</div>` +
      desk.draftReferencesHtml(d) +
      `<div class="reviseform" role="group" aria-label="초안 다시 쓰기"><input id="instruction" type="text" autocomplete="off" maxlength="400" aria-label="수정 요청 (선택)" placeholder="수정 요청 (선택) · 예: 도입을 짧게">` +
      `<button class="btn primary" type="button" data-action="revise"${previousSource ? " disabled" : ""}>다시 쓰기</button></div>` +
      `<p class="meta">원문 전체와 저장된 최신 작성 설정(평가 기준표·스타일)을 사용합니다. 요청을 비우면 새로 씁니다. 결과는 새 버전으로 덧붙입니다.</p>` +
      `<div class="sect-h">버전 ${revs.length}</div>` +
      revs
        .map(
          (r, i) =>
            `<details class="tver"><summary>${esc(KIND_KO[r.kind] || r.kind)} · ${esc(kst(r.created_at))} ${esc(r.note || "")}${r.meta && r.meta.score ? ` · 루브릭 ${esc(Number(r.meta.score.total).toFixed(1))}` : ""}${i === 0 ? " · 현재 버전" : ""}</summary>` +
            (r.meta && r.meta.comment ? `<p class="whisper">${esc(r.meta.comment)}</p>` : "") +
            `<div class="draft-text">${esc(r.content)}</div>` +
            (i === 0 ? "" : `<button class="btn" type="button" data-action="restore" data-value="${esc(r.rev_id)}">이 버전 복원</button>`) +
            `</details>`,
        )
        .join("")
    );
  }

  async function renderDrafts() {
    document.querySelectorAll("[data-draft-filter]").forEach((b) => b.setAttribute("aria-pressed", b.dataset.draftFilter === state.draftFilter ? "true" : "false"));
    const list = data.drafts.filter((r) => state.draftFilter !== "unpublished" || !r.published);
    const info = desk.paginate(list, state.draftsPage);
    state.draftsPage = info.page;
    setPager("drafts", info);
    if (!info.items.length) {
      $("draftList").innerHTML = `<div class="empty">${state.draftFilter === "unpublished" ? "발행 대기 중인 초안이 없습니다." : "아직 초안이 없습니다.<br>글감을 열어 방향을 고르고 <b>초안 쓰기</b>를 누르면 여기 쌓입니다."}</div>`;
      return;
    }
    const parts = await Promise.all(
      info.items.map(async (r) => {
        const d = r.draft;
        const open = state.openDraft === d.draft_id;
        const lab = desk.draftStateLabel(r);
        return (
          `<article class="dritem${open ? " open" : ""}" data-draft-card="${esc(d.draft_id)}">` +
          `<button class="row" type="button" data-dtoggle="${esc(d.draft_id)}" aria-expanded="${open}">` +
          `<span class="rowtext"><span class="row-meta"><span class="meta"><span class="st-flag ${lab.tone}">${lab.ko}</span></span>` +
          `<span class="meta row-date">${esc(kst(d.updated_at || d.created_at))}</span></span>` +
          `<span class="rowtitle">${esc(d.title || "(제목 없음)")}</span></span>` +
          `<span class="vtag">v${d.revisions.length || 1}</span><span class="chev" aria-hidden="true">›</span></button>` +
          (open ? `<div class="dbody">${await draftBodyHtml(r)}</div>` : "") +
          `</article>`
        );
      }),
    );
    $("draftList").innerHTML = parts.join("");
  }

  // ------------------------------------------------------------------ 발행 기록
  async function renderLedger() {
    const box = $("ledgerList");
    $("pub-query").value = state.pubQuery;
    const pubs = state.pubQuery ? await call("publications.list", { query: state.pubQuery, limit: 1000 }) : data.pubs;
    const info = desk.paginate(pubs, state.pubPage);
    state.pubPage = info.page;
    box.innerHTML =
      `<p class="meta">${info.total}개 · ${info.page} / ${info.pages}페이지</p>` +
      (info.items
        .map((p) => {
          const draft = data.drafts.find((r) => r.draft.draft_id === p.draft_id);
          const material = draft && data.materials.find((m) => m.id === draft.draft.material_id);
          const previousSource = material && M.draftFromPreviousSource(material, p.draft_id);
          return `<div class="lentry"><span class="lid">${esc(kst(p.published_at))}</span><strong>${esc(p.title)}</strong>` +
            (previousSource ? `<span class="flag tone-mute">이전 원문 기준</span>` : "") +
            `<p>${esc(p.summary || p.target || "")}</p><div class="btnrow">` +
            (isHttp(p.url) ? `<a class="btn" href="${esc(p.url)}">발행한 글 보기</a>` : "") +
            (p.draft_id ? `<button class="btn" type="button" data-open-draft="${esc(p.draft_id)}">초안 열기</button>` : "") +
            `</div></div>`;
        })
        .join("") || `<div class="empty">${state.pubQuery ? "검색 결과가 없습니다." : "아직 이 앱에서 발행한 글이 없습니다."}</div>`) +
      `<div class="btnrow"><button class="btn" type="button" data-list-page="pub" data-page="${info.page - 1}"${info.page <= 1 ? " disabled" : ""}>이전</button>` +
      `<button class="btn" type="button" data-list-page="pub" data-page="${info.page + 1}"${info.page >= info.pages ? " disabled" : ""}>다음</button></div>`;
  }

  // ------------------------------------------------------------------ 설정
  async function renderSettings() {
    const s = await wf.settings();
    const secrets = await call("secrets.status");
    const sources = await wf.sourcesView();
    const styleBoxes = Object.entries(core.ANGLE_STYLES)
      .map(([k, label]) => `<label class="chipcheck"><input type="checkbox" class="style" value="${esc(k)}"${s.angleStyles.includes(k) ? " checked" : ""}> ${esc(label)}</label>`)
      .join("");
    const keyline = (on, yes, no) => `<div class="keyline"><span class="${on ? "k-ok" : "k-warn"}">${on ? yes : no}</span></div>`;
    const snap = window.CCAMaterials.computeSnapshot(data.materials);
    const learned = window.CCAMaterials.directiveText(snap.rejected_angles);
    $("settingsBody").innerHTML =
      `<div class="sect"><h2>Gemini 키</h2><p class="note">키는 이 앱 전용 저장소에 보관됩니다. 화면·백업·기록에 다시 보여 주지 않지만, 기기 자체가 침해되면 읽힐 수 있습니다.</p>` +
      `<div class="field"><label for="gemini-key">Gemini API 키</label><input id="gemini-key" type="password" autocomplete="off" autocapitalize="off" spellcheck="false" class="secret" placeholder="새 키를 붙여 넣기"></div>` +
      keyline(secrets.gemini, "저장됨 — 값은 다시 보여 주지 않습니다", "저장된 키 없음") +
      `<div class="btnrow"><button class="btn primary" type="button" data-action="secret-save" data-value="gemini">이 기기에 저장</button><button class="btn" type="button" data-action="secret-clear" data-value="gemini">지우기</button></div></div>` +
      `<div class="sect"><h2>편집 설정</h2><p class="note">자료를 고를 때와 초안을 쓸 때 적용할 기준입니다.</p>` +
      `<div class="field"><label for="s-audience">독자층</label><input id="s-audience" type="text" value="${esc(s.audience)}"></div>` +
      `<div class="field"><label for="s-tone">톤</label><input id="s-tone" type="text" value="${esc(s.tone)}"></div>` +
      `<div class="field"><label for="s-banned">금지 구문 (쉼표로 구분)</label><input id="s-banned" type="text" value="${esc(s.bannedPhrases.join(", "))}"></div>` +
      `<div class="field"><label for="s-rejected">제외 키워드 (쉼표로 구분 · 들어간 자료는 새 제안을 만들지 않음)</label><input id="s-rejected" type="text" value="${esc((s.rejectedKeywords || []).join(", "))}"></div>` +
      `<p class="note">실증 요구: ${s.requireEvidence ? "켜짐" : "꺼짐"} — 아래 평가 기준표의 ‘구체적 수치·사례·출처 제시’ 선별 여부로 정합니다.</p>` +
      `<p class="note">방향 스타일(체크한 순서대로 1·2·3)</p><div class="chips">${styleBoxes}</div>` +
      `<div class="field"><label for="s-directive">전체 지침</label><textarea id="s-directive">${esc(s.directive)}</textarea></div>` +
      (learned ? `<p class="note">반복 거절에서 학습한 지침(보류 2회 또는 앞으로 빼기 1회)</p><pre class="learned">${esc(learned)}</pre>` : "") +
      `<div class="btnrow"><button class="btn primary" type="button" data-action="settings-save">설정 저장</button></div></div>` +
      panels.rubricSettingsHtml(rubric.view(s.rubric), ui.rubricEdit) +
      panels.sourcesHtml(sources, ui.collectBusy, ui.collectStatus) +
      `<div class="sect"><h2>GitHub 발행</h2><p class="note">초안함의 <b>GitHub Pages에 발행</b> 버튼은 여기 저장한 PAT(또는 발행할 때 입력한 PAT)로 GitHub에 커밋합니다. PAT은 이 앱 전용 저장소에 보관하며 기기 자체가 침해되면 읽힐 수 있습니다.</p>` +
      `<div class="field"><label for="pat-key">GitHub PAT (repo contents 쓰기)</label><input id="pat-key" type="password" autocomplete="off" autocapitalize="off" spellcheck="false" class="secret" placeholder="새 PAT를 붙여 넣기"></div>` +
      keyline(secrets.pat, "저장됨", "저장 안 함 — 발행할 때마다 입력") +
      `<div class="btnrow"><button class="btn primary" type="button" data-action="secret-save" data-value="pat">이 기기에 저장</button><button class="btn" type="button" data-action="secret-clear" data-value="pat">지우기</button></div>` +
      `<div class="field"><label for="s-repo">저장소 (owner/repository)</label><input id="s-repo" type="text" value="${esc(s.repo)}" autocapitalize="off"></div>` +
      `<div class="field"><label for="s-branch">브랜치</label><input id="s-branch" type="text" value="${esc(s.branch)}" autocapitalize="off"></div>` +
      `<div class="field"><label for="s-pages">Pages 기본 주소</label><input id="s-pages" type="url" value="${esc(s.pagesBase)}"></div>` +
      `<div class="btnrow"><button class="btn primary" type="button" data-action="settings-save">설정 저장</button></div></div>` +
      `<div class="sect"><h2>백업</h2><p class="note">글감·초안·버전·발행 기록·보강 대화·실행 기록·설정을 JSON으로 내보냅니다. 키·PAT는 포함하지 않습니다.</p>` +
      `<div class="btnrow"><button class="btn" type="button" data-action="export">JSON 내보내기</button></div><textarea id="export-box" class="export-box" hidden readonly></textarea>` +
      `<div class="field"><label for="import-box">백업 가져오기</label><textarea id="import-box" class="export-box" placeholder="내보낸 JSON을 붙여 넣으세요" autocapitalize="off" autocomplete="off" spellcheck="false"></textarea></div>` +
      `<p class="note">없는 항목만 더합니다. 기기에 있는 항목과 내용이 다르거나 형식이 틀리면 아무것도 바꾸지 않습니다. 키·PAT는 가져오지 않습니다.</p>` +
      `<div class="btnrow"><button class="btn" type="button" data-action="import">JSON 가져오기</button></div><p class="meta" role="status" id="importStatus"></p></div>`;
  }

  // ------------------------------------------------------------------ 라우팅
  async function renderDesk() {
    $("view-desk").hidden = state.view !== "desk";
    $("view-detail").hidden = state.view !== "detail";
    $("view-settings").hidden = state.view !== "settings";
    renderSummary();
    renderTabs();
    if (state.view === "detail") return renderDetail();
    if (state.view === "settings") return renderSettings();
    if (state.tab === "inbox") renderInbox();
    else if (state.tab === "drafts") await renderDrafts();
    else await renderLedger();
  }

  async function render() {
    closeMenus();
    try {
      await load();
      await renderDesk();
    } catch (e) {
      toast("화면을 불러오지 못했습니다: " + (e.message || e), true);
    }
  }

  function go(action, keepScroll) {
    const prevView = state.view;
    state = desk.navigate(state, action);
    render();
    if (!keepScroll || prevView !== state.view) window.scrollTo(0, 0);
  }

  const value = (id) => ($(id) || {}).value || "";

  function jobProgress(job) {
    if (state.view !== "detail" || state.detailId !== job.material_id) return;
    const box = $("jobBox");
    if (box) box.outerHTML = panels.jobPanelHtml(job);
  }

  async function followJob(id, started, doneMessage) {
    await render();
    started.promise
      .then((result) => {
        if (result && result.blocked) {
          toast(result.message, true);
          if (result.existing_id && result.existing_id !== id) return load().then(() => go({ type: "openMaterial", id: result.existing_id, materials: data.materials }));
        } else toast(doneMessage);
        return render();
      })
      .catch((e) => {
        toast(e.message || String(e), true);
        return render();
      });
  }

  const actions = {
    add: async () => {
      let out;
      try {
        out = await wf.addMaterial({ url: value("add-url"), title: value("add-title"), text: value("add-text") });
      } catch (e) {
        if (!(e instanceof window.CCAWorkflow.NeedsPasteError)) throw e;
        // 가져오지 못하면 입력을 유지한 채 본문 붙여넣기 칸을 연다(원본 needs_paste).
        const box = $("add-text");
        box.hidden = false;
        $("pasteToggle").setAttribute("aria-expanded", "true");
        if (!value("add-title") && e.info && e.info.title) $("add-title").value = e.info.title;
        box.focus();
        toast(e.message, true);
        return;
      }
      ["add-url", "add-title", "add-text"].forEach((id) => ($(id).value = ""));
      if (out.duplicate) {
        toast("이미 저장한 글감입니다 — 해당 글감을 엽니다");
        await load();
        return go({ type: "openMaterial", id: out.duplicate.id, materials: data.materials });
      }
      toast(out.material.status === "filtered" ? `저장했지만 게이트 보류: ${out.material.gate.reason}` : "글감을 추가했습니다");
      await load();
      go({ type: "openMaterial", id: out.material.id, materials: data.materials });
    },
    back: () => window.CCAApp.back(),
    analyze: async () => {
      const id = state.detailId;
      await followJob(id, await wf.startAnalysis(id, { onProgress: jobProgress }), "분석을 저장했습니다");
    },
    "replace-source": async () => {
      const id = state.detailId;
      if (!$("confirm-replace").checked) return toast("원문 교체 확인란을 먼저 체크해 주세요", true);
      const body = value("replace-body");
      const started = await wf.replaceSource(id, body, { confirm: true, onProgress: jobProgress });
      await followJob(id, started, "새 원문으로 바꿨습니다 · 방향을 다시 골라 주세요");
    },
    "force-adopt": async () => {
      const id = state.detailId;
      const m = await call("materials.get", { id });
      const changed = M.liveDecisions(m).pendingInvalidation;
      if (changed && !window.confirm("원문이 바뀐 글감입니다. 바뀐 원문을 확인했고, 그 원문으로 직접 고를까요?")) return;
      await wf.forceAdopt(id, { confirmSourceChange: changed });
      toast("직접 골랐습니다 · 원문에서 방향 3개와 질문 3개를 열었습니다");
      await render();
    },
    "cancel-analysis": async (btn) => {
      toast(wf.cancelAnalysis(btn.dataset.value));
      btn.disabled = true;
    },
    "export-run": async (btn) => {
      const run = await wf.getRun(btn.dataset.value);
      const text = JSON.stringify(run, null, 2);
      try {
        await call("share.text", { title: `analysis-run-${run.run_id}.json`, text });
      } catch (_e) {
        copyText(text);
      }
    },
    "enrich-send": async () => {
      const id = state.detailId;
      const input = Object.assign({}, ui.enrichInputs[id] || {});
      ui.enrichBusy[id] = true;
      ui.enrichMsg[id] = "";
      await renderDetail();
      try {
        const out = await wf.sendEnrichment(id, input);
        ui.enrichState[id] = out;
        ui.enrichInputs[id] = { draft: input.draft, direction: input.direction };
        ui.enrichMsg[id] = out.notice;
      } catch (e) {
        ui.enrichMsg[id] = e.message || "처리하지 못했습니다. 다시 시도해 주세요.";
      } finally {
        ui.enrichBusy[id] = false;
      }
      await render();
    },
    "rubric-memo": async () => {
      const r = await wf.rubricAction({ action: "memo", memo: value("rubricMemo") });
      toast(r.message);
      await render();
    },
    collect: async () => {
      ui.collectBusy = true;
      ui.collectStatus = "출처 목록을 가져오는 중…";
      await renderSettings();
      try {
        const report = await wf.collectNow({ onProgress: (msg) => { const el = $("collectStatus"); if (el) el.textContent = msg; } });
        ui.collectStatus = report.message;
        toast(report.message, !report.ok);
      } catch (e) {
        ui.collectStatus = e.message || String(e);
        toast(ui.collectStatus, true);
      } finally {
        ui.collectBusy = false;
      }
      await render();
    },
    "source-add": async () => {
      await wf.addSource({ id: value("src-id").trim(), name: value("src-name").trim(), type: value("src-type"), url: value("src-url").trim() });
      toast("출처를 추가했습니다");
      await render();
    },
    decide: async (btn) => {
      const action = btn.dataset.value;
      let reason = "";
      if (action === "reject") reason = window.prompt("제외 이유(선택)") || "";
      await wf.decide(state.detailId, action, reason);
      await render();
    },
    draft: async () => {
      const picked = document.querySelector('input[name="angle"]:checked');
      const angleId = picked && picked.value ? Number(picked.value) : null;
      toast("초안을 쓰는 중…");
      const draft = await wf.createDraft(state.detailId, { angleId, note: value("note") });
      delete ui.notes[state.detailId];
      if (draft.lint_problems.length) toast("초안 저장 · 검사 메모: " + draft.lint_problems.join(" / "));
      await load();
      go({ type: "openDraft", id: draft.draft_id, drafts: data.drafts });
    },
    revise: async () => {
      toast("새 버전을 쓰는 중…");
      const out = await wf.revise(state.openDraft, value("instruction"));
      toast(out.response_comment || "새 버전을 저장했습니다");
      await render();
    },
    restore: async (btn) => {
      await wf.restore(state.openDraft, btn.dataset.value);
      toast("선택한 버전을 새 버전으로 복원했습니다");
      await render();
    },
    copy: async () => {
      if (displaySaving) return toast("출처·인용 설정을 저장하는 중입니다");
      const d = await wf.decoratedDraft(state.openDraft);
      copyText(d.composed_content || d.content);
    },
    publish: async () => {
      if (displaySaving) return toast("출처·인용 설정을 저장하는 중입니다");
      if (!$("confirm-publish").checked) return toast("외부 발행 확인란을 먼저 체크해 주세요", true);
      toast("GitHub 에 올리는 중…");
      const res = await wf.publish(state.openDraft, { pat: value("pat"), remember: $("remember").checked });
      toast(res.alreadyPublished ? "이미 발행한 버전입니다" : "발행했습니다 · " + res.url);
      await render();
    },
    "pub-search": () => go({ type: "pubSearch", query: value("pub-query") }, true),
    "secret-save": async (btn) => {
      const name = btn.dataset.value;
      const input = $(name === "gemini" ? "gemini-key" : "pat-key");
      if (!input.value.trim()) return toast("빈 값은 저장하지 않습니다. 지우려면 지우기를 누르세요", true);
      await call("secrets.set", { name, value: input.value });
      input.value = "";
      toast("저장했습니다");
      await render();
    },
    "secret-clear": async (btn) => {
      if (!window.confirm("저장된 값을 지울까요?")) return;
      await call("secrets.clear", { name: btn.dataset.value });
      toast("지웠습니다");
      await render();
    },
    "settings-save": async () => {
      const styles = [...document.querySelectorAll("input.style:checked")].map((el) => el.value);
      await wf.saveSettings({
        audience: value("s-audience").trim(),
        tone: value("s-tone").trim(),
        bannedPhrases: value("s-banned").split(",").map((x) => x.trim()).filter(Boolean),
        rejectedKeywords: value("s-rejected").split(",").map((x) => x.trim()).filter(Boolean),
        angleStyles: styles.length ? styles : core.defaultSettings().angleStyles,
        directive: value("s-directive").trim(),
        repo: value("s-repo"),
        branch: value("s-branch"),
        pagesBase: value("s-pages").trim(),
      });
      toast("설정을 저장했습니다");
      await render();
    },
    import: async () => {
      const text = value("import-box");
      if (!text.trim()) return toast("가져올 백업 JSON을 붙여 넣어 주세요", true);
      try {
        const msg = panels.importSummaryText(await call("backup.import", { text }));
        await load();
        await render();
        const status = $("importStatus");
        if (status) status.textContent = msg;
        toast(msg);
      } catch (e) {
        // 거절 사유를 상자 아래에 남기고(붙여 넣은 내용은 유지), 알림은 공통 처리에 맡긴다.
        const status = $("importStatus");
        if (status) status.textContent = e.message || String(e);
        throw e;
      }
    },
    export: async () => {
      const box = $("export-box");
      box.value = await call("backup.export");
      box.hidden = false;
      copyText(box.value);
    },
  };

  document.addEventListener("click", (ev) => {
    const t = ev.target;
    const hit = (sel) => t.closest(sel);
    let el;
    if (!hit("#filterMenu, #filterBtn, #dotsMenu, #dotsBtn")) closeMenus();
    if ((el = hit("#filterBtn"))) return toggleMenu("filterMenu", "filterBtn");
    if ((el = hit("#dotsBtn"))) return toggleMenu("dotsMenu", "dotsBtn");
    if ((el = hit(".tab"))) return go({ type: "tab", tab: el.dataset.tab });
    if ((el = hit("[data-stat]"))) return go({ type: "stat", stat: el.dataset.stat });
    if ((el = hit("#settingsBtn"))) return go({ type: "settings" });
    if ((el = hit("[data-filter]"))) return go({ type: "filter", value: el.dataset.filter }, true);
    if ((el = hit("[data-draft-filter]"))) return go({ type: "draftFilter", value: el.dataset.draftFilter }, true);
    if ((el = hit("[data-list-page]"))) {
      if (el.disabled) return;
      state = desk.navigate(state, { type: "page", list: el.dataset.listPage, page: el.dataset.page });
      renderDesk().then(() => {
        const pager = $(el.dataset.listPage + "Pager");
        if (pager) pager.scrollIntoView({ block: "start" });
      });
      return;
    }
    if ((el = hit("#quickToggle"))) {
      const form = $("quickForm");
      form.hidden = !form.hidden;
      el.setAttribute("aria-expanded", form.hidden ? "false" : "true");
      el.textContent = form.hidden ? "＋ 글감 추가" : "닫기";
      if (!form.hidden) $("add-url").focus();
      return;
    }
    if ((el = hit("#pasteToggle"))) {
      const box = $("add-text");
      box.hidden = !box.hidden;
      el.setAttribute("aria-expanded", box.hidden ? "false" : "true");
      return;
    }
    if ((el = hit("[data-enrich-apply]"))) return enrichApply(el.dataset.enrichApply, el.dataset.mode);
    if ((el = hit("[data-enrich-draft]"))) return enrichToDraft(el.dataset.enrichDraft);
    if ((el = hit("[data-genre]"))) return rubricDo({ action: "use_genre", genre: el.dataset.genre });
    if ((el = hit("[data-use-id]"))) return rubricDo({ action: "toggle_use", id: el.dataset.useId, track: el.dataset.useTrack });
    if ((el = hit("[data-rubric-edit]"))) {
      ui.rubricEdit = ui.rubricEdit === el.dataset.rubricEdit ? null : el.dataset.rubricEdit;
      return renderSettings();
    }
    if ((el = hit("[data-rubric-save]"))) {
      const ta = document.querySelector(`textarea[data-rubric-prompt="${el.dataset.rubricSave}"]`);
      return rubricDo({ action: "override", id: el.dataset.rubricSave, prompt: ta ? ta.value : "" }, true);
    }
    if ((el = hit("[data-rubric-clear]"))) return rubricDo({ action: "override", id: el.dataset.rubricClear, prompt: "" }, true);
    if ((el = hit("[data-source-remove]"))) {
      if (!window.confirm("이 출처를 목록에서 지울까요? 이미 모은 글감은 그대로 남습니다.")) return;
      return busy(el, () => wf.removeSource(el.dataset.sourceRemove).then(render));
    }
    if ((el = hit("[data-action]"))) {
      ev.preventDefault();
      const fn = actions[el.dataset.action];
      if (fn) busy(el.closest(".dbody, .sect, .quick, #detailBody") || el, () => fn(el));
      return;
    }
    if ((el = hit("[data-dtoggle]"))) return go({ type: "toggleDraft", id: el.dataset.dtoggle }, true);
    if ((el = hit("[data-open-material]"))) return go({ type: "openMaterial", id: el.dataset.openMaterial, materials: data.materials });
    if ((el = hit("[data-open-draft]"))) return go({ type: "openDraft", id: el.dataset.openDraft, drafts: data.drafts });
  });

  document.addEventListener("change", (ev) => {
    if (ev.target.name === "angle") {
      document.querySelectorAll(".angle").forEach((l) => l.classList.toggle("on", !!l.querySelector('input[name="angle"]:checked')));
    } else if (ev.target.dataset && ev.target.dataset.draftDisplay) {
      const input = ev.target;
      const saved = !input.checked;
      if (displaySaving) {
        input.checked = saved;
        return;
      }
      displaySaving = true;
      wf.setDisplay(input.dataset.draftDisplay, input.dataset.field, input.checked)
        .then(() => {
          displaySaving = false;
          return render();
        })
        .catch((e) => {
          displaySaving = false;
          input.checked = saved;
          toast((e && e.message) || "표시 설정을 저장하지 못했습니다", true);
        });
    } else if (ev.target.dataset && ev.target.dataset.sourceToggle) {
      const input = ev.target;
      wf.toggleSource(input.dataset.sourceToggle, input.checked)
        .then(() => toast(`출처를 ${input.checked ? "켰습니다" : "껐습니다"}`))
        .catch((e) => {
          input.checked = !input.checked;
          toast(e.message || String(e), true);
        });
    } else if (ev.target.dataset && ev.target.dataset.enrichInput && state.detailId) {
      ui.enrichInputs[state.detailId] = ui.enrichInputs[state.detailId] || {};
      ui.enrichInputs[state.detailId][ev.target.dataset.enrichInput] = ev.target.value;
    } else if (ev.target.id === "confirm-replace") {
      const btn = document.querySelector('[data-action="replace-source"]');
      if (btn) btn.disabled = !ev.target.checked;
    } else if (ev.target.id === "confirm-publish") {
      const btn = document.querySelector('[data-action="publish"]');
      if (btn) btn.disabled = !ev.target.checked;
    }
  });

  document.addEventListener("keydown", (ev) => {
    // 한 줄 입력의 Enter 는 실행, 한글 조합 중 Enter 는 무시(데스크톱 미니앱과 같은 규칙).
    if (ev.key !== "Enter" || ev.isComposing || ev.keyCode === 229 || ev.target.tagName !== "INPUT") return;
    const id = ev.target.id;
    const TARGETS = {
      "add-url": "add", "add-title": "add", "pub-query": "pub-search", instruction: "revise",
      enrichUrl: "enrich-send", enrichTitle: "enrich-send", enrichDirection: "enrich-send",
      "src-url": "source-add", "src-name": "source-add", "src-id": "source-add",
    };
    const target = TARGETS[id] ? `[data-action="${TARGETS[id]}"]` : null;
    if (!target) return;
    ev.preventDefault();
    document.querySelector(target).click();
  });

  async function rubricDo(data, closeEditor) {
    try {
      const r = await wf.rubricAction(data);
      if (closeEditor) ui.rubricEdit = null;
      toast(r.message);
      await renderSettings();
    } catch (e) {
      toast(e.message || String(e), true);
    }
  }

  async function enrichApply(cid, mode) {
    const id = state.detailId;
    if (ui.enrichBusy[id]) return;
    ui.enrichBusy[id] = true;
    await renderDetail();
    try {
      const out = await wf.applyEnrichment(id, cid, mode);
      ui.enrichState[id] = out;
      ui.enrichMsg[id] = out.notice;
    } catch (e) {
      ui.enrichMsg[id] = e.message || "반영하지 못했습니다.";
    } finally {
      ui.enrichBusy[id] = false;
    }
    await render();
  }

  async function enrichToDraft(cid) {
    const id = state.detailId;
    const drafts = data.drafts.filter((r) => r.draft.material_id === id);
    if (ui.enrichBusy[id] || !drafts.length) return;
    const target = (ui.enrichInputs[id] || {}).draft || drafts[0].draft_id;
    ui.enrichBusy[id] = true;
    ui.enrichMsg[id] = "초안의 새 버전을 작성하고 있습니다…";
    await renderDetail();
    try {
      await wf.enrichDraft(target, cid);
      ui.enrichBusy[id] = false;
      toast("보강 내용을 새 초안 버전에 반영했습니다");
      await load();
      return go({ type: "openDraft", id: target, drafts: data.drafts });
    } catch (e) {
      ui.enrichBusy[id] = false;
      ui.enrichMsg[id] = e.message || "초안에 반영하지 못했습니다.";
      await renderDetail();
    }
  }

  // <details> 의 toggle 은 버블링되지 않아 캡처 단계에서 받는다. 처음 펼칠 때 대화를 불러온다.
  document.addEventListener(
    "toggle",
    (ev) => {
      if (ev.target.id !== "enrichmentPanel" || !state.detailId) return;
      const id = state.detailId;
      ui.enrichOpen[id] = ev.target.open;
      if (ev.target.open && !ui.enrichState[id]) {
        ui.enrichState[id] = { messages: [], candidates: [], version: 0 };
        wf.getEnrichment(id)
          .then((st) => {
            ui.enrichState[id] = st;
            if (state.detailId === id) return renderDetail();
          })
          .catch((e) => {
            ui.enrichMsg[id] = e.message || "대화를 불러오지 못했습니다.";
          });
      }
    },
    true,
  );

  document.addEventListener("input", (ev) => {
    const t = ev.target;
    if (t.dataset && t.dataset.enrichInput && state.detailId) {
      ui.enrichInputs[state.detailId] = ui.enrichInputs[state.detailId] || {};
      ui.enrichInputs[state.detailId][t.dataset.enrichInput] = t.value;
    } else if (t.id === "note" && state.detailId) {
      ui.notes[state.detailId] = t.value;
    }
  });

  window.CCAApp = {
    back() {
      closeMenus();
      const r = desk.back(state);
      if (!r.handled) return false;
      state = r.state;
      render();
      window.scrollTo(0, 0);
      return true;
    },
  };

  render();
})();
