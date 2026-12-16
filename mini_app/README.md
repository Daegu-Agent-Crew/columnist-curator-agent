# 전속 칼럼니스트 데스크 (단독 실행 미니앱 소스)

Pickle 미니앱 `전속 칼럼니스트 데스크` 로 배포되는 페이지와 백엔드의 사본입니다.
에이전트 저장소와 같은 규칙(문장 유사도·루브릭·모델 체인)을 쓰므로, 저장소를 고치면 여기도 함께 고칩니다.

```bash
python mini_app/app.py            # http://127.0.0.1:5055 (Flask)
```

- 시드: 첫 실행 때 이 저장소의 `config/`·`data/` 를 읽어 SQLite 에 적재합니다.
  (다른 위치의 저장소를 쓰려면 `COLUMNIST_AGENT_ROOT=/path/to/repo`)
- 데이터: `DATA_DIR`(기본 `mini_app/data/`) 의 `state.db`. 미니앱 런타임에서는 플랫폼이 정한
  데이터 디렉터리가 들어옵니다.
- Gemini 키: 요청 본문 `gemini_key` 또는 `X-Gemini-Key` 헤더(브라우저 저장), 없으면 `GOOGLE_API_KEY`.
  서버 디스크나 응답에 키를 저장·노출하지 않습니다.
- `/api/load`·`/api/analyze`·`/api/draft`·`/api/presets`·`/api/rubric`·`/api/decide`.
  화면은 `선별함 · 초안함 · 새 글감(URL 한 줄) · 프리셋(평가 루브릭 셋팅)` 네 구역입니다.
