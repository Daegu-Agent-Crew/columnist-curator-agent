# Android Standalone APK Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Ship a debug APK that runs the mini_app UI, SQLite data and Gemini material analysis entirely on the phone (Chaquopy Python + WebView), with no Termux and no remote backend.

**Architecture:** Chaquopy embeds CPython 3.11 in the APK. `mini_app/android_entry.py` seeds a writable repo copy in the app's files dir, sets env, and serves the existing Flask app on `127.0.0.1` from a background thread. A Java `MainActivity` hosts a WebView on that origin; a JS bridge supplies the per-launch `X-App-Token` and file export. On-device analysis uses a new stdlib-only Gemini REST engine because the Deep Agents stack is not installable on Chaquopy.

**Tech Stack:** Python 3.11, Flask, requests, Chaquopy 16.0.0, AGP 8.5.2, Gradle 8.7, Java 17, Android minSdk 24 / target 34.

**Spec:** approved brainstorming design, session `b87d66d6` (2026-12-22, "미니앱 안드로이드 단독 APK 설계안"). Deviation recorded in `docs/android.md`.

## Global Constraints

- Android runtime requirements must be pure Python or have a pure-Python fallback: `flask`, `requests`, `pyyaml`, `youtube-transcript-api`. No `pydantic`, `langchain*`, `langgraph`, `deepagents` on device.
- Desktop behaviour unchanged: Deep Agents stays the default engine whenever `deepagents` is importable and `CCA_MATERIAL_ENGINE` is unset.
- Every engine must pass `validate_brief` (full chunk coverage, criteria match, quote location) before a brief is stored.
- Traces never contain API keys or provider exception text. REST engine sends the key in the `x-goog-api-key` header, never in a URL.
- Trace `engine` names the real engine: `deepagents` or `gemini-rest`; the UI label follows it.
- Local server binds `127.0.0.1` only; `/api/*` requires `X-App-Token` (per-launch `secrets.token_urlsafe(32)`); `CCA_ALLOW_ENV_KEY=0`.
- Preferred port `47815` (stable WebView origin → localStorage keys survive restarts); ephemeral fallback when busy.
- Seeded files the user changed are never overwritten.
- No commit/push from the implementer in this session (human handles git/CI).

## Review Focus

1. Gemini rejects `responseJsonSchema` (HTTP 400) → engine retries once in plain JSON mode, still validated. Test: `test_rest_engine_retries_without_schema_on_400`.
2. Provider returns non-JSON / truncated JSON → `MaterialAnalysisError` with no key or body text in message/trace. Test: `test_rest_engine_bad_json_is_safe_error`.
3. App relaunch with port 47815 taken (zombie process) → server still starts on another port. Test: `test_start_falls_back_when_preferred_port_busy`.
4. App upgrade after the user edited `config/persona.yaml` → edit preserved; untouched seeded files updated. Test: `test_reseed_preserves_user_edits_and_updates_untouched`.
5. Publish on device with no PAT → clear "enter PAT" error, not a git traceback. Test: `test_local_git_publish_without_git_binary_explains_pat`.

---

### Task 1: Stdlib brief schema + lazy pydantic

**Files:**
- Create: `src/agent/brief_schema.py`
- Modify: `src/agent/materials.py` (pydantic import optional; `validate_brief` uses pydantic when present else `check_brief`)
- Modify: `src/agent/__init__.py` (PEP 562 lazy exports so importing `src.agent.materials` does not import pydantic)
- Test: `tests/test_brief_schema.py`

**Interfaces:**
- Produces: `BRIEF_JSON_SCHEMA: dict`; `class BriefSchemaError(ValueError)`; `check_brief(raw) -> dict` (returns a new dict with defaults `suggestions=[] criteria=[] duplicate_of=[] limitations=[]`, material `caveat=""`); in materials: `validate_brief(raw, source, context, *, strict_stdlib=False)`.

- [ ] Write failing tests: valid fixture passes and gets defaults; each of wrong literal `kind`, empty `summary`, `materials=[]`, 9 materials, title >100 chars, `chunk_id="1"` string, missing `recommendation` raises `BriefSchemaError`; parity: for the same samples pydantic `MaterialBrief.model_validate` accepts/rejects identically (skip if pydantic missing); `validate_brief(..., strict_stdlib=True)` gives same output as default on fixture; `BRIEF_JSON_SCHEMA["required"]` equals `check_brief` required keys.
- [ ] Implement; run `pytest tests/test_brief_schema.py tests/test_material_reader.py -q` → PASS.

### Task 2: Gemini REST material engine

**Files:**
- Create: `src/agent/materials_rest.py`
- Test: `tests/test_materials_rest.py`

**Interfaces:**
- Consumes: `source_chunks`, `validate_brief`, `MaterialAnalysisError`, `VERSION`, `SYSTEM_PROMPT` rules (rewritten for inline input) from `src.agent.materials`; `BRIEF_JSON_SCHEMA`.
- Produces: `analyze_material_rest(source, context, api_key, *, post=None, progress=None, cancelled=None) -> (brief, trace)`; `post(url, headers, json, timeout) -> obj with .status_code, .json()`; default `post` = `requests.post`. Models: `CCA_MATERIAL_MODEL` (default `gemini-3.1-flash-lite`) then `gemini-3-flash-preview` on 429/5xx/timeout. Overall budget 240 s.

