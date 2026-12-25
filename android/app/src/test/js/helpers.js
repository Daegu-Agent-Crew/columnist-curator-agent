// 테스트용 가짜 Kotlin 브리지 — SqliteStore·AppServices 와 같은 계약(버전 충돌·참조·메타)을 메모리로 흉내 낸다.
// 실제 Gemini·GitHub 는 부르지 않는다. fakeGemini 는 프롬프트 종류별로 정해진 JSON/본문을 돌려준다.
const core = require("../../main/assets/web/core.js");

const ARTICLE =
  "2024년 3월 쿠팡 물류센터 37곳 중 12곳이 야간 분류를 자동화했다. 현장 관리자 김민수 씨는 \"오분류가 절반으로 줄었다\"고 말했다.";

const DRAFT_TEXT = "첫 본문이다. 2024년 3월 물류센터 12곳이 야간 분류를 바꿨다는 사실에서 출발한다.\n\n둘째 문단은 관리자 증언을 다룬다.";
const REVISED_TEXT = "고친 본문이다. 도입을 줄이고 물류센터 12곳의 변화를 첫 문장에 두었다.\n\n둘째 문단은 그대로 둔다.";

function lastJson(prompt) {
  const lines = String(prompt).trim().split("\n");
  return JSON.parse(lines[lines.length - 1]);
}

/** 프롬프트 종류를 보고 응답한다. overrides 의 같은 이름 함수가 있으면 그것을 쓴다. */
function fakeGemini(overrides = {}) {
  const log = [];
  const handler = (a) => {
    const p = a.prompt;
    let kind;
    if (p.includes("이번에는 구간")) kind = "read";
    else if (p.includes("part_notes 를 종합해")) kind = "synthesis";
    else if (p.startsWith("[독립 스타일 검토]")) kind = "styleReview";
    else if (p.includes("[스타일 보완 — 최대 한 번]")) kind = "styleRepair";
    else if (p.startsWith("당신은 현재 글감만 다루는 한국어 편집 보조다")) kind = "enrich";
    else if (p.includes("[수정 지시]")) kind = "revise";
    else kind = "draft";
    log.push({ kind, args: a });
    if (overrides[kind]) return overrides[kind](a, log);
    switch (kind) {
      case "read": {
        const { chunks } = lastJson(p);
        return { model: "m-read", text: JSON.stringify({ parts: chunks.map((c) => ({ chunk_id: c.chunk_id, summary: `구간 ${c.chunk_id} 요약`, candidates: [{ title: "재료", kind: "사건", content: c.text.slice(0, 30), source_quote: c.text.slice(0, 30), caveat: "" }] })) }) };
      }
      case "synthesis": {
        const { editorial_context: ctx, candidate_materials: cands } = lastJson(p);
        return {
          model: "m-syn",
          text: JSON.stringify({
            title: "야간 분류 자동화 12곳의 현장",
            source_kind: "뉴스·보고서",
            summary: "물류센터 일부가 야간 분류를 자동화했다.",
            materials: cands.slice(0, 2).map((c) => ({ title: c.title, kind: c.kind, content: c.content, source_quote: c.source_quote, chunk_id: c.chunk_id, caveat: "" })),
            suggestions: [{ title: "현장 증언", gist: "관리자 증언에서 출발", angle_key: ctx.allowed_angles.includes("field_case") ? "field_case" : ctx.allowed_angles[0], material_indices: [0], next_step: "다른 센터 수치를 확인" }],
            criteria: ctx.selection_criteria_ids.map((id) => ({ criterion_id: id, result: "pass", reason: "충족" })),
            recommendation: "recommend",
            reason: "현장 사례가 구체적이다",
            duplicate_of: [],
            limitations: [],
          }),
        };
      }
      case "styleReview": {
        const { criteria, draft } = lastJson(p);
        const first = draft.split(/\n/)[0].replace(/\s+/g, " ").trim();
        return { model: "m-review", text: JSON.stringify({ items: Object.fromEntries(Object.keys(criteria).map((id) => [id, { status: "applied", evidence: [first], reason: "보임" }])) }) };
      }
      case "styleRepair":
        return { model: "m-repair", text: REVISED_TEXT };
      case "enrich":
        return { model: "m-chat", text: "근거가 한 회사 사례뿐입니다. 다른 센터 자료를 보태 보세요." };
      case "revise":
        return { model: "m-rev", text: "[코멘트] 도입을 줄였습니다\n[본문]\n" + REVISED_TEXT };
      default:
        return { model: "m-draft", text: "# 제목\n\n" + DRAFT_TEXT };
    }
  };
  return { handler, log };
}

