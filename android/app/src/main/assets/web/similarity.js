/*
 * 기발행 원장 문장 유사도 — 태그 일치 + 한국어 문자 2·3-gram 하이브리드. 순수 함수만 둔다.
 * 원본: mini_app/app.py(_sim_norm · _sim_tokens · _sim_text · similarity_match · ledger_similarity ·
 *       similarity_reason · derive_tags · _norm_title · publication_ledger · phase1_gate 3단계 · index_publication 요약).
 * 미니앱 사본은 src/agent/similarity.py 와 임계치·가중치가 같지만 BM25 가산·짧은 문자열 예외·태그 소문자화가 없다.
 * Android 는 미니앱이 실제로 돌리는 사본을 그대로 옮긴다(테스트가 원본 Python 실행 결과와 대조).
 */
(function (root, factory) {
  const api = factory();
  if (typeof module !== "undefined" && module.exports) module.exports = api;
  else root.CCASimilarity = api;
})(typeof self !== "undefined" ? self : this, function () {
  "use strict";

  const WEIGHT_TAG = 0.34;
  const WEIGHT_TITLE = 0.3;
  const WEIGHT_CLAIM = 0.36;
  const TAG_RULE_MIN_TEXT = 0.14; // 태그가 겹쳐도 제목·주장이 이만큼은 닮아야 중복
  const SCORE_RULE_MIN = 0.42; // 태그 없이도 문장이 이만큼 비슷하면 중복
  const BOUNDARY_MIN = 0.3; // 애매한 구간 — 2차 논점 대조 후보
  const DEFAULT_TAG_THRESHOLD = 2;
  const ANALYSIS_BODY_LIMIT = 8000; // 원본 /api/analyze 는 본문 8,000자까지만 게이트·태그에 쓴다

  const PARTICLES = [
    "에서는", "에게서", "이라고", "라고는", "으로는", "에서", "에게", "부터", "까지", "보다", "처럼",
    "이라", "라고", "으로", "라는", "이나", "거나", "지만", "면서", "하는", "한다", "했다",
    "되는", "된다", "이고", "이며", "에는", "에도", "와는", "과는", "은", "는", "이", "가", "을",
    "를", "의", "에", "와", "과", "도", "만", "로", "든",
  ];

  const TAG_HINTS = {
    ai_control: ["통제", "프롬프트", "보상 해킹", "감시"],
    structure: ["구조적 통제", "구조", "잠금장치", "잠금", "손실 상한", "격리"],
    agent_safety: ["안전 연구", "안전"],
    agent_productivity: ["생산성", "작업 시간", "완료 시간", "개발자", "METR"],
    developer_tools: ["Cursor", "Claude", "코딩 도구", "AI 도구"],
    measurement: ["측정", "RCT", "대조 실험", "실험"],
    ai_evolution: ["진화", "예측하지 못한"],
    prediction: ["예측"],
    labor_order: ["노동", "대체"],
    ai_fear: ["두려움", "불안"],
    jobs: ["일자리"],
    public_opinion: ["여론", "조사"],
    patent: ["특허"],
    camera_button: ["카메라 버튼", "셔터"],
    privacy: ["프라이버시", "개인정보"],
  };

  // Python str.isspace() 와 같은 집합(JS \s 는 \x1c-\x1f·\x85 를 빼고 ﻿ 를 넣는다).
  const PY_SPACE = "\\t\\n\\v\\f\\r\\x1c-\\x20\\x85\\xa0\\u1680\\u2000-\\u200a\\u2028\\u2029\\u202f\\u205f\\u3000";
  const SPACE_RUN = new RegExp(`[${PY_SPACE}]+`, "gu");
  const EDGE_SPACE = new RegExp(`^[${PY_SPACE}]+|[${PY_SPACE}]+$`, "gu");
  const IS_SPACE = new RegExp(`^[${PY_SPACE}]$`, "u");
  const IS_ALNUM = /^[\p{L}\p{N}]$/u; // Python str.isalnum()

  // Python 처럼 문자열을 코드 포인트 단위로 다룬다(이모지·수학 글자 같은 서로게이트 쌍).
  const chars = (s) => Array.from(s);
  const pyStr = (v) => (v === null || v === undefined ? "None" : v === true ? "True" : v === false ? "False" : String(v));
  const orEmpty = (v) => (v ? pyStr(v) : "");
  const pyCompare = (a, b) => {
    const x = chars(a), y = chars(b);
    for (let i = 0; i < Math.min(x.length, y.length); i++) {
      const d = x[i].codePointAt(0) - y[i].codePointAt(0);
      if (d) return d;
    }
    return x.length - y.length;
  };

  /** Python round(x, digits)·format(x, f".{digits}f") 와 같은 반올림(정확한 반값은 짝수 쪽). */
  function pyRound(x, digits) {
    const t = x * 2 ** (digits + 1);
    if (Number.isInteger(t) && Math.abs(t) % 2 === 1) {
      const n = Math.floor(x * 10 ** digits);
      return (n % 2 === 0 ? n : n + 1) / 10 ** digits;
    }
    return Number(x.toFixed(digits));
  }
  const pyFixed = (x, digits) => pyRound(x, digits).toFixed(digits);

  function normalize(text) {
    const lowered = orEmpty(text).toLowerCase();
    const kept = chars(lowered).filter((ch) => IS_ALNUM.test(ch) || IS_SPACE.test(ch)).join("");
    return kept.replace(SPACE_RUN, " ").replace(EDGE_SPACE, "");
  }

  function grams(text, n) {
    const body = chars(normalize(text).split(" ").join(""));
    const counts = new Map();
    if (body.length < n) {
      if (body.length) counts.set(body.join(""), 1);
      return counts;
    }
    for (let i = 0; i + n <= body.length; i++) {
      const g = body.slice(i, i + n).join("");
      counts.set(g, (counts.get(g) || 0) + 1);
    }
    return counts;
  }

  function contentTokens(text) {
    const out = new Set();
    for (let w of normalize(text).match(/[가-힣]{2,}|[a-z0-9]{2,}/g) || []) {
      for (const suffix of PARTICLES) {
        if (w.length > suffix.length + 1 && w.endsWith(suffix)) {
          w = w.slice(0, -suffix.length);
          break;
        }
      }
      if (w.length >= 2) out.add(w);
    }
    return out;
  }

  function cosine(a, b) {
    if (!a.size || !b.size) return 0;
    let dot = 0;
    for (const [g, v] of a) if (b.has(g)) dot += v * b.get(g);
    if (!dot) return 0;
    let na = 0, nb = 0;
    for (const v of a.values()) na += v * v;
    for (const v of b.values()) nb += v * v;
    na = Math.sqrt(na);
    nb = Math.sqrt(nb);
    return na && nb ? dot / (na * nb) : 0;
  }

  /** 글자 2·3-gram 코사인과 내용어 Jaccard 의 혼합(0.6 / 0.4). */
  function textSimilarity(a, b) {
    if (!a || !b) return 0;
    const g = (cosine(grams(a, 2), grams(b, 2)) + cosine(grams(a, 3), grams(b, 3))) / 2;
    const ta = contentTokens(a), tb = contentTokens(b);
    let toks = 0;
    if (ta.size && tb.size) {
      let common = 0;
      for (const t of ta) if (tb.has(t)) common += 1;
      toks = common / (ta.size + tb.size - common);
    }
    return pyRound(0.6 * g + 0.4 * toks, 6);
  }

  function claimText(article) {
    const parts = [];
    for (const claim of article.claims || []) {
      parts.push(claim && typeof claim === "object" && !Array.isArray(claim) ? pyStr(claim.text) : pyStr(claim));
    }
    for (const key of ["thesis", "summary"]) if (article[key]) parts.push(pyStr(article[key]));
    return parts.join(" ") || orEmpty(article.title);
  }

  function entryClaimText(entry) {
    const parts = [orEmpty(entry.thesis)].concat((entry.covered_claims || []).map(pyStr));
    return parts.some(Boolean) ? parts.join(" ") : orEmpty(entry.title);
  }

  function similarityMatch(article, entry, tagThreshold) {
    const aTags = new Set(article.tags || []);
    const eTags = new Set(entry.tags || []);
    const overlap = [...aTags].filter((t) => eTags.has(t)).sort(pyCompare);
    const tagScore = overlap.length / (Math.min(aTags.size, eTags.size) || 1);
    const titleSim = textSimilarity(orEmpty(article.title), orEmpty(entry.title));
    const claimSim = textSimilarity(claimText(article), entryClaimText(entry));
    const score = pyRound(WEIGHT_TAG * tagScore + WEIGHT_TITLE * titleSim + WEIGHT_CLAIM * claimSim, 6);
    let rule = "below";
    if (overlap.length >= Math.max(1, tagThreshold) && Math.max(titleSim, claimSim) >= TAG_RULE_MIN_TEXT) rule = "tags+ngram";
    else if (score >= SCORE_RULE_MIN) rule = "ngram";
    else if (score >= BOUNDARY_MIN) rule = "boundary";
    return {
      id: entry.id === undefined ? null : entry.id,
      title: entry.title === undefined ? "" : entry.title,
      tag_overlap: overlap,
      title_similarity: titleSim,
      claim_similarity: claimSim,
      tag_score: pyRound(tagScore, 6),
      score,
      rule,
    };
  }

  /** 원장 전체를 점수 순으로(같으면 겹친 태그 수, 그다음 원래 순서). tags+ngram/ngram 이면 중복, boundary 는 2차 후보. */
  function ledgerSimilarity(article, ledger, tagThreshold) {
    const rows = (ledger || []).map((entry) => similarityMatch(article, entry, tagThreshold));
    return rows.sort((x, y) => y.score - x.score || y.tag_overlap.length - x.tag_overlap.length);
  }

  function similarityReason(m) {
    const bits = [];
    if (m.tag_overlap.length) bits.push("태그 " + m.tag_overlap.join(", "));
    bits.push(`문장 유사도 ${pyFixed(m.score, 2)}(제목 ${pyFixed(m.title_similarity, 2)}·주장 ${pyFixed(m.claim_similarity, 2)})`);
    return `기발행 ${pyStr(m.id)} '${pyStr(m.title)}'와 논점 중복(` + bits.join(" · ") + ")";
  }

  function deriveTags(text) {
    const s = String(text || "");
    return Object.keys(TAG_HINTS).filter((tag) => TAG_HINTS[tag].some((h) => s.includes(h)));
  }

  const normTitle = (s) => String(s || "").toLowerCase().replace(/[^0-9a-z가-힣]+/g, "");

  /** 발행 원장에 남기는 요약: 발행한 본문의 공백을 접은 앞 400자(원본 index_publication). */
  function publicationSummary(body) {
    return chars(String(body || "").replace(SPACE_RUN, " ").replace(EDGE_SPACE, "")).slice(0, 400).join("");
  }

  /**
   * 원본 publication_ledger: 최근 발행 순(같은 시각이면 대상 경로 순)으로 놓고, 질의 낱말이 제목·요약·원문 주소에
   * 많이 들어간 글을 앞으로 올려 최대 [limit]개. Android 원장 id 는 slug(없으면 초안 id)다.
   */
  function publicationLedger(publications, query, limit) {
    const tokens = new Set(String(query || "").toLowerCase().match(/[\p{L}\p{N}_가-힣]{2,}/gu) || []);
    const rows = (publications || []).slice().sort((a, b) => {
      const pa = String(a.published_at || ""), pb = String(b.published_at || "");
      return pa !== pb ? pyCompare(pb, pa) : pyCompare(String(a.target || ""), String(b.target || ""));
    });
    if (tokens.size) {
      const hits = (p) => {
        const hay = `${p.title || ""} ${p.summary || ""} ${p.source_url || ""}`.toLowerCase();
        let n = 0;
        for (const t of tokens) if (hay.includes(t)) n += 1;
        return n;
      };
      const scored = rows.map((p) => [hits(p), p]);
      scored.sort((x, y) => y[0] - x[0]);
      rows.splice(0, rows.length, ...scored.map((x) => x[1]));
    }
    return rows.slice(0, limit || 20).map((p) => ({
      id: String(p.slug || p.draft_id || ""), draft_id: String(p.draft_id || ""), title: String(p.title || ""),
      thesis: String(p.summary || ""), source_url: String(p.source_url || ""), tags: Array.isArray(p.tags) ? p.tags : [],
      published_at: String(p.published_at || ""), url: String(p.url || ""),
    }));
  }

  /**
   * 원본 phase1_gate 3단계: AI 분석 전에 기발행 글과 논점이 겹치는지 본다.
   * 문장 유사도 중복(tags+ngram·ngram)이면 막고, 아니면 같은 제목의 기발행 글이 있는지 본다.
   * 통과하면 경계 후보(boundary) 최대 3개를 돌려준다.
   */
  function publicationGate(material, publications, tagThreshold) {
    const threshold = Number.isInteger(tagThreshold) ? tagThreshold : DEFAULT_TAG_THRESHOLD;
    const title = String(material.title || "");
    const body = chars(String(material.body || "")).slice(0, ANALYSIS_BODY_LIMIT).join("");
    const ledger = publicationLedger(publications, title, 20);
    let boundary = [];
    if (ledger.length) {
      const article = { title, tags: deriveTags(`${title}\n${body}`), claims: material.claims || [] };
      const matches = ledgerSimilarity(article, ledger, threshold);
      const hit = matches.find((m) => m.rule === "tags+ngram" || m.rule === "ngram");
      if (hit) {
        return {
          proceed: false, verdict: "SILENT_DUPLICATE", reason: similarityReason(hit),
          detail: {
            matched: hit.id, by: hit.rule, score: hit.score, title_similarity: hit.title_similarity,
            claim_similarity: hit.claim_similarity, overlap: hit.tag_overlap,
          },
        };
      }
      boundary = matches.filter((m) => m.rule === "boundary").slice(0, 3);
    }
    for (const entry of ledger) {
      if (entry.title && normTitle(entry.title) === normTitle(title)) {
        return {
          proceed: false, verdict: "SILENT_DUPLICATE", reason: `기발행 ${entry.id} '${entry.title}'와 같은 제목`,
          detail: { matched: entry.id, by: "ledger_title" },
        };
      }
    }
    return { proceed: true, reason: "", detail: { boundary } };
  }

  return {
    WEIGHT_TAG, WEIGHT_TITLE, WEIGHT_CLAIM, TAG_RULE_MIN_TEXT, SCORE_RULE_MIN, BOUNDARY_MIN, DEFAULT_TAG_THRESHOLD, TAG_HINTS,
    pyRound, pyFixed, normalize, contentTokens, textSimilarity, similarityMatch, ledgerSimilarity, similarityReason,
    deriveTags, normTitle, publicationSummary, publicationLedger, publicationGate,
  };
});
