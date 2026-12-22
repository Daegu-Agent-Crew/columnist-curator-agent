/*
 * 편집 흐름 — 글감 추가 → 코드 게이트 → Gemini 분석 → 방향 채택 → 초안 → 다시 쓰기·복원 → GitHub 발행.
 * 화면(app.js)과 Kotlin 브리지(call) 사이의 순서만 다룬다. 규칙은 core.js 에 있다.
 */
(function (root, factory) {
  const api = factory();
  if (typeof module !== "undefined" && module.exports) module.exports = api;
  else root.CCAWorkflow = api;
})(typeof self !== "undefined" ? self : this, function () {
  "use strict";

  function localDate() {
    const d = new Date();
    const pad = (n) => String(n).padStart(2, "0");
    return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`;
  }

  function firstLine(text) {
    const line = String(text || "").split("\n").find((l) => l.trim()) || "제목 없음";
    return line.trim().slice(0, 60);
  }

  function createWorkflow(deps) {
    const call = deps.call;
    const core = deps.core;
    const today = deps.today || localDate;
    const now = deps.now || (() => new Date().toISOString());

    async function settings() {
      return Object.assign(core.defaultSettings(), (await call("settings.get")) || {});
    }

    async function getMaterial(id) {
      const m = await call("materials.get", { id });
      if (!m) throw new Error(`글감 ${id} 를 찾지 못했습니다`);
      return m;
    }

    async function getDraft(id) {
      const d = await call("drafts.get", { id });
      if (!d) throw new Error(`초안 ${id} 를 찾지 못했습니다`);
      return d;
    }

    /** 화면·복사·발행이 같은 본문을 쓰도록 출처·짧은 인용을 붙인 초안. */
    async function decoratedDraft(id) {
      const d = await getDraft(id);
      return core.decorateDraft(d, d.references ? null : await call("materials.get", { id: d.material_id }));
    }

    async function addMaterial(input) {
      const url = String(input.url || "").trim();
      const text = String(input.text || "").trim();
      const title = String(input.title || "").trim();
      if (!url && !text) throw new Error("URL 또는 본문을 입력해 주세요");
      if (url) {
        let parsed;
        try { parsed = new URL(url); } catch { throw new Error("올바른 http/https URL을 입력해 주세요"); }
        if (!["http:", "https:"].includes(parsed.protocol) || !parsed.hostname) {
          throw new Error("올바른 http/https URL을 입력해 주세요");
        }
      }
      const s = await settings();
      const existing = (await call("materials.list")) || [];
      if (url) {
        const dup = existing.find((m) => m.url && core.normalizeUrl(m.url) === core.normalizeUrl(url));
        if (dup) return { duplicate: dup, material: null };
      }
      let body = text;
      let sourceTitle = "";
      let finalUrl = url;
      let truncated = false;
      if (url && !text) {
        const page = await call("fetch.url", { url });
        body = page.text;
        sourceTitle = page.title || "";
        finalUrl = page.finalUrl || url;
        truncated = !!page.truncated;
      }
      const material = {
        url: finalUrl,
        title: title || sourceTitle || firstLine(body),
        user_title: !!title,
        source_title: sourceTitle,
        body,
        truncated,
        added_at: now(),
        decisions: [],
      };
      const gate = core.preFilter(material, {
        bannedPhrases: s.bannedPhrases,
        requireEvidence: s.requireEvidence,
        existing: existing.map((m) => ({ id: m.id, url: m.url, contentHash: m.content_hash })),
      });
      if (gate.verdict === "SILENT_DUPLICATE") {
        return { duplicate: existing.find((m) => m.id === gate.details.matched) || null, material: null };
      }
      material.content_hash = gate.contentHash;
      material.gate = { verdict: gate.verdict, reason: gate.reason, proceed: gate.proceed, details: gate.details };
      material.status = gate.proceed ? "new" : "filtered";
      return { duplicate: null, material: await call("materials.save", { material }) };
    }

    async function analyze(id) {
      const s = await settings();
      const m = await getMaterial(id);
      const ledger = (await call("publications.list", { query: "", limit: 50 })) || [];
      const res = await call("gemini.generate", { prompt: core.buildAnalysisPrompt(m, s, ledger), json: true, maxTokens: 8192 });
      const analysis = core.normalizeAnalysis(core.parseModelJson(res.text), { source: m.body, url: m.url, angleStyles: s.angleStyles });
      const updated = Object.assign({}, m, {
        analysis,
        analysis_meta: { model: res.model, at: now(), chars: String(m.body || "").length, engine: "gemini-rest" },
        status: analysis.decision.startsWith("SILENT") ? "silent" : "analyzed",
      });
      if (!m.user_title && analysis.title) updated.title = analysis.title;
      return call("materials.save", { material: updated });
    }

    async function decide(id, action, reason) {
      const statuses = { hold: "held", reject: "rejected" };
      if (!(action in statuses) && action !== "restore") throw new Error(`알 수 없는 결정입니다(${action})`);
      const m = await getMaterial(id);
      const status = action === "restore" ? (m.analysis ? (m.analysis.decision.startsWith("SILENT") ? "silent" : "analyzed") : "new") : statuses[action];
      const decisions = (m.decisions || []).concat([{ action, reason: String(reason || "").trim(), at: now() }]);
      return call("materials.save", { material: Object.assign({}, m, { status, decisions }) });
    }

    async function createDraft(id, opts) {
      const note = String((opts && opts.note) || "").trim();
      const angleId = opts && opts.angleId;
      const s = await settings();
      const m = await getMaterial(id);
      if (!m.analysis && !note) throw new Error("먼저 자료를 분석하거나 내 방향을 적어 주세요");
      const angle = core.findAngle(m.analysis, angleId);
      const res = await call("gemini.generate", { prompt: core.buildDraftPrompt(m, angleId, note, s), json: false, maxTokens: 4096 });
      const content = core.cleanDraft(res.text);
      if (!content) throw new Error("모델이 빈 초안을 돌려줬습니다. 다시 시도해 주세요");
      const draft = await call("drafts.create", {
        materialId: m.id,
        title: m.title,
        angleLabel: angle ? angle.title : note ? "내 방향" : "",
        content,
        note,
        references: core.draftReferences(m),
      });
      await call("materials.save", {
        material: Object.assign({}, m, {
          status: "drafted",
          chosen_angle: angle ? angle.id : null,
          decisions: (m.decisions || []).concat([{ action: "adopt", angle: angle ? angle.id : null, reason: note, at: now() }]),
        }),
      });
      return Object.assign({}, draft, { lint_problems: core.lintPackText(content, s.bannedPhrases) });
    }

    async function revise(draftId, instruction) {
      const s = await settings();
      const d = await getDraft(draftId);
      const res = await call("gemini.generate", { prompt: core.buildRevisionPrompt(d.content, instruction, s), json: false, maxTokens: 4096 });
      const content = core.cleanDraft(res.text);
      if (!content) throw new Error("모델이 빈 본문을 돌려줬습니다. 다시 시도해 주세요");
      // 새 버전은 지금 원문의 발췌로, 참조가 없던 이전 버전은 같은 발췌로 고정한다(mini_app api_draft_revise).
      const references = core.draftReferences(await call("materials.get", { id: d.material_id }));
      return call("drafts.addRevision", { draftId, kind: "revise", content, note: String(instruction || "").trim() || "현재 설정으로 다시 쓰기", references, freezeLatest: true });
    }

    async function restore(draftId, revId) {
      const d = await getDraft(draftId);
      const rev = (d.revisions || []).find((r) => r.rev_id === revId);
      if (!rev) throw new Error("복원할 버전을 찾지 못했습니다");
      // 참조를 남기기 전 버전은 더 새 원문의 발췌를 빌려 오지 않는다.
      const references = rev.references || { title: "", url: "", quotes: [] };
      return call("drafts.addRevision", { draftId, kind: "restore", content: rev.content, note: `${revId} 복원`, references });
    }

    async function setDisplay(draftId, field, on) {
      if (field !== "source" && field !== "quotes") throw new Error("출처·인용 표시 여부를 선택해 주세요.");
      const d = await getDraft(draftId);
      const display = Object.assign({ source: false, quotes: false }, d.display || {});
      display[field] = !!on;
      const args = { draftId, source: !!display.source, quotes: !!display.quotes };
      // 처음 쓸 때 이전 초안의 참조를 고정해, 이후 원문이 바뀌어도 붙임 글이 흔들리지 않게 한다.
      if (!d.references) args.legacyReferences = core.draftReferences(await call("materials.get", { id: d.material_id }));
      const saved = await call("drafts.setDisplay", args);
      return core.decorateDraft(saved, saved.references ? null : await call("materials.get", { id: saved.material_id }));
    }

    async function publicationState(draft) {
      const s = await settings();
      const fingerprint = core.publicationFingerprint(draft, s);
      const pub = draft.publication;
      return { fingerprint, published: !!(pub && pub.fingerprint === fingerprint), changedSincePublish: !!(pub && pub.fingerprint !== fingerprint) };
    }

    async function publish(draftId, opts) {
      const s = await settings();
      const repo = core.normalizeRepo(s.repo);
      const d = await decoratedDraft(draftId);
      const payload = core.buildPublishPayload(d, d.composed_content, s, today());
      const pat = String((opts && opts.pat) || "").trim();
      const indexText = await call("github.index", { repo, branch: s.branch, pat });
      let remote = [];
      try {
        remote = String(indexText || "").trim() ? JSON.parse(indexText) : [];
      } catch (_e) {
        remote = [];
      }
      return call("github.publish", {
        draftId,
        fingerprint: core.publicationFingerprint(d, s),
        repo,
        branch: s.branch,
        entry: payload.entry,
        files: core.publishFiles(payload, remote),
        pat,
        remember: !!(opts && opts.remember),
      });
    }

    async function saveSettings(partial) {
      const merged = Object.assign(await settings(), partial || {});
      merged.repo = core.normalizeRepo(merged.repo);
      merged.branch = String(merged.branch || "").trim() || "main";
      if (!/^https:\/\//.test(String(merged.pagesBase || ""))) throw new Error("Pages 주소는 https:// 로 시작해야 합니다");
      return call("settings.save", { settings: merged });
    }

    return { settings, saveSettings, addMaterial, analyze, decide, createDraft, revise, restore, setDisplay, decoratedDraft, publicationState, publish };
  }

  return { createWorkflow };
});
