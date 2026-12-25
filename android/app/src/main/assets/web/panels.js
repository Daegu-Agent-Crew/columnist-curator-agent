/*
 * 화면 조각 — 분석 진행·자료 분석 결과·자료 보강 대화·평가 기준표·글감 출처·초안 평가. 순수 함수(HTML 문자열)만 둔다.
 * 원본: mini_app/index.html materialReviewHtml · enrichmentHtml · rubricRow · sourceCollect · 분석 진행 상태(status) 막대.
 * WebView(window.CCAPanels)와 Node 테스트(module.exports)가 같은 파일을 쓴다. 모든 값은 esc 로 감싼다.
 */
(function (root, factory) {
  const req = typeof require === "function" ? require : null;
  const api = factory(root.CCARubric || (req && req("./rubric.js")), root.CCAMaterials || (req && req("./materials.js")), root.CCADesk || (req && req("./desk.js")));
  if (typeof module !== "undefined" && module.exports) module.exports = api;
  else root.CCAPanels = api;
})(typeof self !== "undefined" ? self : this, function (R, M, desk) {
  "use strict";

  function esc(v) {
    return String(v == null ? "" : v).replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c]);
  }
  const kst = (iso) => desk.kstStamp(iso) || String(iso || "");
  const isHttp = (url) => /^https?:\/\//i.test(String(url || ""));

  // ---------------------------------------------------------------- 분석 진행
  function jobPanelHtml(job) {
    if (!job) return "";
    const running = job.status === "running";
    const pct = job.total ? Math.round((job.read / job.total) * 100) : 0;
    const label = { running: "분석 중", completed: "분석 완료", failed: "분석 실패", cancelled: "분석 취소됨", skipped: "모델을 부르지 않음" }[job.status] || job.status;
    return (
      `<div class="jobbox ${esc(job.status)}" role="status" aria-live="polite" id="jobBox">` +
      `<div class="jobhead"><strong>${esc(label)}</strong>${job.total ? `<span class="meta">원문 ${esc(job.read)}/${esc(job.total)}구간</span>` : ""}</div>` +
      (job.total ? `<progress class="jobbar" max="100" value="${pct}" aria-label="읽은 원문 구간">${pct}%</progress>` : "") +
      (job.progress && job.progress !== label ? `<p class="jobmsg" id="jobMsg">${esc(job.progress)}</p>` : "") +
      `<div class="btnrow">` +
      (running ? `<button class="linkbtn" type="button" data-action="cancel-analysis" data-value="${esc(job.job_id)}">분석 취소</button>` : "") +
      (!running && job.run_id ? `<button class="linkbtn" type="button" data-action="export-run" data-value="${esc(job.run_id)}">JSON 기록 내려받기</button>` : "") +
      `</div></div>`
    );
  }

  // ---------------------------------------------------------------- 자료 분석 결과
  const CHECK_KO = { quote_found: "근거 구절 찾음", needs_review: "원문 확인 필요" };
  const RESULT_KO = { pass: "충족", needs_work: "보완 필요", not_applicable: "해당 없음" };
  const REC_KO = { recommend: "글쓰기 자료 추천", hold: "현재 기준에서 보류", duplicate: "이미 쓴 이야기" };

  function criterionName(id) {
    return ((R.SUBS[id] || R.FUN[id]) || {}).name || id;
  }

  function briefHtml(m) {
    const b = m.material_brief;
    if (!b) return "";
    const meta = m.analysis_meta || {};
    const materials = b.materials.map((x, i) => {
      const check = x.source_check || {};
      return (
        `<li class="material-entry"><div class="mhead"><span class="flag">${esc(x.kind)}</span><strong>${esc(i + 1)}. ${esc(x.title)}</strong></div>` +
        `<p>${esc(x.content)}</p><blockquote class="fquote">“${esc(x.source_quote)}”</blockquote>` +
        `<div class="check ${esc(check.status)}">${esc(CHECK_KO[check.status] || "확인 필요")} · 구간 ${esc(x.chunk_id + 1)} — ${esc(check.reason)}</div>` +
        (x.caveat ? `<p class="whisper">주의: ${esc(x.caveat)}</p>` : "") +
        `</li>`
      );
    }).join("");
    const criteria = b.criteria.map((c) => `<li><span class="flag ${c.result === "pass" ? "tone-good" : c.result === "needs_work" ? "tone-warn" : "tone-mute"}">${esc(RESULT_KO[c.result] || c.result)}</span> <b>${esc(criterionName(c.criterion_id))}</b> — ${esc(c.reason)}</li>`).join("");
    return (
      `<section class="claimblock"><h2>요약</h2><p class="brief-summary">${esc(b.summary)}</p>` +
      `<p class="whisper">${esc(REC_KO[b.recommendation] || b.recommendation)} · ${esc(b.reason)}</p>` +
      `<p class="whisper">자료 유형 ${esc(b.source_kind)} · 원문 ${esc(meta.chars)}자 · ${esc(meta.chunks_read)}/${esc(meta.chunks)}구간 모두 읽음 · ${esc(meta.model)}</p>` +
      (b.source_title || m.source_title ? `<p class="whisper">원출처 제목: ${esc(m.source_title || b.source_title)}</p>` : "") +
      `</section>` +
      `<section class="claimblock"><h2>원문 재료</h2><ul class="facts">${materials}</ul>` +
      (b.source_review_count ? `<p class="whisper">원문 확인이 필요한 재료 ${esc(b.source_review_count)}개</p>` : "") +
      `</section>` +
      (criteria ? `<section class="claimblock"><h2>평가 <span class="meta">사용자 선별 기준</span></h2><ul class="crit">${criteria}</ul></section>` : "") +
      (b.limitations.length ? `<section class="claimblock"><h2>한계</h2><ul class="facts">${b.limitations.map((l) => `<li>${esc(l)}</li>`).join("")}</ul></section>` : "") +
      `<details class="sourcefold"><summary>구간별 요약<span>${esc(b.part_notes.length)}구간</span></summary><ol class="parts">${b.part_notes.map((p) => `<li>구간 ${esc(p.chunk_id + 1)} · ${esc(p.summary)}</li>`).join("")}</ol></details>`
    );
  }

  function runsHtml(m) {
    const runs = m.analysis_runs || [];
    if (!runs.length) return "";
    return (
      `<details class="sourcefold"><summary>실행 기록<span>${esc(runs.length)}건</span></summary><div class="runlist">` +
      runs.map((id, i) => `<div class="btnrow"><span class="meta">${i === 0 ? "최근 · " : ""}${esc(id)}</span><button class="btn" type="button" data-action="export-run" data-value="${esc(id)}">JSON 기록 내려받기</button></div>`).join("") +
      `<p class="whisper">실행 기록에는 원문 해시·읽은 구간·사용자 기준·결과가 들어가며 Gemini 키는 들어가지 않습니다.</p></div></details>`
    );
  }

  function sourceNotesHtml(m) {
    let html = "";
    if (m.collect) html += `<div class="flags"><span class="flag">${esc(m.collect.source_name)} 수집</span>${m.collect.summary_only ? '<span class="flag tone-warn">요약만 확보</span>' : ""}</div>`;
    if (m.source_note) html += `<div class="warn"><div class="wlab">수집 메모</div><p class="wtext">${esc(m.source_note)}</p></div>`;
    if (m.topic_url && isHttp(m.topic_url) && m.topic_url !== m.url) html += `<p class="dmeta">GeekNews 토픽: <a href="${esc(m.topic_url)}">${esc(m.topic_url)}</a></p>`;
    const diag = (m.fetch && m.fetch.diagnostics) || [];
    if (diag.length) html += `<p class="whisper">수집 단계: ${diag.map((d) => `${esc(d.step)} ${d.ok ? "O" : "X"}`).join(" · ")}</p>`;
    return html;
  }

  // ---------------------------------------------------------------- 자료 보강
  function enrichmentHtml(m, state, inputs, drafts, busy, message, open) {
    const st = state || M.emptyEnrichment();
    const inp = inputs || {};
    const dis = busy ? " disabled" : "";
    const cards = st.candidates.map((r) => {
      const label = M.LABELS[r.kind] || r.kind;
      return (
        `<div class="material-entry"><strong>${esc(label)} · ${r.accepted ? "반영됨" : "보강 후보"}</strong>` +
        `<p class="whisper">${esc(r.title)}${r.url ? ` · ${esc(r.url)}` : ""}</p><p class="whisper">${esc(r.note)}</p>` +
        `<details><summary>내용 보기 (${esc(String(r.body || "").length)}자)</summary><div class="sourcebody">${esc(r.body)}</div></details>` +
        `<div class="btnrow"><button class="btn" type="button" data-enrich-apply="${esc(r.id)}" data-mode="${r.accepted ? "remove" : "add"}"${dis}>${r.accepted ? "자료에서 빼기" : "자료에 추가"}</button>` +
        `<button class="btn" type="button" data-enrich-draft="${esc(r.id)}"${busy || !drafts.length ? " disabled" : ""}>초안에 반영</button>` +
        (!r.accepted ? `<button class="linkbtn" type="button" data-enrich-apply="${esc(r.id)}" data-mode="delete"${dis}>후보 삭제</button>` : "") +
        `</div></div>`
      );
    }).join("");
    const messages = st.messages.map((x) => `<div class="chat ${x.role === "user" ? "me" : "ai"}"><span class="meta">${x.role === "user" ? "나" : "AI · 사실 검증 전"} · ${esc(kst(x.at))}</span><p>${esc(x.text)}</p></div>`).join("");
    const draftSelect = drafts.length > 1
      ? `<label for="enrichDraft">반영할 초안</label><select id="enrichDraft" data-enrich-input="draft"${dis}>${drafts.map((d) => `<option value="${esc(d.draft_id)}"${inp.draft === d.draft_id ? " selected" : ""}>${esc(d.angle_label || d.draft_id)} · ${esc(kst(d.updated_at || d.created_at))}</option>`).join("")}</select>`
      : "";
    return (
      `<details class="sourcefold enrichment" id="enrichmentPanel"${open ? " open" : ""}><summary>AI와 자료 보강<span>${esc((m.supplements || []).length)}개 반영</span></summary>` +
      `<p class="whisper">현재 원문과 선택한 방향, 추가 후보를 참고해 대화합니다. 인터넷 검색은 하지 않습니다. AI 제안은 자동으로 사실·출처·인용이 되지 않습니다.</p>` +
      draftSelect +
      `<div class="enrichment-sources">${cards || '<p class="whisper">아직 보강 후보가 없습니다.</p>'}</div>` +
      `<div class="enrichment-chat" aria-live="polite">${messages}</div>` +
      `<label for="enrichMessage">AI에게 물어보기</label><textarea id="enrichMessage" data-enrich-input="message" maxlength="3000" placeholder="예: 이 자료에서 부족한 근거는? 아래 자료와 비교해 줘."${dis}>${esc(inp.message || "")}</textarea>` +
      `<label for="enrichDirection">이번 대화의 방향 (선택)</label><input id="enrichDirection" type="text" data-enrich-input="direction" maxlength="500" autocomplete="off" value="${esc(inp.direction || "")}"${dis}>` +
      `<details${inp.url || inp.body ? " open" : ""}><summary>자료 보태기 (URL · 본문 · 내 경험)</summary>` +
      `<label for="enrichUrl">원문 URL (선택)</label><input id="enrichUrl" type="url" data-enrich-input="url" autocomplete="off" placeholder="https://…" value="${esc(inp.url || "")}"${dis}>` +
      `<label for="enrichTitle">제목 (선택)</label><input id="enrichTitle" type="text" data-enrich-input="title" autocomplete="off" maxlength="200" value="${esc(inp.title || "")}"${dis}>` +
      `<label for="enrichKind">직접 입력하는 내용의 종류</label><select id="enrichKind" data-enrich-input="kind"${dis}><option value="excerpt">출처에서 가져온 본문</option><option value="experience"${inp.kind === "experience" ? " selected" : ""}>내 경험·메모</option></select>` +
      `<label for="enrichBody">본문 또는 경험 (선택)</label><textarea id="enrichBody" data-enrich-input="body" maxlength="60000" placeholder="원문과 구분해 저장합니다."${dis}>${esc(inp.body || "")}</textarea></details>` +
      `<div class="btnrow"><button class="btn primary" type="button" data-action="enrich-send"${dis}>${busy ? "처리 중…" : "보내기"}</button></div>` +
      `<p class="meta" role="status">${esc(message || (busy ? "자료 확인과 AI 응답을 기다리고 있습니다." : "질문 없이 자료만 보내면 AI 호출 없이 보강 후보에 담습니다."))}</p>` +
      `<p class="whisper">대화 최근 40개 표시 · 모델 문맥 최근 12개 · 후보 최대 40개 · 반영 자료 최대 12개 · 원자료 포함 120,000자 이내</p></details>`
    );
  }

  // ---------------------------------------------------------------- 초안 평가
  const STYLE_KO = { applied: "반영됨", needs_work: "보완 필요", not_applicable: "해당 없음", unchecked: "검토 못 함" };

  function draftScoreHtml(meta) {
    if (!meta || !meta.score) return "";
    const s = meta.score;
    const styles = Object.entries(s.fun_scores || {});
    return (
      `<div class="scorebox"><div class="drow"><span class="flag ${s.verdict === "PASS" ? "tone-good" : "tone-warn"}">루브릭 ${esc(s.verdict)} ${esc(Number(s.total).toFixed(1))}</span>` +
      `<span class="meta">통과 기준 ${esc(Number(s.threshold).toFixed(1))} · 같은 글이면 같은 점수(규칙 채점)</span></div>` +
      ((s.priority_fixes || []).length ? `<ul class="problems">${s.priority_fixes.map((p) => `<li>${esc(p)}</li>`).join("")}</ul>` : "") +
      (styles.length
        ? `<div class="sect-h">스타일 검토 <span class="meta">별도 AI 검토 · 재미나 사실 정확성을 보장하는 점수가 아닙니다</span></div><ul class="crit">` +
          styles.map(([, r]) => `<li><span class="flag ${r.status === "applied" ? "tone-good" : r.status === "needs_work" ? "tone-warn" : "tone-mute"}">${esc(STYLE_KO[r.status] || r.status)}</span> <b>${esc(r.name)}</b> — ${esc(r.reason)}${(r.evidence || []).map((e) => `<blockquote class="fquote">“${esc(e)}”</blockquote>`).join("")}</li>`).join("") +
          `</ul>` + ((s.style_review || {}).repair_used ? '<p class="whisper">선택한 스타일을 한 번 더 보완했습니다.</p>' : (s.style_review || {}).repair_attempted ? '<p class="whisper">보완을 시도했지만 나아지지 않아 원래 본문을 유지했습니다.</p>' : "")
        : "") +
      `</div>`
    );
  }

  // ---------------------------------------------------------------- 평가 기준표(설정)
  function rubricRow(item, metaText, openEdit) {
    const btn = (track, on) => `<button type="button" class="usebtn${on ? " on" : ""}" data-use-id="${esc(item.id)}" data-use-track="${track}" aria-pressed="${on}">${track === "select" ? "선별" : "작성"}</button>`;
    return (
      `<div class="rrow"><div class="rmain"><strong>${esc(item.name)}</strong><span class="meta">${esc(metaText)}${item.override ? " · 사용자 프롬프트" : ""}</span>` +
      `<span class="whisper">${esc(item.override || item.description)}</span></div>` +
      `<div class="ruse">${btn("select", item.select)}${btn("write", item.write)}` +
      `<button class="redit${item.override ? " has" : ""}" type="button" data-rubric-edit="${esc(item.id)}" aria-label="${esc(item.name)} 항목 프롬프트" aria-expanded="${openEdit === item.id}">✎</button></div>` +
      (openEdit === item.id
        ? `<div class="rprompt"><textarea autocomplete="off" data-rubric-prompt="${esc(item.id)}" maxlength="600" placeholder="이 항목에서 특별히 원하는 것을 한두 문장으로">${esc(item.override || "")}</textarea>` +
          `<div class="btnrow"><button class="btn primary" type="button" data-rubric-save="${esc(item.id)}">저장</button><button class="btn" type="button" data-rubric-clear="${esc(item.id)}">지우기</button></div></div>`
        : "") +
      `</div>`
    );
  }

  function rubricSettingsHtml(view, openEdit) {
    const genres = view.genres.map((g) => `<button type="button" class="chipbtn${g.key === view.state.genre ? " on" : ""}" data-genre="${esc(g.key)}" aria-pressed="${g.key === view.state.genre}">${esc(g.label)}</button>`).join("");
    const cats = view.categories.map((c) => (
      `<div class="rgroup"><div class="rgroup-head"><h4>${esc(c.name)}</h4><span>${c.active ? `비중 ${esc(Number(c.weight).toFixed(2))}` : "사용 안 함"}</span></div>` +
      c.subcriteria.map((s) => rubricRow(s, `비중 ${Number(s.weight || 0).toFixed(2)}${s.cap_rule ? " · 상한 70" : ""}`, openEdit)).join("") + `</div>`
    )).join("");
    const fun = view.fun_criteria.map((f) => rubricRow(f, f.recommended ? "추천" : "별도 검토", openEdit)).join("");
    return (
      `<div class="sect"><h2>평가 기준표 <span class="keyline">v${esc(view.version)} · 통과 ${esc(Number(view.pass_threshold).toFixed(1))} · 선별 ${esc(view.counts.select)} · 작성 ${esc(view.counts.write)}</span></h2>` +
      `<p class="note"><b>선별</b>에 켠 항목은 자료 분석의 판단 기준(원문 구간 분석의 criteria)에, <b>작성</b>에 켠 항목은 초안·다시 쓰기의 작성 지시와 규칙 채점에 들어갑니다. ‘구체적 수치·사례·출처 제시’를 선별에 켜면 코드 게이트도 실증(수치·시기·기관)을 요구합니다.</p>` +
      `<div class="chips">${genres}</div>${cats}` +
      `<div class="rgroup"><div class="rgroup-head"><h4>재미 · 스타일</h4><span>점수 미합산 · 작성에 켜면 별도 AI 검토</span></div>${fun}</div>` +
      `<div class="rgroup"><div class="rgroup-head"><h4>전체 추가 지침</h4><span>모든 글에 항상 적용</span></div>` +
      `<textarea id="rubricMemo" maxlength="1200" placeholder="예: 존댓말 대신 평서체로 쓴다">${esc(view.state.memo)}</textarea>` +
      `<div class="btnrow"><button class="btn primary" type="button" data-action="rubric-memo">지침 저장</button></div></div></div>`
    );
  }

  // ---------------------------------------------------------------- 글감 출처(설정)
  function sourcesHtml(view, busy, status) {
    const last = view.last_run || {};
    const rows = view.sources.map((s) => (
      `<div class="srcrow"><label class="check-line"><input type="checkbox" data-source-toggle="${esc(s.id)}"${s.enabled ? " checked" : ""}${busy ? " disabled" : ""}> <b>${esc(s.name)}</b></label>` +
      `<span class="meta">${esc(s.type)} · 최대 ${esc(s.limit)}건 · ${esc(s.url)}</span>` +
      `<button class="linkbtn" type="button" data-source-remove="${esc(s.id)}"${busy ? " disabled" : ""}>삭제</button></div>`
    )).join("");
    const lastHtml = last.at
      ? `<div class="srcreport"><p class="meta">마지막 수집 ${esc(kst(last.at))} · ${esc(last.message || "")}</p>` +
        (last.sources || []).map((r) => `<p class="whisper">${esc(r.name)}: 가져옴 ${esc(r.fetched)} · 신규 ${esc(r.new)} · 중복 ${esc(r.duplicates)}${r.error ? ` · 오류 ${esc(r.error)}` : ""}</p>`).join("") +
        ((last.new || []).length ? `<div class="sect-h">신규</div>` + last.new.map((n) => `<button class="row" type="button" data-open-material="${esc(n.material_id)}"><span class="rowtext"><span class="rowtitle">${esc(n.title)}</span><span class="meta">${n.summary_only ? "요약만 확보 · " : ""}${esc(n.url)}</span></span><span class="chev" aria-hidden="true">›</span></button>`).join("") : "") +
        ((last.duplicates || []).length ? `<div class="sect-h">중복</div>` + last.duplicates.map((d) => d.material_id
          ? `<button class="row" type="button" data-open-material="${esc(d.material_id)}"><span class="rowtext"><span class="rowtitle">${esc(d.title)}</span><span class="meta">${esc(d.location)}</span></span><span class="chev" aria-hidden="true">›</span></button>`
          : `<p class="whisper">${esc(d.title)} · ${esc(d.location)}</p>`).join("") : "") +
        `</div>`
      : `<p class="whisper">아직 수집하지 않았습니다.</p>`;
    return (
      `<div class="sect"><h2>글감 출처</h2><p class="note">켜 둔 출처에서 자료를 수집해 글감 목록에 담습니다. 수집만으로 AI 분석을 실행하지 않으며, 글감을 열어 ‘수집 자료 분석’을 누르면 됩니다. 중복은 이미 수집한 자료입니다. 접근이 막힌 글은 우회하지 않고 피드 요약만 담습니다. 예약 수집은 하지 않습니다.</p>` +
      rows +
      `<div class="btnrow"><button class="btn primary" type="button" data-action="collect"${busy ? " disabled" : ""}>${busy ? "가져오는 중…" : "지금 가져오기"}</button></div>` +
      `<p class="meta" role="status" id="collectStatus">${esc(status || "")}</p>` + lastHtml +
      `<details><summary>출처 추가</summary>` +
      `<div class="field"><label for="src-id">id (영문 소문자)</label><input id="src-id" type="text" autocapitalize="off" autocomplete="off"></div>` +
      `<div class="field"><label for="src-name">이름</label><input id="src-name" type="text" autocomplete="off"></div>` +
      `<div class="field"><label for="src-type">종류</label><select id="src-type"><option value="rss">RSS</option><option value="atom">Atom</option><option value="web">목록 페이지</option><option value="github">GitHub 저장소</option></select></div>` +
      `<div class="field"><label for="src-url">주소 (https://)</label><input id="src-url" type="url" autocapitalize="off" autocomplete="off"></div>` +
      `<div class="btnrow"><button class="btn" type="button" data-action="source-add">출처 추가</button></div></details></div>`
    );
  }

  /** backup.import 결과(Kotlin ImportPlan.summary)를 한 줄로. */
  function importSummaryText(r) {
    const parts = [];
    if (r.materials) parts.push(`글감 ${r.materials}`);
    if (r.drafts) parts.push(`초안 ${r.drafts}(버전 ${r.revisions})`);
    if (r.publications) parts.push(`발행 기록 ${r.publications}`);
    if (r.docs) parts.push(`대화·실행 기록 ${r.docs}`);
    if (r.settings) parts.push("설정");
    const head = parts.length ? "백업을 가져왔습니다: " + parts.join(" · ") : "새로 가져올 항목이 없습니다";
    const tail = [];
    if (r.skipped) tail.push(`이미 같은 항목 ${r.skipped}개 건너뜀`);
    if (r.dropped_secret_keys) tail.push(`키처럼 보이는 설정 ${r.dropped_secret_keys}개 제외`);
    return [head].concat(tail).join(" · ");
  }

  return { esc, jobPanelHtml, briefHtml, runsHtml, sourceNotesHtml, enrichmentHtml, draftScoreHtml, rubricRow, rubricSettingsHtml, sourcesHtml, importSummaryText };
});
