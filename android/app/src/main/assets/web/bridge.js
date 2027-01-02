/* Kotlin 브리지(window.CCANative) 를 Promise 로 감싼다. 결과는 MainActivity 가 CCABridge.resolve 로 돌려준다. */
window.CCABridge = (function () {
  "use strict";
  const pending = new Map();
  let seq = 0;

  function call(method, args) {
    return new Promise((resolve, reject) => {
      if (!window.CCANative) {
        reject(new Error("안드로이드 앱 안에서만 동작합니다"));
        return;
      }
      const id = "c" + ++seq;
      pending.set(id, { resolve, reject });
      window.CCANative.call(id, method, JSON.stringify(args || {}));
    });
  }

  function resolve(id, json) {
    const p = pending.get(id);
    if (!p) return;
    pending.delete(id);
    let out;
    try {
      out = JSON.parse(json);
    } catch (_e) {
      p.reject(new Error("앱 응답을 읽지 못했습니다"));
      return;
    }
    if (out.ok) p.resolve(out.data);
    else p.reject(new Error(out.error || "알 수 없는 오류"));
  }

  return { call, resolve };
})();
