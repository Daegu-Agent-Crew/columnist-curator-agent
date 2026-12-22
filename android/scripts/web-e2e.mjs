// 번들 화면(assets/web)을 실제 브라우저(CDP)로 띄워 주요 흐름을 조작한다 — 에뮬레이터 없이 하는 L2 검사.
// Kotlin 브리지는 테스트용 가짜(app/src/test/js/helpers.js)를 window.CCANative 로 주입한다. 실제 Gemini·GitHub 호출 없음.
// 사용: CDP=http://127.0.0.1:9222 PW_DIR=<playwright-core 가 있는 폴더> node scripts/web-e2e.mjs [스크린샷 폴더]
import { createRequire } from "node:module";
import http from "node:http";
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

const here = path.dirname(fileURLToPath(import.meta.url));
const webDir = path.join(here, "../app/src/main/assets/web");
const helpers = fs.readFileSync(path.join(here, "../app/src/test/js/helpers.js"), "utf8");
const require = createRequire(path.join(process.env.PW_DIR || process.cwd(), "index.js"));
const { chromium } = require("playwright-core");
const shotDir = process.argv[2] || "";

const types = { ".html": "text/html; charset=utf-8", ".js": "text/javascript; charset=utf-8", ".css": "text/css; charset=utf-8" };
const server = http.createServer((req, res) => {
  const name = path.normalize(decodeURIComponent(new URL(req.url, "http://x").pathname)).replace(/^\/+/, "") || "index.html";
  const file = path.join(webDir, name);
  if (!file.startsWith(webDir) || !fs.existsSync(file)) return res.writeHead(404).end();
  res.writeHead(200, { "content-type": types[path.extname(file)] || "application/octet-stream" }).end(fs.readFileSync(file));
});
await new Promise((r) => server.listen(0, "127.0.0.1", r));
const base = `http://127.0.0.1:${server.address().port}/`;

// CSP 가 eval 을 막으므로 helpers.js 를 문자열 결합으로 그대로 넣는다(eval 없음).
const initScript = `(() => {
  const module = { exports: {} };
  const require = () => ({});
  ${helpers}
  const fake = module.exports;
  let native = null;
  window.__native = () => native;
  window.CCANative = {
    call(id, method, argsJson) {
      if (!native) {
        const g = fake.fakeGemini();
        native = fake.fakeNative({
          "sources.fetch": ({ source }) => ({ items: source.id === "geeknews" ? [{ id: "g1", title: "수집된 새 글 제목", url: "https://news.hada.io/topic?id=1", summary: "피드 요약" }] : [], error: "" }),
          // YouTube 무자막 → 붙여넣기 안내, GeekNews 토픽 → 따라간 원문(다른 본문), 그 밖은 기본 기사.
          "fetch.media": ({ url }) => url.includes("youtu")
            ? { status: "no_captions", media: "youtube", title: "자막 없는 영상", note: "자막을 받지 못했습니다 — 유튜브 페이지 O · 자막 트랙 X(자막 트랙 0개) · Gemini 영상 인식 X(Gemini 키 없음). 본문을 붙여 넣어 주세요.", diagnostics: [] }
            : url.includes("news.hada.io")
              ? { status: "ok", media: "web", title: "따라간 원문", body: "2025년 6월 서울시 버스 노선 120개 중 30개가 수요응답형으로 바뀌었다. 운영사 대표는 “대기 시간이 40% 줄었다”고 말했다.", source_url: "https://orig.example/bus", topic_url: url, original_url: "https://orig.example/bus", method: "geeknews_original", note: "", diagnostics: [] }
              : { status: "ok", media: "web", source_url: url, title: "원문 제목", body: fake.ARTICLE, method: "web_html", note: "", diagnostics: [] },
          "share.text": () => true,
          "backup.export": () => JSON.stringify({ format: "fake" }),
          // Kotlin 가져오기(BackupImport)는 JVM 테스트가 맡는다. 여기서는 화면 배선만: 충돌이면 거절, 아니면 글감을 더한다.
          "backup.import": ({ text }) => {
            const b = JSON.parse(text);
            if (b.conflict) throw new Error("기기에 이미 있는 항목과 내용이 달라 아무것도 가져오지 않았습니다: 글감 M-imported");
            for (const m of b.materials) native.db.materials.push(m);
            return { materials: b.materials.length, drafts: 0, revisions: 0, publications: 0, docs: 0, settings: false, skipped: 0, dropped_secret_keys: 1 };
          },
        }, {
          // window.__slowRead 가 켜지면 원문 읽기 응답을 늦춰 화면의 '분석 취소'를 누를 시간을 만든다.
          gemini: { read: (a) => window.__slowRead ? new Promise((r) => setTimeout(() => r(g.handler(a)), 2500)) : g.handler(a) },
        });
      }
      native.call(method, JSON.parse(argsJson))
        .then((data) => window.CCABridge.resolve(id, JSON.stringify({ ok: true, data: data === undefined ? null : data })))
        .catch((e) => window.CCABridge.resolve(id, JSON.stringify({ ok: false, error: e.message })));
    },
  };
})();`;

