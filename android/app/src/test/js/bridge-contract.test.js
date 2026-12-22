// 웹 화면이 부르는 브리지 메서드가 모두 Kotlin AppServices 에 있는지, 테스트 가짜와 계약이 같은지 검사한다.
const test = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const { fakeNative } = require("./helpers.js");

const web = path.join(__dirname, "../../main/assets/web");
const kotlin = fs.readFileSync(path.join(__dirname, "../../main/java/com/daegu/curator/AppServices.kt"), "utf8");
const handlers = new Set([...kotlin.matchAll(/"([a-z]+\.[a-zA-Z]+)" handles/g)].map((m) => m[1]));
const called = new Set();
for (const f of fs.readdirSync(web).filter((n) => n.endsWith(".js"))) {
  for (const m of fs.readFileSync(path.join(web, f), "utf8").matchAll(/call\("([a-z]+\.[a-zA-Z]+)"/g)) called.add(m[1]);
}

test("every bridge method used by the web app exists in AppServices.kt", () => {
  assert.ok(called.size > 15);
  assert.deepEqual([...called].filter((m) => !handlers.has(m)), []);
});

test("the test fake implements the methods the workflow depends on", async () => {
  const native = fakeNative();
  const missing = [];
  for (const m of called) {
    if (["secrets.set", "secrets.clear", "backup.export", "backup.import", "share.text"].includes(m)) continue; // 화면 전용 · Kotlin 테스트에서 검사
    try {
      await native.call(m, {});
    } catch (e) {
      if (/없는 메서드/.test(e.message)) missing.push(m);
    }
  }
  assert.deepEqual(missing, []);
});

test("new Kotlin handlers read the argument names the web app sends", () => {
  for (const arg of ['"expectUpdatedAt"', '"expectVersion"', '"expectRevisionId"', '"meta"', '"temperature"', '"source"', '"key"', '"text"', '"ledger"']) {
    assert.ok(kotlin.includes(arg), arg);
  }
});
