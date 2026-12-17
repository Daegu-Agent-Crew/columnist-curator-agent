# 전속 칼럼니스트 데스크 (단독 실행 미니앱 소스)

Pickle 미니앱 `전속 칼럼니스트 데스크`(id `9ef0b9ac-b52a-45ab-9e7b-9742efd20412`)로 배포되는
페이지와 백엔드의 **바이트 단위 사본**입니다. 이 폴더와 배포본은 항상 같은 내용이어야 합니다.

```bash
python mini_app/app.py            # http://127.0.0.1:5055 (Flask)
```

- 시드: 첫 실행 때 이 저장소의 `config/`·`data/` 를 읽어 SQLite 에 적재합니다.
  (다른 위치의 저장소를 쓰려면 `COLUMNIST_AGENT_ROOT=/path/to/repo`)
- 데이터: `DATA_DIR`(기본 `mini_app/data/`) 의 `state.db`. 미니앱 런타임에서는 플랫폼이 정한
  데이터 디렉터리가 들어옵니다.
- Gemini 키: 요청 본문 `gemini_key` 또는 `X-Gemini-Key` 헤더(브라우저 저장), 없으면 `GOOGLE_API_KEY`.
  서버 디스크나 응답에 키를 저장·노출하지 않습니다.
- 공개 배포 시 권장 환경변수:
  - `CCA_ALLOW_ENV_KEY=0` — 서버 `GOOGLE_API_KEY` 폴백을 끈다(사용자가 자기 키를 넣어야만 Gemini 호출).
  - `CCA_APP_TOKEN=<값>` — `/api/*` 요청에 같은 값의 `X-App-Token` 헤더를 요구한다.
  - `/api/keycheck` 는 설정 상태만 돌려주고 외부 명령은 실행하지 않습니다.
- 라우트: `/api/load`·`/api/analyze`·`/api/draft`·`/api/draft/revise`·`/api/draft/publish`·`/api/presets`·`/api/rubric`·`/api/sources`·`/api/decide`.
- 새 클론 첫 화면: `outputs/ready/`·`state/` 는 git 제외라, 처음 띄우면 채택 글감·초안이 0건이다.
  그래서 저장소에 커밋된 `mini_app/seed_demo.json` 을 **빈 자리에만** 채운다(실제 자산이 있으면 그대로 둔다).
  항목·이력·초안은 `data/`·`outputs/ready/` 의 기존 자료를 옮겼고, 초안 2건과 `EV-DEMO-4001` 은 화면 시연용 예시다.
- `GitHub Pages에 발행`: 초안을 `docs/posts/<날짜>-<slug>.md`·`.html` 로 만들고 `index.json`·`index.html` 을 갱신한다.
  PAT(`X-GitHub-Pat` 헤더 또는 `GITHUB_PAT` 환경변수)가 있으면 Contents API 로, 없으면 로컬 저장소 `git push` 로 올린다.
- `설정 → 글감 출처`: `config/sources.yaml` 을 그대로 읽고 고친다(켜기/끄기, `[지금 가져오기]`).
  화면은 `글감 목록 · 글감 상세 · 초안 · 설정` 네 구역입니다. 목록에서 글감을 누르면 상세 화면이 열리고,
  상세에서 `어떤 방향으로 쓸까요?` 의 라디오로 방향을 고른 뒤 `이 방향 채택` 으로 저장합니다(초안 작성은
  다음 단계). 목록 상단에는 `＋ URL로 글감 추가` 와 `상태 필터`(전체·아직 안 봄·글쓰기 자료 준비·채택·
  이미 쓴 이야기·근거 부족·기준 미달·앞으로 뺀 방향·보류·앞으로 빼기·원문 바뀜)가,
  `설정` 안에는 Gemini 키와 `평가 기준표`(자료 고르기 / 초안 쓰기 두 트랙)·`이미 쓴 글 목록`이 있습니다.
  원문이 바뀐(INVALIDATED, `원문 바뀜`) 글감은 상세 맨 위에 접지 않는 `원문이 바뀌었습니다` 경고와
  변경 내역을 고정 표시합니다.

화면 문구는 쉬운말로 통일했습니다 — `원문 대조`(구 `주장 원장`), `반론 반영`(구 `반론 커버리지`),
`평가 기준표`(구 `평가 루브릭`), `이미 쓴 글 목록`(구 `기발행 원장`), `방향`(구 `각도`). 판정 이름은
`글쓰기 자료 준비`(ADOPT) · `이미 쓴 이야기`(SILENT_DUPLICATE) · `근거 부족·기준 미달`(SILENT_CONSTITUTION) ·
`앞으로 뺀 방향`(SILENT_REJECTED) · `원문 바뀜 · 다시 확인`(INVALIDATED) 다섯 가지입니다.
`api/analyze`·`api/decide` 의 JSON 키와 값, `src/` 의 판정 키는 그대로이므로 화면 문구만 바뀌었습니다.

## 두 이슈의 구현 지점

- **평가 기준표 두 트랙** — `rubric_state` 의 `select`(자료 고르기) / `write`(초안 쓰기·채점) 목록, `memo`(전체 추가 지침),
  항목별 `overrides`. `/api/rubric` 의 `toggle_use`(트랙별 토글)·`memo`·`override`·`save` 로 저장하고,
  `api/analyze` 는 `select`, `api/draft`·`api/draft/revise` 와 채점은 `write` 블록만 씁니다.
  구버전 상태(`checked` 하나)는 읽을 때 `select = write` 로 이관됩니다.
- **초안함 대화형 수정** — SQLite `draft_revisions`(`seq`·`rev_id`·`draft_id`·`kind`(`draft`/`instruction`/
  `response`)·`content`·`comment`·`model_used`·`score_json`·`created_at`)와 `POST /api/draft/revise`.
  기존 초안은 `migrate_draft_revisions` 가 `kind=draft` 1번 버전으로 옮깁니다.
- **무자막 YouTube** — `_fetch_youtube` 가 자막 추출에 실패하면 Gemini 키가 있을 때
  `file_data.file_uri` 를 **8.5초 타임아웃으로 1회** 시도(`gemini_video_transcript`)하고,
  비공개·연령 제한·시간 초과로 실패할 때만 본문 붙여넣기 / 채팅 전달 안내로 폴백합니다.

## 배포 절차 (배포본과 사본이 갈라지지 않게)

1. 이 폴더나 `/workspace/mini-apps/columnist-curator/` **한쪽만** 고친 뒤 바로 다른 쪽으로 복사한다.
   ```bash
   cp /workspace/mini-apps/columnist-curator/app.py mini_app/app.py
   cp /workspace/mini-apps/columnist-curator/index.html mini_app/index.html
   cmp /workspace/mini-apps/columnist-curator/app.py mini_app/app.py   # byte-identical 확인
   ```
2. 문법 확인: `python -c "import ast;ast.parse(open('mini_app/app.py').read())"`,
   페이지 스크립트는 `esprima` 로 확인한다.
3. Pickle 미니앱 갱신: `mini-app update 9ef0b9ac-b52a-45ab-9e7b-9742efd20412 --file <index.html> --seen <marker>`
   (같은 폴더의 `app.py` 가 함께 올라간다). 갱신 뒤 `mini-app call <id> GET api/load` 로 응답을 확인한다.
4. 두 파일이 같은지 다시 확인(`cmp`)하고, 같으면 커밋한다. 테스트 데이터를 넣었다면
   `.mini-apps/<id>/state.db` 를 백업본으로 되돌린다.