- [ ] Failing tests with a fake `post`: success → `trace.engine=="gemini-rest"`, `chunks_read==all`, `read_chars==len(source)`, tool receipts `inline_editorial_context`+`inline_source_chunks`, request body contains every chunk text and key only in headers; 400 with schema → second call has no `responseJsonSchema` and succeeds; 429 on model 1 → model 2 used; bad JSON → `MaterialAnalysisError`, key absent from `str(exc)` and `json.dumps(exc.trace)`; `cancelled()` True → "취소"; brief failing `validate_brief` (missing chunk note) → error.
- [ ] Implement; run `pytest tests/test_materials_rest.py -q` → PASS.

### Task 3: Engine selection, honest UI label, git-less publish

**Files:**
- Modify: `mini_app/app.py` (`material_engine()`, `analyze_material_bundle` dispatch, `publish_to_local_git` git check, `CCA_INDEX_HTML` override)
- Modify: `mini_app/material_routes.py:89` (initial trace engine from `h.material_engine()`)
- Modify: `mini_app/index.html` (engine label; `X-App-Token` from `window.CCAAndroid.appToken()`; export via `CCAAndroid.saveText`)
- Test: `tests/test_android_engine.py`

**Interfaces:**
- Produces: `material_engine() -> Literal["deepagents","gemini-rest"]` (env `CCA_MATERIAL_ENGINE` in `{"deepagents","rest","gemini-rest"}` wins, else `deepagents` if `importlib.util.find_spec("deepagents")` else `gemini-rest`).

- [ ] Failing tests: env `rest` → bundle calls `analyze_material_rest`; env `deepagents` → calls Deep Agents; `find_spec` None → `gemini-rest`; full route `/api/materials/analyze` with REST engine + fake post completes and stored trace engine is `gemini-rest`; `publish_to_local_git` with `shutil.which("git")` None raises message containing `PAT`; `CCA_INDEX_HTML` served at `/`; index.html contains `CCAAndroid.appToken` and `trace.engine`.
- [ ] Implement; run full `pytest -q` → PASS.

### Task 4: Android entry module

**Files:**
- Create: `mini_app/android_entry.py`
- Test: `tests/test_android_entry.py`

**Interfaces:**
- Produces: `seed_repo(repo_root: str, files: Mapping[str, bytes]) -> dict` (writes missing/untouched files, records `.seed_hashes.json`); `load_seed() -> dict[str, bytes]` (reads `cca_seed/MANIFEST.txt` via `pkgutil.get_data`); `start(files_dir: str, preferred_port: int = 47815, seed: Mapping|None = None) -> str` JSON `{"port","token","repo_root"}`, idempotent per process.

- [ ] Failing tests: first seed writes all; reseed with changed seed keeps user-edited file, updates untouched one; path traversal key `../x` rejected; `start` sets `COLUMNIST_AGENT_ROOT`, `DATA_DIR`, `CCA_APP_TOKEN`, `CCA_ALLOW_ENV_KEY=0`, `CCA_MATERIAL_ENGINE=rest`, `CCA_INDEX_HTML`; real HTTP: `/api/load` without token 401, with token 200, `/` 200 HTML; second `start` returns same port/token; busy preferred port → different port.
- [ ] Implement; run `pytest tests/test_android_entry.py -q` → PASS.

### Task 5: Android Gradle project + CI

**Files:**
- Create: `android/settings.gradle.kts`, `android/build.gradle.kts`, `android/gradle.properties`, `android/app/build.gradle.kts`, `android/app/requirements-android.txt`, `android/app/src/main/AndroidManifest.xml`, `android/app/src/main/res/xml/network_security_config.xml`, `android/app/src/main/res/xml/file_paths.xml`, `android/app/src/main/res/values/strings.xml`, `android/app/src/main/java/com/daegu/curator/MainActivity.java`, `android/app/src/main/java/com/daegu/curator/Bridge.java`
- Create: `.github/workflows/android.yml`
- Create: `docs/android.md`; Modify: `mini_app/README.md`

- [ ] Gradle `syncPythonSources` copies `src/**/*.py`, `mini_app/*.py` and seed (`config/**`, `data/*.jsonl`, `data/README.md`, `docs/posts/**`, `mini_app/index.html`) into `build/generated/cca-python` with `cca_seed/__init__.py` + `MANIFEST.txt`; `preBuild` depends on it.
- [ ] CI: pytest → Chaquopy wheel probe (continue-on-error) → `gradle assembleDebug` → emulator (API 30 x86_64) install, launch, `adb logcat` grep `CCA_READY port=` and `curl` via `adb forward` `/api/load` = 401 without token → upload APK + logs.
- [ ] Verify: CI run green; L3 phone screenshot.
