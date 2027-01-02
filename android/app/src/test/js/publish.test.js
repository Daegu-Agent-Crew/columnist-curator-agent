// GitHub Pages 발행 파일(mini_app/app.py build_publish_payload 이식) 테스트.
const test = require("node:test");
const assert = require("node:assert/strict");
const core = require("../../main/assets/web/core.js");

const settings = Object.assign(core.defaultSettings(), { pagesBase: "https://me.github.io/blog" });

test("slugifyTitle keeps ascii words and lowercases them", () => {
  assert.equal(core.slugifyTitle("Hello, AI World!"), "hello-ai-world");
});

test("slugifyTitle gives Korean titles a stable hash slug", () => {
  const a = core.slugifyTitle("야간 분류 자동화", "d-1");
  assert.match(a, /^d-1-[0-9a-f]{6}$/);
  assert.equal(a, core.slugifyTitle("야간 분류 자동화", "d-1"));
  assert.notEqual(a, core.slugifyTitle("다른 제목", "d-1"));
});

test("renderMarkdown escapes HTML and renders headings, quotes and lists", () => {
  const html = core.renderMarkdown("# 소제목\n\n<script>x</script> **굵게**\n\n> 인용\n\n- 하나\n- 둘");
  assert.ok(html.includes("<h2>소제목</h2>"));
  assert.ok(html.includes("&lt;script&gt;x&lt;/script&gt; <strong>굵게</strong>"));
  assert.ok(html.includes("<blockquote>인용</blockquote>"));
  assert.ok(html.includes("<ul><li>하나</li><li>둘</li></ul>"));
  assert.ok(!html.includes("<script>"));
});

test("publish payload targets docs/posts and the configured Pages URL", () => {
  const draft = { draft_id: "D-7", title: "Night Sorting <37>", angle_label: "현장 증언" };
  const p = core.buildPublishPayload(draft, "본문 문단", settings, "2026-12-22");
  assert.equal(p.entry.slug, "2026-12-22-night-sorting-37");
  assert.equal(p.path_md, "docs/posts/2026-12-22-night-sorting-37.md");
  assert.equal(p.path_html, "docs/posts/2026-12-22-night-sorting-37.html");
  assert.equal(p.entry.url, "https://me.github.io/blog/posts/2026-12-22-night-sorting-37.html");
  assert.ok(p.md.startsWith("# Night Sorting <37>\n"));
  assert.ok(p.html.includes("<h1>Night Sorting &lt;37&gt;</h1>"));
});

test("publish payload refuses an empty body", () => {
  assert.throws(() => core.buildPublishPayload({ draft_id: "D", title: "t" }, "  ", settings, "2026-12-22"), /비어/);
});

test("mergeIndex replaces the same slug and keeps other entries", () => {
  const merged = core.mergeIndex(
    [{ slug: "a", title: "old" }, { slug: "b", title: "B" }, "garbage"],
    { slug: "a", title: "new" },
  );
  assert.deepEqual(merged.map((e) => e.title), ["B", "new"]);
});

test("publishFiles produces md, html, index.json and index.html under docs/posts", () => {
  const p = core.buildPublishPayload({ draft_id: "D", title: "Post" }, "body", settings, "2026-12-22");
  const files = core.publishFiles(p, [{ slug: "old", title: "Old <b>", date: "2026-01-01" }]);
  assert.deepEqual(files.map((f) => f.path), [
    "docs/posts/2026-12-22-post.md",
    "docs/posts/2026-12-22-post.html",
    "docs/posts/index.json",
    "docs/posts/index.html",
  ]);
  const index = JSON.parse(files[2].text);
  assert.equal(index.length, 2);
  assert.ok(files[3].text.includes("Old &lt;b&gt;"));
});

test("publication fingerprint changes with content and target but not with key order", () => {
  const draft = { draft_id: "D", title: "t", angle_label: "a", content: "본문", revision_id: "r2" };
  const fp = core.publicationFingerprint(draft, settings);
  assert.equal(fp, core.publicationFingerprint(Object.assign({}, draft), settings));
  assert.notEqual(fp, core.publicationFingerprint(Object.assign({}, draft, { content: "바뀐 본문" }), settings));
  assert.notEqual(fp, core.publicationFingerprint(draft, Object.assign({}, settings, { branch: "gh-pages" })));
});

test("normalizeRepo accepts owner/name only", () => {
  assert.equal(core.normalizeRepo(" me/blog "), "me/blog");
  assert.throws(() => core.normalizeRepo("../etc"), /owner\/repository/);
  assert.throws(() => core.normalizeRepo("https://github.com/me/blog"), /owner\/repository/);
});
