/*
 * 편집 핵심 규칙 — 순수 함수만 둔다(DOM·네트워크·저장소 없음).
 * WebView(window.CCACore)와 Node 테스트(module.exports)가 같은 파일을 쓴다.
 * 원본: src/gates/linter.py · src/gates/pre_filter.py · mini_app/app.py(프롬프트·주장 대조·발행 파일).
 */
(function (root, factory) {
  const api = factory();
  if (typeof module !== "undefined" && module.exports) module.exports = api;
  else root.CCACore = api;
})(typeof self !== "undefined" ? self : this, function () {
  "use strict";

  // ---------------------------------------------------------------------------
  // 설정 기본값 — config/presets/columnist_builder.yaml
  // ---------------------------------------------------------------------------
  const ANGLE_STYLES = {
    measurement_gap: "체감과 측정이 어긋난 지점",
    field_case: "실명·시기로 확인되는 현장 사례",
    decision_rule: "판단 기준을 어디에 둘 것인가",
    timeline_context: "사건 전후 시간선",
    practical_implication: "내 업무에 미칠 영향",
    counter_view: "가장 강한 반대편 논거",
    core_claim: "가장 날카로운 한 문장",
    data_point: "숫자 하나로 여는 문장",
    risk_framing: "위험이 현실화되는 조건",
  };

  const MAX_SOURCE_CHARS = 120000;
  const POSTS_DIR = "docs/posts";

  function defaultSettings() {
    return {
      presetLabel: "전속 칼럼니스트 (기본)",
      audience: "AI 자동화로 일하는 1인 개발자·기획자",
      tone: "단호하되 과장 없이, 사실 서술",
      bannedPhrases: ["가 아니라", "혁신적인", "게임체인저", "패러다임 전환"],
      angleStyles: ["measurement_gap", "field_case", "decision_rule"],
      requireEvidence: true,
      questionsPerPack: 3,
      directive: "",
      rejectedKeywords: [],
      repo: "Daegu-Agent-Crew/columnist-curator-agent",
      branch: "main",
      pagesBase: "https://daegu-agent-crew.github.io/columnist-curator-agent/",
    };
  }

  class BriefError extends Error {
    constructor(message) {
      super(message);
      this.name = "BriefError";
    }
  }

  // ---------------------------------------------------------------------------
  // 한국어 Anti-Slop 린터 — src/gates/linter.py
  // ---------------------------------------------------------------------------
  const YEAR_RE = /(?:19|20)\d{2}\s*(?:년|년도)?/g;
  const FIGURE_RE = /\d+(?:\.\d+)?\s*(?:%|퍼센트|명|건|개|배|달러|원|시간|년|개월|주|회|쪽|점|만|억|분)/g;
  const ORG_RE =
    /(?:[A-Z][A-Za-z]{1,20}(?:\s+[A-Z][A-Za-z]{1,20})?|법원|대학|연구소|연구진|위원회|센터|재단|퓨 리서치|Inc\.?|Ltd\.?|Lab\.?)/g;
  const QUOTE_RE = /["'“”‘’《》]([^"'“”‘’《》]{6,140})["'“”‘’《》]/g;
  const CONTRAST_RE = /(?:이|가|은|는|을|를|도)?\s*아니라/g;
  const SENTENCE_RE = /[^.!?。\n]+[.!?。]?/g;
  const CLICHE_KEYWORDS = ["코닥", "노키아", "스티브 잡스", "타이타닉", "블록버스터", "피터 드러커", "제2의 아마존"];
  const HYPE_ADJECTIVES = ["혁신적인", "압도적", "게임체인저", "전례 없는", "미증유", "엄청난", "놀라운", "파괴적", "충격적인", "대격변"];

  function matchAll(re, text, group) {
    const out = [];
    for (const m of String(text).matchAll(re)) out.push(m[group || 0]);
    return out;
  }

  function dedup(values) {
    const seen = [];
    for (const raw of values) {
      const v = String(raw).trim();
      if (v && !seen.includes(v)) seen.push(v);
    }
    return seen;
  }

  function isGeneric(sentence) {
    const s = sentence.trim();
    if (s.length < 10) return false;
    return !(
      new RegExp(YEAR_RE.source).test(s) ||
      new RegExp(FIGURE_RE.source).test(s) ||
      new RegExp(ORG_RE.source).test(s) ||
      new RegExp(QUOTE_RE.source).test(s)
    );
  }

  function lint(text, bannedPhrases) {
    text = String(text || "");
    const rep = {
      years: dedup(matchAll(YEAR_RE, text)),
      figures: dedup(matchAll(FIGURE_RE, text)),
      orgs: dedup(matchAll(ORG_RE, text)),
      quotes: dedup(matchAll(QUOTE_RE, text, 1)),
      clicheHits: CLICHE_KEYWORDS.filter((w) => text.includes(w)),
      hypeHits: HYPE_ADJECTIVES.filter((w) => text.includes(w)),
      bannedHits: [],
      contrastCount: matchAll(CONTRAST_RE, text).length,
    };
    for (const phrase of bannedPhrases || []) {
      if (phrase === "가 아니라") continue; // 대비 구문은 contrastCount 로 센다
      if (phrase && text.includes(phrase)) rep.bannedHits.push(phrase);
    }
    const sentences = matchAll(SENTENCE_RE, text).filter((s) => s.trim());
    rep.sentenceCount = sentences.length;
    rep.genericSentences = sentences.filter(isGeneric).map((s) => s.trim());
    rep.evidenceStrength = [rep.years, rep.figures, rep.orgs].filter((g) => g.length).length;
    rep.hasEvidence = rep.figures.length > 0 && (rep.years.length > 0 || rep.orgs.length > 0);
    return rep;
  }

  function lintPackText(text, bannedPhrases) {
    const rep = lint(text, bannedPhrases);
    const problems = [];
    if (rep.bannedHits.length) problems.push("금지 구문: " + rep.bannedHits.join(", "));
    if (rep.hypeHits.length) problems.push("과장 형용사: " + rep.hypeHits.join(", "));
    if (rep.contrastCount > 2) problems.push(`대비 구문 과다(${rep.contrastCount}회)`);
    return problems;
  }

  // ---------------------------------------------------------------------------
  // SHA-256 — WebView 에 동기 해시가 없어 직접 구현(테스트는 Node crypto 와 대조)
  // ---------------------------------------------------------------------------
  const K = [
    0x428a2f98, 0x71374491, 0xb5c0fbcf, 0xe9b5dba5, 0x3956c25b, 0x59f111f1, 0x923f82a4, 0xab1c5ed5,
    0xd807aa98, 0x12835b01, 0x243185be, 0x550c7dc3, 0x72be5d74, 0x80deb1fe, 0x9bdc06a7, 0xc19bf174,
    0xe49b69c1, 0xefbe4786, 0x0fc19dc6, 0x240ca1cc, 0x2de92c6f, 0x4a7484aa, 0x5cb0a9dc, 0x76f988da,
    0x983e5152, 0xa831c66d, 0xb00327c8, 0xbf597fc7, 0xc6e00bf3, 0xd5a79147, 0x06ca6351, 0x14292967,
    0x27b70a85, 0x2e1b2138, 0x4d2c6dfc, 0x53380d13, 0x650a7354, 0x766a0abb, 0x81c2c92e, 0x92722c85,
    0xa2bfe8a1, 0xa81a664b, 0xc24b8b70, 0xc76c51a3, 0xd192e819, 0xd6990624, 0xf40e3585, 0x106aa070,
    0x19a4c116, 0x1e376c08, 0x2748774c, 0x34b0bcb5, 0x391c0cb3, 0x4ed8aa4a, 0x5b9cca4f, 0x682e6ff3,
    0x748f82ee, 0x78a5636f, 0x84c87814, 0x8cc70208, 0x90befffa, 0xa4506ceb, 0xbef9a3f7, 0xc67178f2,
  ];

  function rotr(x, n) {
    return (x >>> n) | (x << (32 - n));
  }

  function sha256Hex(str) {
    const bytes = new TextEncoder().encode(String(str));
    const total = Math.ceil((bytes.length + 9) / 64) * 64;
    const buf = new Uint8Array(total);
    buf.set(bytes);
    buf[bytes.length] = 0x80;
    const view = new DataView(buf.buffer);
    const bits = bytes.length * 8;
    view.setUint32(total - 8, Math.floor(bits / 0x100000000));
    view.setUint32(total - 4, bits >>> 0);
    let h = [0x6a09e667, 0xbb67ae85, 0x3c6ef372, 0xa54ff53a, 0x510e527f, 0x9b05688c, 0x1f83d9ab, 0x5be0cd19];
    const w = new Uint32Array(64);
    for (let off = 0; off < total; off += 64) {
      for (let i = 0; i < 16; i++) w[i] = view.getUint32(off + i * 4);
      for (let i = 16; i < 64; i++) {
        const s0 = rotr(w[i - 15], 7) ^ rotr(w[i - 15], 18) ^ (w[i - 15] >>> 3);
        const s1 = rotr(w[i - 2], 17) ^ rotr(w[i - 2], 19) ^ (w[i - 2] >>> 10);
        w[i] = (w[i - 16] + s0 + w[i - 7] + s1) >>> 0;
      }
      let [a, b, c, d, e, f, g, hh] = h;
      for (let i = 0; i < 64; i++) {
        const t1 = (hh + (rotr(e, 6) ^ rotr(e, 11) ^ rotr(e, 25)) + ((e & f) ^ (~e & g)) + K[i] + w[i]) >>> 0;
        const t2 = ((rotr(a, 2) ^ rotr(a, 13) ^ rotr(a, 22)) + ((a & b) ^ (a & c) ^ (b & c))) >>> 0;
        hh = g;
        g = f;
        f = e;
        e = (d + t1) >>> 0;
        d = c;
        c = b;
        b = a;
        a = (t1 + t2) >>> 0;
      }
      h = [a, b, c, d, e, f, g, hh].map((v, i) => (h[i] + v) >>> 0);
    }
    return h.map((v) => v.toString(16).padStart(8, "0")).join("");
  }

  // ---------------------------------------------------------------------------
  // 코드 하드 게이트 — src/gates/pre_filter.py (기기판: URL·해시 중복 + 실증·클리셰·금지 구문)
  // ---------------------------------------------------------------------------
  function contentHash(material) {
    const raw = `${material.title || ""}\n${material.body || ""}`.trim();
    return "sha256:" + sha256Hex(raw).slice(0, 32);
  }

  function normalizeUrl(url) {
    const text = String(url || "").trim();
    if (!text) return "";
    try {
      const u = new URL(text);
      u.hash = "";
      u.hostname = u.hostname.toLowerCase();
      return u.toString().replace(/\/+$/, "");
    } catch (_e) {
      return text.replace(/\/+$/, "");
    }
  }

  function preFilter(material, options) {
    const opts = options || {};
    const text = `${material.title || ""}\n${material.body || ""}`;
    const rep = lint(text, opts.bannedPhrases || []);
    const digest = contentHash(material);
    const url = normalizeUrl(material.url);
    const result = (proceed, verdict, reason, details) => ({ proceed, verdict, reason, lint: rep, contentHash: digest, details: details || {} });

    for (const other of opts.existing || []) {
      if (url && normalizeUrl(other.url) === url) {
        return result(false, "SILENT_DUPLICATE", "이미 저장한 URL", { matched: other.id, by: "url" });
      }
      if (other.contentHash && other.contentHash === digest) {
        return result(false, "SILENT_DUPLICATE", "같은 원문 해시의 글감", { matched: other.id, by: "content_hash" });
      }
    }
    if (opts.requireEvidence !== false && !rep.hasEvidence) {
      const missing = [];
      if (!rep.figures.length) missing.push("수치");
      if (!rep.years.length) missing.push("시기");
      if (!rep.orgs.length) missing.push("실명 기관");
      return result(false, "SILENT_CONSTITUTION", "실증 없음(" + missing.join("·") + " 없음)", { missing });
    }
    if (rep.clicheHits.length >= 2 && rep.evidenceStrength < 2) {
      return result(false, "SILENT_CONSTITUTION", "클리셰 남용(" + rep.clicheHits.join(", ") + ")", { cliche_hits: rep.clicheHits });
    }
    if (rep.bannedHits.length + (rep.contrastCount > 2 ? 1 : 0) >= 2) {
      return result(false, "SILENT_CONSTITUTION", "금지 구문 남용(" + rep.bannedHits.join(", ") + ")", {
        banned_hits: rep.bannedHits,
        contrast: rep.contrastCount,
      });
    }
    return result(true, "PROCEED", "코드 게이트 통과");
  }

  // ---------------------------------------------------------------------------
  // 모델 응답 파싱·검증
  // ---------------------------------------------------------------------------
  function parseModelJson(text) {
    let t = String(text || "").trim();
    if (t.startsWith("```")) t = t.replace(/^```[a-zA-Z]*\s*/, "").replace(/\s*```$/, "");
    try {
      return JSON.parse(t);
    } catch (_e) {
      const m = t.match(/\{[\s\S]*\}/);
      if (m) {
        try {
          return JSON.parse(m[0]);
        } catch (_e2) {
          /* 아래에서 안전한 오류로 바꾼다 */
        }
      }
      throw new BriefError("모델 응답을 JSON 으로 읽지 못했습니다");
    }
  }

  const DECISIONS = ["ADOPT", "UPDATE", "SILENT", "SILENT_DUPLICATE", "SILENT_CONSTITUTION", "SILENT_REJECTED"];

  function str(v) {
    return v === undefined || v === null ? "" : String(v);
  }

  function normalizeAngles(raw, styles) {
    styles = styles && styles.length ? styles : Object.keys(ANGLE_STYLES).slice(0, 3);
    const styleAt = (i) => styles[i - 1] || "core_claim";
    const out = [];
    for (const a of Array.isArray(raw) ? raw.slice(0, 3) : []) {
      const i = out.length + 1;
      if (a && typeof a === "object") {
        let key = str(a.key) || styleAt(i);
        if (!(key in ANGLE_STYLES)) key = styleAt(i);
        out.push({ id: i, key, title: str(a.title) || ANGLE_STYLES[key], gist: str(a.gist || a.description) });
      } else if (typeof a === "string") {
        out.push({ id: i, key: styleAt(i), title: a.slice(0, 60), gist: a });
      }
    }
    while (out.length < 3) {
      const i = out.length + 1;
      out.push({ id: i, key: styleAt(i), title: ANGLE_STYLES[styleAt(i)] || styleAt(i), gist: "" });
    }
    return out;
  }

  function normalizeFacts(raw, defaultUrl) {
    return (Array.isArray(raw) ? raw.slice(0, 8) : [])
      .filter((f) => f && typeof f === "object")
      .map((f) => ({
        person: str(f.person),
        event_name: str(f.event_name || f.event),
        period: str(f.period),
        figure: str(f.figure),
        quote: str(f.quote),
        source_url: str(f.source_url) || str(defaultUrl),
      }));
  }

  function normalizeClaims(raw, facts) {
    return (Array.isArray(raw) ? raw.slice(0, 8) : [])
      .filter((c) => c && typeof c === "object")
      .map((c) => {
        let status = str(c.status || "vague").toLowerCase();
        if (!["verified", "vague", "unsupported"].includes(status)) status = "vague";
        const ev = (Array.isArray(c.evidence) ? c.evidence : [])
          .filter((x) => (Number.isInteger(x) || (typeof x === "string" && /^\d+$/.test(x))) && Number(x) < facts.length)
          .map(Number);
        return { text: str(c.text), status, evidence: ev, source_quote: typeof c.source_quote === "string" ? c.source_quote.trim() : "" };
      });
  }

  function normalizeAnalysis(raw, ctx) {
    const c = ctx || {};
    if (!raw || typeof raw !== "object" || Array.isArray(raw)) throw new BriefError("분석 결과가 객체가 아닙니다");
    const decision = str(raw.decision).trim().toUpperCase();
    if (!DECISIONS.includes(decision)) throw new BriefError(`알 수 없는 판정입니다(${decision || "없음"})`);
    const reason = str(raw.reason).trim();
    if (decision.startsWith("SILENT")) {
      return { decision, reason, title: str(raw.title).trim(), summary: str(raw.summary).trim(), facts: [], claims: [], angles: [], counterargument: { text: "", coverage: "missing" }, questions: [] };
    }
    const summary = str(raw.summary).trim();
    if (!summary) throw new BriefError("요약이 비어 있어 저장하지 않았습니다");
    const facts = normalizeFacts(raw.facts, c.url);
    const counter = raw.counterargument;
    let coverage = str(counter && counter.coverage).toLowerCase();
    if (!["engaged", "dodged", "missing"].includes(coverage)) coverage = "missing";
    return {
      decision,
      reason,
      title: str(raw.title).trim().slice(0, 100),
      summary,
      facts,
      claims: checkClaimSources(raw.claims, facts, c.source || ""),
      angles: normalizeAngles(raw.angles, c.angleStyles),
      counterargument: { text: typeof counter === "string" ? counter : str(counter && counter.text), coverage: typeof counter === "string" ? "missing" : coverage },
      questions: (Array.isArray(raw.questions) ? raw.questions : []).map(str).filter((q) => q.trim()).slice(0, 5),
    };
  }

  // ---------------------------------------------------------------------------
  // 주장 근거 구절 대조 — mini_app/app.py check_claim_sources
  // ---------------------------------------------------------------------------
  const NUMBER_RE = /(?<![\d.])\$?(\d{1,3}(?:,\d{3})+|\d+(?:\.\d+)?)\s*(%|퍼센트|명|건|개|배|달러|원|시간|개월|년|주|회|쪽|점|만|억|분|초)?/g;

  function checkNorm(text) {
    return String(text || "").normalize("NFKC").toLowerCase().replace(/퍼센트/g, "%").replace(/\s+/g, " ").trim();
  }

  function numberTokens(text) {
    const out = [];
    for (const m of checkNorm(text).matchAll(NUMBER_RE)) {
      const token = m[1].replace(/,/g, "") + (m[2] || "").trim();
      if (!out.includes(token)) out.push(token);
    }
    return out;
  }

  function numberValues(text) {
    return new Set([...checkNorm(text).matchAll(NUMBER_RE)].map((m) => m[1].replace(/,/g, "")));
  }

  function quoteNorm(text) {
    const t = String(text || "").replace(/\\r\\n|\\n|\\r|\\t/g, " ");
    return t.normalize("NFKC").replace(/\s+/g, " ").trim();
  }

  function checkClaimSources(claims, facts, sourceText) {
    facts = facts || [];
    const source = quoteNorm(sourceText);
    return normalizeClaims(claims, facts).map((claim) => {
      let quotes = claim.source_quote ? [claim.source_quote] : claim.evidence.map((i) => str(facts[i] && facts[i].quote).trim());
      quotes = [...new Set(quotes.filter(Boolean))];
      const located = quotes.map((q) => ({ text: q, found: quoteNorm(q).length >= 8 && source.includes(quoteNorm(q)) }));
      const foundText = located.filter((q) => q.found).map((q) => q.text).join("\n");
      const numbers = new Set(numberTokens(foundText));
      const values = numberValues(foundText);
      const unmatched = numberTokens(claim.text).filter((n) => !numbers.has(n) && !(/^[\d.]+$/.test(n) && values.has(n)));
      const allFound = located.length > 0 && located.every((q) => q.found);
      let reason;
      if (!located.length) reason = "연결된 근거 구절이 없습니다.";
      else if (!allFound) reason = "인용 구절을 수집한 원문에서 찾지 못했습니다.";
      else if (unmatched.length) reason = "근거 구절에서 확인되지 않은 수치: " + unmatched.join(", ");
      else reason = "인용 구절을 원문에서 찾았습니다. 문장의 의미까지 검증한 것은 아닙니다.";
      claim.source_check = {
        status: allFound && !unmatched.length ? "quote_found" : "needs_review",
        quotes: located,
        reason,
        unmatched_numbers: unmatched,
      };
      return claim;
    });
  }

  // ---------------------------------------------------------------------------
  // 프롬프트 — mini_app/app.py build_analysis_prompt · build_draft_prompt
  // ---------------------------------------------------------------------------
  const DRAFT_RULES =
    "1) 첫 문단에서 가장 날카로운 핵심 주장 하나를 세워라.\n" +
    "2) 유명 클리셰(스티브 잡스·코닥·타이타닉 등) 대신 실명·사건명·시기가 확인되는 현장 실패담·실증 사례를 쓴다.\n" +
    "3) '~가 아니라/~때문이 아니다' 대비 구문, 과장 형용사, 어디에나 붙는 일반론을 쓰지 않는다.\n" +
    "4) 명확한 입장 뒤에는 가장 강력한 반론 하나를 붙이고, 그 반론의 근거를 사실로 적는다.\n" +
    "5) 질문·교훈·요약·여운으로 끝내지 않는다. 마지막 문단은 확인된 사실과 반론의 근거로 닫고, '~해야 한다/~할 필요가 있다' 식의 처방·당부로 끝내지 않는다. 질문은 초안에 넣지 않는다.\n" +
    "6) 불릿·소제목·머리말 없이 문단만으로 된 에세이. 6~9문단, 한국어 900~1400자.\n" +
    "7) 아래 재료에 없는 사실·수치·인물·인용을 만들어 내지 않는다. 재료가 비면 그 문장을 쓰지 않는다.\n" +
    "8) 출력 전 스스로 검수한다: 금지 구문·클리셰·일반론·질문형 결말·과장 형용사가 있으면 고친다.";

  function sourceForPrompt(body) {
    const text = String(body || "");
    if (text.length <= MAX_SOURCE_CHARS) return text;
    return text.slice(0, MAX_SOURCE_CHARS) + "\n\n(원문이 길어 앞 120,000자만 전달했습니다. 뒷부분은 근거로 쓰지 마세요.)";
  }

  function settingsBlock(s) {
    return (
      `[편집 설정]\n- 프리셋: ${s.presetLabel}\n- 독자층: ${s.audience}\n- 톤: ${s.tone}\n` +
      `- 금지 구문: ${(s.bannedPhrases || []).join(", ") || "(없음)"}\n` +
      `- 각도 스타일(앞 3개를 1·2·3 순서로): ${(s.angleStyles || []).join(", ")}\n`
    );
  }

  function buildAnalysisPrompt(material, s, ledger) {
    const evidenceRule = s.requireEvidence
      ? "실명·사건명·시기가 확인되는 현장 실패담·실증 사례가 있는가?"
      : "원문의 구체적인 경험·대화·관찰에서 글의 재료를 찾는다. 수치·시기가 없다는 이유만으로 제외하지 않는다.";
    const verifiedRule = s.requireEvidence
      ? "실명·시기·수치가 원문에 실제로 있는 주장은 verified 로 표시하며, "
      : "정성적 사례도 원문에서 확인되는 주장은 verified 로 표시한다. 없는 수치·날짜·출처는 만들지 않는다. ";
    const ledgerLines = (ledger || []).map((e) => `- ${e.slug || e.draft_id} | ${e.title}`);
    return (
      "당신은 한국어 칼럼니스트의 '자료 선별 비서'다. 대필가가 아니다.\n" +
      "아래 글감 전체를 읽고 헌법과 편집 설정에 따라 판단해, 오직 JSON 객체 하나만 반환하라.\n\n" +
      settingsBlock(s) +
      `- 질문 개수: ${s.questionsPerPack || 3}\n\n` +
      "[칼럼니스트 헌법]\n1) 첫 문단에 가장 날카로운 핵심 주장 하나를 세울 수 있는 재료인가?\n" +
      `2) ${evidenceRule}\n` +
      "3) '~가 아니라' 대비 구문, 과장 형용사, 어디에나 붙는 일반론은 쓰지 않는다.\n" +
      "4) 명확한 입장 뒤에는 가장 강력한 반론 하나를 반드시 붙인다.\n" +
      "5) 질문·교훈·여운으로 끝내지 않는다. 질문 3개는 작가 발화 유도용으로 분리한다.\n\n" +
      (s.directive ? `[편집 지침]\n${s.directive}\n\n` : "") +
      "[기발행 원장 — 논점이 겹치면 decision=SILENT_DUPLICATE]\n" +
      (ledgerLines.join("\n") || "(없음)") +
      "\n\n[글감]\n" +
      `제목: ${material.title || "(없음)"}\n출처: ${material.url || "(직접 입력)"}\n` +
      `본문(수집한 전체, 최대 120,000자):\n${sourceForPrompt(material.body)}\n\n` +
      "반환 JSON 스키마(키 이름 고정):\n{\n" +
      '  "decision": "ADOPT | SILENT_DUPLICATE | SILENT_CONSTITUTION | UPDATE",\n' +
      '  "reason": "한 줄 한국어 사유",\n' +
      '  "title": "자료 전체의 핵심을 요약한 40자 이내 제목",\n' +
      '  "summary": "원문 전체를 3~5문장으로 요약",\n' +
      '  "facts": [{"person": "", "event_name": "", "period": "", "figure": "", "quote": ""}],\n' +
      '  "claims": [{"text": "", "status": "verified | vague | unsupported", "source_quote": "근거 원문 구절 그대로", "evidence": [0]}],\n' +
      '  "angles": [{"id": 1, "key": "", "title": "짧은 라벨", "gist": "한두 문장"}],\n' +
      '  "counterargument": {"text": "가장 강한 반론", "coverage": "engaged | dodged | missing"},\n' +
      '  "questions": ["작가 발화를 끌어내는 질문"]\n}\n' +
      "규칙: ADOPT 일 때 facts 는 원문에서 확인되는 사실·경험·대화를 2~4개, claims 는 핵심 주장을 2~4개 적는다. angles 는 정확히 3개, questions 는 정확히 3개. " +
      verifiedRule +
      "source_quote 에는 원문 구절을 번역·요약하지 말고 그대로 복사한다. 찾을 수 없으면 빈 문자열로 두고 status=vague. " +
      "과장 형용사·클리셰·'~가 아니라' 대비 구문 금지. 각도 key 는 위 각도 스타일 목록에서 고른다. decision 이 SILENT_* 이면 나머지는 빈 값이어도 된다.\n"
    );
  }

  function findAngle(analysis, angleId) {
    return ((analysis && analysis.angles) || []).find((a) => Number(a.id) === Number(angleId)) || null;
  }

  /**
   * extra: rubricBlock(작성 트랙 루브릭) · learnedDirective(반복 거절에서 승격한 지침) · supplementText(반영한 보강 자료).
   * 원본 build_draft_prompt 와 같은 순서로 붙인다.
   */
  function buildDraftPrompt(material, angleId, note, s, extra) {
    const x = extra || {};
    const a = material.analysis || {};
    const facts = a.facts || [];
    const claims = checkClaimSources(a.claims || [], facts, material.body || "");
    const factLines = facts.map((f, i) => {
      let line = `F${i + 1}. ` + [f.period, f.person, f.event_name].filter(Boolean).join(" · ");
      if (f.figure) line += ` — ${f.figure}`;
      if (f.quote) line += ` / 인용 “${f.quote}”`;
      return line;
    });
    const claimLines = claims
      .filter((c) => c.text.trim())
      .map((c, i) => {
        const label = c.source_check.status === "quote_found" ? "근거 구절 찾음" : "원문 확인 필요";
        const quotes = c.source_check.quotes.filter((q) => q.found).map((q) => q.text).join(" | ");
        return `C${i + 1}. [${label}] ${c.text}` + (quotes ? ` / 근거 인용: ${quotes}` : "");
      });
    const angle = findAngle(a, angleId);
    let angleLine = "(없음 — 작가 메모를 방향으로 삼는다)";
    if (angle) angleLine = `${angle.id} · ${angle.key} — ${angle.title}` + (angle.gist ? `: ${angle.gist}` : "");
    const counter = (a.counterargument && a.counterargument.text) || "(없음 — 재료로 만들 수 있는 가장 강한 반론 하나를 세우고 근거를 적을 것)";
    return (
      "당신은 오직 한 사람(아래 독자층의 칼럼니스트)만을 위해 글을 쓰는 '전속 칼럼니스트'다.\n" +
      "아래 재료로 칼럼 초안 한 편을 한국어로 써라. 재료는 이미 선별된 글감이다.\n\n" +
      settingsBlock(s) +
      ((s.rejectedKeywords || []).length ? `- 영구 제외 키워드: ${s.rejectedKeywords.join(", ")}\n` : "") +
      (s.directive ? `[편집 지침]\n${s.directive}\n\n` : "\n") +
      (x.learnedDirective ? `[학습된 편집 지침]\n${x.learnedDirective}\n\n` : "") +
      (x.rubricBlock ? `[이 글을 채점할 루브릭 — 체크된 항목만]\n${x.rubricBlock}\n\n` : "") +
      `[전속 칼럼니스트 규칙]\n${DRAFT_RULES}\n\n` +
      `[이 글에서 택한 각도]\n${angleLine}\n[작가 메모 (주관식)]\n${String(note || "").trim() || "(없음)"}\n\n` +
      `[글감]\n제목: ${material.title || ""}\n출처: ${material.url || "(직접 입력)"}\n` +
      "\n[팩트]\n" + (factLines.join("\n") || "(없음 — 원문에서 확인되는 것만 쓰고 사례는 만들지 말 것)") +
      "\n\n[주장]\n" + (claimLines.join("\n") || "(없음)") +
      "\n원문 확인 필요로 표시된 문장은 확정된 사실로 쓰지 않는다. 근거 구절을 찾았어도 인용보다 강한 단정은 하지 않는다." +
      `\n\n[반론]\n${counter}` +
      "\n\n[질문 (답을 초안에 직접 쓰지 말고, 답할 재료로만 쓸 것)]\n" +
      ((a.questions || []).map((q, i) => `Q${i + 1}. ${q}`).join("\n") || "(없음)") +
      `\n\n[원문]\n${sourceForPrompt(material.body) || "(없음)"}` +
      (x.supplementText || "") +
      "\n\n출처 URL과 별도의 인용 목록은 앱에서 붙인다. 본문에는 출처 목록·각주를 덧붙이지 말고, 원문은 재료로 활용하라." +
      "\n\n출력: 초안 본문만. 제목 줄·머리말·설명·JSON·불릿 없이 문단으로만 써라."
    );
  }

  const REVISE_RULES =
    "1) 지시받은 부분만 고친다. 지시와 무관한 문장·문단을 새로 쓰거나 지우지 않는다.\n" +
    "2) 현재 초안과 재료에 없는 사실·수치·인물·인용을 만들지 않는다.\n" +
    "3) 완성된 글 한 편으로 낸다. 제목 줄·머리말·설명·불릿 없이 문단만 쓴다.\n" +
    "4) '~가 아니라' 대비 구문, 과장 형용사, 질문형 결말은 쓰지 않는다.\n" +
    "5) 분량은 현재 초안과 비슷하게 유지한다(±20%).\n";

  /** 원본 build_revision_prompt — 자료·작성 기준(sourceContext)을 참고 입력으로 앞에 두고 [코멘트]/[본문] 형식으로 받는다. */
  function buildRevisionPrompt(current, instruction, s, extra) {
    const x = extra || {};
    const ask = String(instruction || "").trim();
    const scoreLine = typeof x.prevTotal === "number" ? ` (현재 자체 채점 ${x.prevTotal.toFixed(1)}점)` : "";
    return (
      "당신은 한 사람만을 위해 글을 고쳐 쓰는 '전속 칼럼니스트'다.\n" +
      (x.sourceContext ? `[자료와 작성 기준 — 참고 입력]\n${x.sourceContext}\n\n` : "") +
      "아래 [현재 초안]을 [수정 지시]대로 고쳐 완성본 한 편을 내라.\n\n" +
      `[편집 설정]\n- 독자층: ${s.audience}\n- 톤: ${s.tone}\n- 금지 구문: ${(s.bannedPhrases || []).join(", ") || "(없음)"}\n\n` +
      (x.rubricBlock ? `${x.rubricBlock}\n\n` : "") +
      `[현재 초안${scoreLine}]\n${current || ""}\n\n` +
      `[수정 지시]\n${ask || "(없음 — 현재 편집 설정으로 다시 써라)"}\n\n` +
      `[고치는 규칙]\n${REVISE_RULES}\n\n` +
      "출력 형식(그대로 지켜라):\n[코멘트] 무엇을 어떻게 바꿨는지 한 문장\n[본문]\n수정된 글 전문\n"
    );
  }

  /** [코멘트]/[본문] 형식에서 코멘트와 본문을 가른다. 형식이 없으면 전체를 본문으로 본다(원본 split_revision). */
  function splitRevision(text) {
    let t = String(text || "").trim();
    if (t.startsWith("```")) t = t.replace(/^```[a-zA-Z]*\s*/, "").replace(/\s*```$/, "").trim();
    if (!t) return { comment: "", body: "" };
    const m = /\[\s*본문\s*\]/.exec(t);
    let comment = "";
    let body;
    if (m) {
      const head = t.slice(0, m.index);
      body = t.slice(m.index + m[0].length);
      const cm = /\[\s*코멘트\s*\]\s*([^\n]+)/.exec(head);
      comment = cm ? cm[1].trim() : head.replace(/\[\s*코멘트\s*\]/, "").trim().split("\n")[0];
    } else {
      body = t.replace(/^\s*\[\s*코멘트\s*\]\s*/, "");
    }
    body = body.trim().replace(/^```[a-zA-Z]*\s*/, "").replace(/\s*```$/, "").trim();
    return { comment: comment.trim().slice(0, 300), body };
  }

  function cleanDraft(text) {
    let t = String(text || "").trim();
    if (t.startsWith("```")) t = t.replace(/^```[a-zA-Z]*\s*/, "").replace(/\s*```$/, "");
    t = t.replace(/^#{1,6}\s+[^\n]*\n+/, "");
    return t.trim();
  }

  // ---------------------------------------------------------------------------
  // GitHub Pages 발행 파일 — mini_app/app.py build_publish_payload · publish_to_github
  // ---------------------------------------------------------------------------
  function escapeHtml(text) {
    return String(text === undefined || text === null ? "" : text)
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;")
      .replace(/'/g, "&#x27;");
  }

  function slugifyTitle(title, fallback) {
    fallback = String(fallback || "post").toLowerCase();
    const ascii = String(title || "").normalize("NFKD").replace(/[^\x00-\x7f]/g, "");
    let slug = ascii.toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/^-+|-+$/g, "");
    if (!slug) slug = `${fallback}-${sha256Hex(String(title || "")).slice(0, 6)}`;
    return slug.slice(0, 60).replace(/^-+|-+$/g, "") || fallback;
  }

  function mdInline(text) {
    return escapeHtml(text)
      .replace(/\*\*([^*]+)\*\*/g, "<strong>$1</strong>")
      .replace(/`([^`]+)`/g, "<code>$1</code>");
  }

  function renderMarkdown(text) {
    const out = [];
    const para = [];
    const items = [];
    const flush = () => {
      if (para.length) out.push("<p>" + para.splice(0).join("<br>") + "</p>");
      if (items.length) out.push("<ul>" + items.splice(0).map((i) => `<li>${i}</li>`).join("") + "</ul>");
    };
    for (const raw of String(text || "").split(/\r?\n/)) {
      const line = raw.replace(/\s+$/, "");
      if (!line.trim()) {
        flush();
        continue;
      }
      let m;
      if ((m = line.match(/^(#{1,4})\s+(.*)$/))) {
        flush();
        const level = Math.min(6, m[1].length + 1);
        out.push(`<h${level}>${mdInline(m[2])}</h${level}>`);
      } else if ((m = line.match(/^>\s?(.*)$/))) {
        flush();
        out.push(`<blockquote>${mdInline(m[1])}</blockquote>`);
      } else if ((m = line.match(/^[-*]\s+(.*)$/))) {
        if (para.length) flush();
        items.push(mdInline(m[1]));
      } else {
        para.push(mdInline(line));
      }
    }
    flush();
    return out.join("\n");
  }

  const POST_CSS =
    "body{margin:0;background:#faf7f2;color:#1b1a17;font-family:'Pretendard',-apple-system,'Apple SD Gothic Neo',sans-serif;" +
    "line-height:1.75}main{max-width:720px;margin:0 auto;padding:48px 20px 80px}" +
    "h1{font-size:1.9rem;line-height:1.35;margin:0 0 10px;letter-spacing:-.01em}" +
    ".meta{font-size:.82rem;color:#6b655c;margin-bottom:28px}" +
    "h2{font-size:1.25rem;margin:34px 0 10px}p{margin:0 0 18px}" +
    "blockquote{margin:22px 0;padding:12px 16px;border-left:3px solid #c2410c;background:#f3ede4;color:#3f3a33}" +
    "ul{padding-left:22px}li{margin:6px 0}code{background:#f0e9df;padding:1px 4px;border-radius:3px}" +
    "footer{margin-top:56px;border-top:1px solid #ddd3c5;padding-top:16px;font-size:.82rem;color:#6b655c}" +
    "a{color:#c2410c}";

  function renderPostHtml(title, body, date, angle) {
    const meta = [date].concat(angle ? ["방향 · " + angle] : []).join(" · ");
    return (
      '<!doctype html><html lang="ko"><head><meta charset="utf-8">' +
      '<meta name="viewport" content="width=device-width, initial-scale=1">' +
      `<title>${escapeHtml(title)}</title><style>${POST_CSS}</style></head><body><main>` +
      `<h1>${escapeHtml(title)}</h1><div class="meta">${escapeHtml(meta)}</div>` +
      renderMarkdown(body) +
      '<footer><a href="./index.html">글 목록</a> · 전속 칼럼니스트 데스크</footer></main></body></html>'
    );
  }

  function renderIndexHtml(entries) {
    const rows = entries
      .slice()
      .sort((a, b) => (str(b.date) + str(b.title)).localeCompare(str(a.date) + str(a.title)))
      .map((e) => `<li><a href="./${escapeHtml(e.slug)}.html">${escapeHtml(e.title)}</a><span class="d">${escapeHtml(e.date)}</span></li>`);
    return (
      '<!doctype html><html lang="ko"><head><meta charset="utf-8">' +
      '<meta name="viewport" content="width=device-width, initial-scale=1">' +
      "<title>발행한 글 · 전속 칼럼니스트 데스크</title>" +
      `<style>${POST_CSS}ul.list{list-style:none;padding:0}` +
      "ul.list li{display:flex;gap:12px;align-items:baseline;border-bottom:1px solid #e7ded1;padding:12px 0}" +
      ".d{font-size:.78rem;color:#6b655c;margin-left:auto}</style></head><body><main>" +
      '<h1>발행한 글</h1><div class="meta">전속 칼럼니스트 데스크가 GitHub Pages에 올린 글 목록</div>' +
      `<ul class="list">${rows.join("") || "<li>아직 발행한 글이 없습니다.</li>"}</ul></main></body></html>`
    );
  }

  function pagesBase(s) {
    const base = String((s && s.pagesBase) || "").trim();
    return base.endsWith("/") ? base : base + "/";
  }

  function buildPublishPayload(draft, content, s, date) {
    const title = str(draft.title).trim() || "제목 없음";
    const body = String(content || "").trim();
    if (!body) throw new Error("초안 본문이 비어 있습니다");
    const slug = `${date}-${slugifyTitle(title, draft.draft_id || "post")}`;
    const entry = { draft_id: str(draft.draft_id), title, slug, date, angle: str(draft.angle_label), url: `${pagesBase(s)}posts/${slug}.html` };
    return {
      entry,
      path_md: `${POSTS_DIR}/${slug}.md`,
      path_html: `${POSTS_DIR}/${slug}.html`,
      md: `# ${title}\n\n- 발행일: ${date}\n- 방향: ${entry.angle || "-"}\n- 초안: ${entry.draft_id}\n\n${body}\n`,
      html: renderPostHtml(title, body, date, entry.angle),
    };
  }

  function mergeIndex(entries, entry) {
    const kept = (Array.isArray(entries) ? entries : []).filter((e) => e && typeof e === "object" && !Array.isArray(e) && e.slug !== entry.slug);
    return kept.concat([entry]);
  }

  function publishFiles(payload, remoteIndex) {
    const entries = mergeIndex(remoteIndex, payload.entry);
    return [
      { path: payload.path_md, text: payload.md },
      { path: payload.path_html, text: payload.html },
      { path: `${POSTS_DIR}/index.json`, text: JSON.stringify(entries, null, 2) + "\n" },
      { path: `${POSTS_DIR}/index.html`, text: renderIndexHtml(entries) },
    ];
  }

  function stableJson(value) {
    if (Array.isArray(value)) return "[" + value.map(stableJson).join(",") + "]";
    if (value && typeof value === "object") {
      return "{" + Object.keys(value).sort().map((k) => JSON.stringify(k) + ":" + stableJson(value[k])).join(",") + "}";
    }
    return JSON.stringify(value === undefined ? null : value);
  }

  // ---------------------------------------------------------------------------
  // 초안 출처·짧은 인용 — mini_app/app.py draft_references · draft_attachment_text · decorate_draft
  // 원문 그대로의 발췌만 생성 본문 밖에 따로 보관하고, 화면·복사·발행에는 토글한 것만 붙인다.
  // ---------------------------------------------------------------------------
  function isHttpUrl(url) {
    return /^https?:\/\/[^\s/?#]/i.test(String(url || ""));
  }

  function draftReferences(m) {
    m = m || {};
    const squash = (v) => str(v).replace(/\s+/g, " ").trim();
    const source = squash(m.source_body || m.body);
    const candidates = (m.material_brief && m.material_brief.materials) || (m.analysis && m.analysis.facts) || m.facts || [];
    const quotes = [];
    for (const row of candidates) {
      const quote = squash((row && (row.source_quote || row.quote)) || "");
      if (!quote || !source.includes(quote)) continue;
      const short = Array.from(quote.split(" ").slice(0, 8).join(" ")).slice(0, 48).join("").trimEnd();
      if (short && !quotes.includes(short)) quotes.push(short);
      if (quotes.length === 2) break;
    }
    const url = str(m.source_url || m.url);
    const sources = (m.supplements || [])
      .filter((r) => r && (r.kind === "source" || r.kind === "excerpt") && isHttpUrl(r.url))
      .map((r) => ({ title: r.title || "추가 자료", url: r.url }));
    const refs = { title: Array.from(str(m.source_title || m.title) || "원자료").slice(0, 90).join(""), url: isHttpUrl(url) ? url : "", quotes };
    if (sources.length) refs.sources = sources;
    return refs;
  }

  function draftAttachmentText(refs, display) {
    refs = refs || {};
    display = display || {};
    const lines = [];
    if (display.source && refs.url) lines.push(`출처: ${refs.title || "원자료"} — ${refs.url}`);
    if (display.source) {
      const seen = new Set([refs.url]);
      for (const row of refs.sources || []) {
        if (!seen.has(row.url)) {
          lines.push(`추가 출처: ${row.title} — ${row.url}`);
          seen.add(row.url);
        }
      }
    }
    if (display.quotes && (refs.quotes || []).length) {
      lines.push("원문 발췌: " + refs.quotes.map((q) => `“${q}”`).join(" / "));
      if (!display.source) lines.push("— " + (refs.title || "원자료"));
    }
    return lines.join("\n");
  }

  /** 저장된 참조가 없는(이전) 초안만 글감에서 다시 뽑는다. 본문은 바꾸지 않고 붙임 글만 덧붙인다. */
  function decorateDraft(draft, material) {
    const references = draft.references || draftReferences(material);
    const display = Object.assign({ source: false, quotes: false }, draft.display || {});
    const attachment = draftAttachmentText(references, display);
    return Object.assign({}, draft, {
      references,
      display,
      attachment_text: attachment,
      composed_content: str(draft.content) + (attachment ? "\n\n" + attachment : ""),
    });
  }

  function publicationFingerprint(draft, s) {
    return sha256Hex(
      stableJson({
        draft_id: str(draft.draft_id),
        revision: str(draft.revision_id),
        title: str(draft.title),
        angle: str(draft.angle_label),
        content: str(draft.composed_content || draft.content).trim(),
        repo: str(s.repo),
        branch: str(s.branch),
      }),
    );
  }

  function normalizeRepo(repo) {
    const r = String(repo || "").trim();
    if (!/^[A-Za-z0-9_.-]+\/[A-Za-z0-9_.-]+$/.test(r) || r.split("/").some((p) => p === "." || p === "..")) {
      throw new Error("저장소는 owner/repository 형식으로 적어 주세요");
    }
    return r;
  }

  return {
    ANGLE_STYLES,
    MAX_SOURCE_CHARS,
    BriefError,
    defaultSettings,
    lint,
    lintPackText,
    sha256Hex,
    contentHash,
    normalizeUrl,
    preFilter,
    parseModelJson,
    normalizeAnalysis,
    checkClaimSources,
    buildAnalysisPrompt,
    buildDraftPrompt,
    buildRevisionPrompt,
    splitRevision,
    findAngle,
    cleanDraft,
    escapeHtml,
    slugifyTitle,
    renderMarkdown,
    buildPublishPayload,
    mergeIndex,
    publishFiles,
    draftReferences,
    draftAttachmentText,
    decorateDraft,
    publicationFingerprint,
    normalizeRepo,
  };
});