const results = [];
const check = (name, ok, detail) => {
  results.push({ name, ok: !!ok, detail: detail || "" });
  console.log(`${ok ? "PASS" : "FAIL"} ${name}${detail ? " — " + detail : ""}`);
};

const browser = await chromium.connectOverCDP(process.env.CDP || "http://127.0.0.1:9222");
const ctx = await browser.newContext({ viewport: { width: 390, height: 844 }, deviceScaleFactor: 2, hasTouch: true, locale: "ko-KR", timezoneId: "Asia/Seoul" });
await ctx.addInitScript(initScript);
const page = await ctx.newPage();
const errors = [];
page.on("pageerror", (e) => errors.push("pageerror: " + e.message));
page.on("console", (m) => m.type() === "error" && errors.push("console: " + m.text()));
const shot = async (name) => shotDir && page.screenshot({ path: path.join(shotDir, name), fullPage: false });
// 원격 CDP 는 레이아웃(innerText)이 늦게 갱신된다. 보이는 화면(hidden 아닌 view)과 토스트의 DOM 텍스트로 확인한다.
const VISIBLE = () => ["view-desk", "view-detail", "view-settings"].map((id) => document.getElementById(id)).filter((v) => !v.hidden).map((v) => v.textContent).join("\n") + "\n" + document.getElementById("toast").textContent;
const text = () => page.evaluate(`(${VISIBLE})()`);
// 원격 CDP 는 화면 밖 요소로 스크롤하지 못한다 — 요소가 붙어 있고 비활성이 아닌지 확인한 뒤 DOM click.
const domClick = async (sel) => {
  const ok = await page.evaluate((s) => {
    const el = document.querySelector(s);
    if (!el || el.disabled) return false;
    el.click();
    return true;
  }, sel);
  if (!ok) throw new Error(`누를 수 없는 요소: ${sel}`);
};
// 값을 넣고 앱이 듣는 input 이벤트를 보낸다.
const domFill = async (sel, value) => {
  const ok = await page.evaluate(([s, v]) => {
    const el = document.querySelector(s);
    if (!el || el.disabled) return false;
    el.value = v;
    el.dispatchEvent(new Event("input", { bubbles: true }));
    return true;
  }, [sel, value]);
  if (!ok) throw new Error(`입력할 수 없는 요소: ${sel}`);
};
// Termux 원격 CDP 는 레이아웃 갱신이 늦어 캡처로 한 프레임을 확정한다.
const settle = () => page.screenshot().then(() => undefined);
// 가짜 저장소 상태를 읽는다(CDP 평가식이라 페이지 CSP 의 eval 금지와 무관).
const db = (fn, arg) => page.evaluate(`(${fn.toString()})(window.__native().db, ${JSON.stringify(arg === undefined ? null : arg)})`);
const waitText = (t, timeout = 8000) => page.waitForFunction(`(${VISIBLE})().includes(${JSON.stringify(t)})`, null, { timeout }).then(() => true, () => false);