function fakeNative(overrides = {}, opts = {}) {
  const db = { materials: [], drafts: [], publications: [], settings: {}, docs: {}, secrets: { gemini: true, pat: false } };
  const calls = [];
  let seq = 0;
  let tick = 0;
  const stamp = () => `2026-12-22T00:00:${String(++tick).padStart(2, "0")}.000Z`;
  const gemini = fakeGemini(opts.gemini || {});
  const clone = (v) => (v === undefined || v === null ? null : JSON.parse(JSON.stringify(v)));
  const handlers = {
    "settings.get": () => clone(db.settings),
    "settings.save": ({ settings }) => {
      db.settings = clone(settings);
      return clone(settings);
    },
    "secrets.status": () => clone(db.secrets),
    "materials.list": () => clone(db.materials.slice().reverse()),
    "materials.get": ({ id }) => clone(db.materials.find((m) => m.id === id) || null),
    "materials.save": ({ material, expectUpdatedAt }) => {
      const doc = clone(material);
      if (!doc.id) doc.id = "M-" + ++seq;
      const i = db.materials.findIndex((m) => m.id === doc.id);
      if (expectUpdatedAt && i >= 0 && db.materials[i].updated_at !== expectUpdatedAt) throw new Error("자료 상태가 바뀌었습니다. 다시 열어 주세요.");
      doc.updated_at = stamp();
      doc.created_at = i >= 0 ? db.materials[i].created_at : doc.updated_at;
      if (i >= 0) db.materials[i] = doc;
      else db.materials.push(doc);
      return clone(doc);
    },
    "docs.get": ({ key }) => clone(db.docs[key] || null),
    "docs.put": ({ key, doc, expectVersion }) => {
      const cur = db.docs[key];
      const version = (cur && cur.version) || 0;
      if (expectVersion !== undefined && expectVersion !== null && expectVersion !== version) throw new Error("자료 상태가 바뀌었습니다. 다시 열어 주세요.");
      db.docs[key] = Object.assign(clone(doc), { version: version + 1 });
      return clone(db.docs[key]);
    },
    "drafts.create": ({ materialId, title, angleLabel, content, note, references, meta }) => {
      const d = { draft_id: "D-" + ++seq, material_id: materialId, title, angle_label: angleLabel, note, revisions: [], display: { source: false, quotes: false } };
      d.revisions.push({ rev_id: "R-" + ++seq, kind: "draft", content, note, references: references || null, meta: meta || null });
      d.content = content;
      d.revision_id = d.revisions[0].rev_id;
      d.references = references || null;
      db.drafts.push(d);
      return clone(d);
    },
    "drafts.list": () => clone(db.drafts.slice().reverse()),
    "drafts.get": ({ id }) => clone(db.drafts.find((x) => x.draft_id === id) || null),
    "drafts.addRevision": ({ draftId, kind, content, note, references, freezeLatest, expectRevisionId, meta }) => {
      const d = db.drafts.find((x) => x.draft_id === draftId);
      const latest = d.revisions[d.revisions.length - 1];
      if (expectRevisionId && latest.rev_id !== expectRevisionId) throw new Error("작성 중 초안이나 원자료가 바뀌었습니다. 새로고침 후 다시 써 주세요.");
      if (freezeLatest && !latest.references) latest.references = references;
      d.revisions.push({ rev_id: "R-" + ++seq, kind, content, note, references: references || null, meta: meta || null });
      d.content = content;
      d.revision_id = d.revisions[d.revisions.length - 1].rev_id;
      d.references = references || null;
      return clone(d);
    },
    "drafts.setDisplay": ({ draftId, source, quotes, legacyReferences }) => {
      const d = db.drafts.find((x) => x.draft_id === draftId);
      d.display = { source, quotes };
      const latest = d.revisions[d.revisions.length - 1];
      if (!latest.references && legacyReferences) latest.references = d.references = legacyReferences;
      return clone(d);
    },
    // Kotlin PublicationSearch 처럼 제목·요약에서 ASCII 대소문자만 접어 찾는다.
    "publications.list": ({ query }) => {
      const low = (x) => String(x || "").replace(/[A-Z]/g, (c) => c.toLowerCase());
      const q = String(query || "").trim();
      return clone(q ? db.publications.filter((p) => low(`${p.title || ""} ${p.summary || ""}`).includes(low(q))) : db.publications);
    },
    "fetch.media": ({ url }) => ({ status: "ok", media: "web", source_url: url, title: "원문 제목", body: ARTICLE, method: "web_html", note: "", diagnostics: [] }),
    "sources.fetch": () => ({ items: [], error: "" }),
    "gemini.generate": (a) => gemini.handler(a),
    "github.index": () => '[{"slug":"old","title":"Old","date":"2026-01-01"}]',
    "github.publish": (args) => ({ alreadyPublished: false, url: args.entry.url, commit: "c1", record: args.entry }),
  };
  Object.assign(handlers, overrides);
  const call = async (method, args = {}) => {
    calls.push({ method, args: clone(args) });
    if (!handlers[method]) throw new Error("없는 메서드 " + method);
    return handlers[method](clone(args));
  };
  return { call, calls, db, gemini };
}

module.exports = { ARTICLE, DRAFT_TEXT, REVISED_TEXT, fakeNative, fakeGemini, lastJson, core };