try {
  await page.goto(base + "index.html", { waitUntil: "load" });
  await page.waitForFunction(() => document.getElementById("inboxList")?.textContent.includes("글감이 없습니다"));
  check("데스크 렌더", await waitText("모아 둔 글감"));
  await shot("01-desk.png");

  // 글감 추가: URL 입력 후 Enter. 한글 조합 중 Enter 는 제출하지 않는다.
  await page.click("#quickToggle");
  // Termux 원격 CDP의 레이아웃 갱신이 지연되는 경우가 있어 캡처로 한 프레임 확정한다.
  await page.screenshot();
  await page.fill("#add-url", "https://news.example/a");
  await page.evaluate(() => document.getElementById("add-url").dispatchEvent(new KeyboardEvent("keydown", { key: "Enter", isComposing: true, bubbles: true })));
  await page.waitForTimeout(300);
  check("조합 중 Enter 는 제출 안 함", (await page.evaluate(() => window.__native() ? window.__native().db.materials.length : 0)) === 0);
  // YouTube 무자막: 입력을 유지한 채 붙여넣기 칸을 연다.
  await page.fill("#add-url", "https://youtu.be/abcdefghijk");
  await page.press("#add-url", "Enter");
  check("YouTube 무자막 → 붙여넣기 안내", await page.waitForFunction(() => !document.getElementById("add-text").hidden && document.getElementById("toast").textContent.includes("자막 트랙") && document.getElementById("add-title").value === "자막 없는 영상", null, { timeout: 5000 }).then(() => true, () => false));
  await page.evaluate(() => { document.getElementById("add-title").value = ""; document.getElementById("add-text").value = ""; });
  await page.fill("#add-url", "https://news.example/a");
  await page.press("#add-url", "Enter");
  await page.waitForFunction(() => !document.getElementById("view-detail").hidden && document.getElementById("detailBody").innerHTML.length > 0);
  await page.screenshot();
  check("Enter 로 글감 추가 → 상세", await waitText("AI 분석"));

  // 전체 원문 구간 분석
  await domClick('[data-action="analyze"]');
  await page.waitForFunction(() => document.getElementById("detailBody")?.innerHTML.includes("원문 재료"));
  await settle();
  check("분석 완료·구간 표시", await waitText("1/1구간 모두 읽음"));
  check("원문 재료·평가 표시", (await text()).includes("원문 재료") && (await text()).includes("평가"));
  check("실행 기록 저장·내려받기 버튼", (await db((d) => Object.keys(d.docs).filter((k) => k.startsWith("run:")).length)) === 1 && (await page.locator('[data-action="export-run"]').count()) > 0);
  await domClick('[data-action="export-run"]');
  check("실행 기록 공유(키 없음)", await page.waitForFunction(() => { const c = window.__native().calls.filter((x) => x.method === "share.text").at(-1); return c && c.args.text.includes("read_source_chunks") && !/AIza|x-goog-api-key/.test(c.args.text); }, null, { timeout: 5000 }).then(() => true, () => false));
  await shot("02-detail-analyzed.png");

  // 자료 보강 대화 — 원격 CDP 가 펼침 영역으로 스크롤하지 못해 DOM 클릭을 쓰고 실제 상태를 확인한다.
  await domClick("#enrichmentPanel > summary");
  check("보강 패널 펼침", await page.evaluate(() => document.getElementById("enrichmentPanel").open));
  await domFill("#enrichMessage", "부족한 근거는?");
  await domFill("#enrichBody", "다른 센터 자료: 5곳 중 1곳만 자동화했다.");
  await domClick('[data-action="enrich-send"]');
  check("보강 대화 답변", await waitText("다른 센터 자료를 보태 보세요"));
  check("AI 제안·본문 후보 저장", (await db((d) => { const st = Object.entries(d.docs).find(([k]) => k.startsWith("enrichment:"))[1]; return st.candidates.map((c) => c.kind).sort().join(","); })) === "ai_note,excerpt");
  await domClick('[data-enrich-apply][data-mode="add"]');
  check("자료에 추가", (await waitText("1개 반영")) && (await db((d) => (d.materials[0].supplements || []).length)) === 1);
  await settle();
  await shot("03-enrichment.png");
  await domClick('[data-enrich-apply][data-mode="remove"]');
  check("반영 해제", (await waitText("0개 반영")) && (await db((d) => (d.materials[0].supplements || []).length)) === 0);
  await domClick('[data-enrich-apply][data-mode="add"]');
  await waitText("1개 반영");

  // 초안 작성 → 초안함
  await domClick('[data-action="draft"]');
  check("초안 생성·루브릭 표시", (await waitText("루브릭")) && (await db((d) => d.drafts.length)) === 1);
  check("초안 프롬프트에 보강 자료", await page.evaluate(() => window.__native().gemini.log.find((l) => l.kind === "draft").args.prompt.includes("[보강 자료 — 원자료와 구분]")));
  await domFill("#instruction", "도입을 짧게");
  await page.press("#instruction", "Enter");
  check("다시 쓰기 새 버전", (await waitText("도입을 줄였습니다")) && (await db((d) => d.drafts[0].revisions.map((r) => r.kind).join(","))) === "draft,revise");
  await settle();
  await shot("04-draft.png");
  // 보강 후보를 초안에 반영 → 새 버전
  await domClick('[data-open-material]');
  await page.waitForFunction(() => !document.getElementById("view-detail").hidden);
  if (!(await page.evaluate(() => document.getElementById("enrichmentPanel").open))) await domClick("#enrichmentPanel > summary");
  await page.waitForSelector("[data-enrich-draft]:not([disabled])", { state: "attached" });
  await domClick("[data-enrich-draft]:not([disabled])");
  check("초안에 반영 → 보강 반영 버전", await page.waitForFunction(() => window.__native().db.drafts[0].revisions.at(-1).kind === "enrich", null, { timeout: 8000 }).then(() => true, () => false));

  // 설정: 평가 기준표·스타일·출처
  await domClick("#settingsBtn");
  check("설정 화면·평가 기준표", await waitText("평가 기준표"));
  await domClick('[data-use-id="fun_humor"][data-use-track="write"]');
  check("스타일 작성 켬", (await waitText("유머 감각 작성 켬")) && (await db((d) => d.settings.rubric.write.includes("fun_humor"))));
  await domClick('[data-rubric-edit="cr_1_core_message"]');
  await page.waitForSelector('textarea[data-rubric-prompt="cr_1_core_message"]', { state: "attached" });
  await domFill('textarea[data-rubric-prompt="cr_1_core_message"]', "첫 문장에 숫자");
  await domClick('[data-rubric-save="cr_1_core_message"]');
  check("항목 프롬프트 저장", (await waitText("cr_1_core_message 프롬프트 저장")) && (await db((d) => d.settings.rubric.overrides.cr_1_core_message)) === "첫 문장에 숫자");
  await domClick('[data-action="collect"]');
  check("지금 가져오기 결과", (await waitText("신규 1건")) && (await db((d) => d.materials.filter((m) => m.origin === "collected").length)) === 1);
  await settle();
  await shot("05-settings.png");

  // 스타일이 켜진 상태의 다시 쓰기 → 별도 스타일 검토가 실제로 호출된다
  await domClick('[data-tab="drafts"]');
  await page.waitForSelector("#instruction", { state: "attached" }).catch(() => domClick("[data-dtoggle]"));
  if (!(await page.locator("#instruction").count())) await domClick("[data-dtoggle]");
  await page.waitForSelector("#instruction", { state: "attached" });
  await domFill("#instruction", "유머를 살려");
  await domClick('[data-action="revise"]');
  check("스타일 검토 표시", (await waitText("스타일 검토")) && (await page.evaluate(() => window.__native().gemini.log.some((l) => l.kind === "styleReview"))));

  // 수집 글감: GeekNews 원문을 따라간 글감 → 수집 자료 분석 → 진행 중 취소
  const collectedId = await db((d) => d.materials.find((m) => m.origin === "collected").id);
  await domClick("#settingsBtn");
  await page.waitForSelector(`[data-open-material="${collectedId}"]`, { state: "attached" });
  await domClick(`[data-open-material="${collectedId}"]`);
  check("수집 글감 → 수집 자료 분석 버튼", await waitText("수집 자료 분석"));
  check("GeekNews 원문·토픽 주소", (await text()).includes("GeekNews 토픽") && (await db((d, id) => d.materials.find((m) => m.id === id).url, collectedId)) === "https://orig.example/bus");
  await page.evaluate(() => (window.__slowRead = true));
  await domClick('[data-action="analyze"]');
  await page.waitForSelector('[data-action="cancel-analysis"]', { state: "attached" });
  check("진행 중 취소 버튼·구간 진행", (await text()).includes("분석 중"));
  await domClick('[data-action="cancel-analysis"]');
  check("취소 후 저장 없음", await page.waitForFunction(() => document.getElementById("detailBody").textContent.includes("분석 취소됨"), null, { timeout: 8000 }).then(() => true, () => false));
  check("취소된 실행 기록", (await db((d, id) => !d.materials.find((m) => m.id === id).analysis && Object.values(d.docs).some((x) => x.status === "cancelled"), collectedId)));
  await page.evaluate(() => (window.__slowRead = false));

  // 발행 기록: 제목뿐 아니라 발행 본문 요약으로도 찾는다(원본 api_publications)
  await db((d) => d.publications.push(
    { fingerprint: "fp-a", slug: "2026-12-10-a", title: "첫 번째 칼럼", summary: "야간 분류 자동화 현장을 다뤘다.", published_at: "2026-12-10T09:00:00+09:00", url: "https://x.example/a" },
    { fingerprint: "fp-b", slug: "2026-12-11-b", title: "두 번째 칼럼", summary: "커피 이야기", published_at: "2026-12-11T09:00:00+09:00", url: "https://x.example/b" },
  ));
  await domClick('[data-action="back"]');
  await domClick('[data-tab="publications"]');
  await domFill("#pub-query", "야간 분류");
  await domClick('[data-action="pub-search"]');
  check("발행 기록 본문 요약 검색", (await waitText("1개 · 1 / 1페이지")) && (await text()).includes("첫 번째 칼럼") && (await text()).includes("야간 분류 자동화 현장을 다뤘다.") && !(await text()).includes("두 번째 칼럼"));

  // 백업 가져오기: 거절이면 사유를 보여 주고 아무것도 더하지 않으며, 성공하면 데스크에 바로 보인다
  await domClick("#settingsBtn");
  await page.waitForSelector("#import-box", { state: "attached" });
  const before = await db((d) => d.materials.length);
  await domFill("#import-box", JSON.stringify({ conflict: true, materials: [{ id: "M-imported", title: "가져온 글감", body: "본문", status: "new" }] }));
  await domClick('[data-action="import"]');
  check("가져오기 충돌 → 사유 표시·변화 없음", (await waitText("아무것도 가져오지 않았습니다")) && (await db((d) => d.materials.length)) === before && (await page.evaluate(() => document.getElementById("import-box").value.length)) > 0);
  await domFill("#import-box", JSON.stringify({ materials: [{ id: "M-imported", title: "가져온 글감", body: "본문", status: "new" }] }));
  await domClick('[data-action="import"]');
  check("가져오기 성공 → 결과 요약", await waitText("백업을 가져왔습니다: 글감 1 · 키처럼 보이는 설정 1개 제외"));
  await domClick('[data-action="back"]');
  await domClick('[data-tab="inbox"]');
  check("가져온 글감이 데스크에 보임", await waitText("가져온 글감"));

  // 원문 교체: 채택·초안이 있는 첫 글감의 원문을 확인 후 바꾼다 → 다시 확인 표시, 이전 초안 보존
  const repId = await db((d) => d.materials.find((m) => m.url === "https://news.example/a").id);
  const draftBefore = await db((d, id) => JSON.stringify(d.drafts.filter((x) => x.material_id === id)), repId);
  const NEW_BODY = "2025년 1월 같은 물류센터 37곳 중 20곳이 주간 분류까지 자동화했다. 노조 대표 이영희 씨는 \"야간 인력이 30% 줄었다\"고 말했다.";
  await domClick('[data-action="back"]');
  await domClick('[data-tab="inbox"]');
  await page.waitForSelector(`[data-open-material="${repId}"]`, { state: "attached" });
  await domClick(`[data-open-material="${repId}"]`);
  await page.waitForSelector("#replace-body", { state: "attached" });
  check("원문 교체 버튼은 확인 전 비활성", await page.evaluate(() => document.querySelector('[data-action="replace-source"]').disabled));
  await domFill("#replace-body", NEW_BODY);
  await domClick("#confirm-replace");
  await domClick('[data-action="replace-source"]');
  check("원문 교체 성공 → '원문 바뀜 · 다시 확인'", (await waitText("원문 바뀜 · 다시 확인")) && (await waitText("원문이 바뀌었습니다")));
  check("교체 후 원문·무효화 기록 저장", await db((d, id) => {
    const m = d.materials.find((x) => x.id === id);
    return m.body.startsWith("2025년 1월") && m.status === "invalidated" && m.decisions.at(-1).action === "invalidate";
  }, repId));
  check("이전 초안 그대로·'이전 원문 기준' 표시", (await db((d, id) => JSON.stringify(d.drafts.filter((x) => x.material_id === id)), repId)) === draftBefore && (await text()).includes("이전 원문 기준"));
  await settle();
  await shot("06-source-replaced.png");
  // 다시 고르기(초안 쓰기) 하면 다시 확인 상태가 풀린다
  await domClick('[data-action="draft"]');
  check("다시 고르면 다시 확인 해제", await page.waitForFunction((id) => window.__native().db.materials.find((m) => m.id === id).status === "drafted", repId, { timeout: 8000 }).then(() => true, () => false));

  // 직접 고르기: 침묵 글감 → 모델 호출 없이 방향 3개·질문 3개, 되돌리기
  await page.evaluate(() => window.__native().call("materials.save", { material: {
    id: "M-silent", title: "침묵 글감", user_title: true, status: "silent", decisions: [],
    body: "2024년 5월 대구 시내버스 노선 90개 중 15개가 개편됐다. 시민 박지훈 씨는 \"환승이 한 번 늘었다\"고 말했다. 시는 연말까지 만족도 조사를 한다고 밝혔다.",
    analysis: { decision: "SILENT_CONSTITUTION", reason: "근거가 한 사람 증언뿐", summary: "노선 개편 보도", angles: [], facts: [], claims: [], questions: [] },
  } }));
  const geminiBefore = await page.evaluate(() => window.__native().gemini.log.length);
  if (await page.evaluate(() => !document.getElementById("view-detail").hidden)) await domClick('[data-action="back"]');
  await domClick('[data-tab="inbox"]');
  await page.waitForSelector('[data-open-material="M-silent"]', { state: "attached" });
  await domClick('[data-open-material="M-silent"]');
  await page.waitForFunction(() => document.getElementById("detailBody").textContent.includes("직접 고르기"));
  await domClick("#dotsBtn");
  await domClick('[data-action="force-adopt"]');
  check("직접 고르기 → 방향 3개·질문 3개", (await waitText("직접 고름")) && (await waitText("직접 고른 방향")) && (await page.evaluate(() => document.querySelectorAll('input[name="angle"][value]:not([value=""])').length === 3 && document.querySelectorAll(".questions li").length === 3)));
  check("직접 고르기는 모델 호출 없음·이력 보존", (await page.evaluate(() => window.__native().gemini.log.length)) === geminiBefore && (await db((d) => {
    const m = d.materials.find((x) => x.id === "M-silent");
    return m.status === "analyzed" && m.analysis.decision === "SILENT_CONSTITUTION" && m.decisions.at(-1).action === "force" && m.decisions.at(-1).pack.angles.length === 3;
  })));
  await settle();
  await shot("07-force-adopt.png");
  await domClick("#dotsBtn");
  await domClick('[data-action="decide"][data-value="restore"]');
  check("직접 고르기 되돌리기 → 침묵", await page.waitForFunction(() => {
    const m = window.__native().db.materials.find((x) => x.id === "M-silent");
    return m.status === "silent" && m.decisions.map((d) => d.action).join(",") === "force,restore";
  }, null, { timeout: 8000 }).then(() => true, () => false));

  // 다크 모드
  await page.emulateMedia({ colorScheme: "dark" });
  await domClick('[data-action="back"]');
  const bg = await page.evaluate(() => getComputedStyle(document.body).backgroundColor);
  check("다크 모드 배경", bg === "rgb(20, 22, 32)", bg);
  await settle();
  await shot("06-desk-dark.png");
} catch (e) {
  check("시나리오 실행", false, e.message);
}
check("페이지·콘솔 오류 없음", errors.length === 0, errors.join(" | "));
await ctx.close();
await browser.close();
server.close();
const failed = results.filter((r) => !r.ok).length;
console.log(`checks: ${results.length} · failed: ${failed}`);
process.exit(failed ? 1 : 0);
