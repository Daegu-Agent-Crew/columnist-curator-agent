# Gemini 모델 실측 기록 (2026-12-17)

`columnist-curator-agent`(CLI 라이브 모드)와 단독 실행 미니앱 `전속 칼럼니스트 데스크`의
기본 모델·폴백 체인을 정하기 위해 실제 `generativelanguage.googleapis.com` 에
`generateContent` 를 호출해 측정했다. 테스트 키는 코드에 넣지 않았고(환경변수/볼트),
아래 표는 그때의 관측값이다. 모델 가용성·속도는 시점과 부하에 따라 달라진다.

## 1. 가용 모델 목록 (v1beta, `supportedGenerationMethods=generateContent`)

52개가 노출됐다. 그중 이 작업(한국어 칼럼 선별·초안)에 쓸 수 있는 Flash/Pro 계열만 옮긴다.

| 모델 | 관측 |
|---|---|
| `gemini-flash-latest` | **별칭이 `gemini-3.8-flash` 로 바뀜**. 무료 티어 일일 20건 소진 시 429(재시도 9시간) |
| `gemini-3.8-flash` | 429 (위와 같은 쿼터) |
| `gemini-3.7-flash` | 429 — 3.8 과 같은 쿼터 버킷 |
| `gemini-3.6-flash` | 25초 타임아웃 / 503 |
| `gemini-3.5-flash` | 503 / 25초 타임아웃 |
| `gemini-3.5-flash-lite` | 200, 2.0초 (1회 503) |
| `gemini-flash-lite-latest` | 200, 2.0~8.5초 |
| `gemini-3.1-flash-lite` | 200, 1.0~7.0초 — 모든 회차 성공 |
| `gemini-3-flash-preview` | 200, 2.1~8.0초 — 문장 품질 가장 좋음 |
| `gemini-2.5-flash` | 404 — "신규 사용자에게 제공 종료, 3.5-flash-lite 로 옮기라" |
| `gemini-2.5-flash-lite` | 200 (레거시) |
| `gemini-pro-latest`, `gemini-3.1-pro-preview` | 429 — 무료 티어 한도 0 |
| `gemini-3.8-flash-lite`, `gemini-4-*` | 404 (v1beta `generateContent` 미노출) |

## 2. 작업 부하별 실측 (한국어)

- **선별 JSON**: 실제 이벤트 본문(3.5KB) + 헌법 + 루브릭 블록(약 7KB 프롬프트) → 팩트·주장·각도 3·질문 3 JSON
- **초안**: 재료 팩 + 루브릭 앵커(약 4KB 프롬프트) → 900~1300자 한국어 칼럼

| 모델 | 선별 JSON | 초안 | JSON 스키마 충실도 | 메모 |
|---|---|---|---|---|
| `gemini-3.1-flash-lite` | 2.96초 / 3.37초 | 3.18초 / 7.78초 | 7키·각도3·질문3·verified 모두 충족 | 가장 고른 성공률, 1순위 |
| `gemini-3-flash-preview` | 4.81초 | 5.96초 | 동일 | 문장 품질 최고, 초안이 길게 나옴(1,300자) |
| `gemini-flash-lite-latest` | 7.64초 | 8.47초 | 동일 | 짧은 프롬프트는 2초대, 긴 프롬프트는 느림 |
| `gemini-flash-latest`(=3.8-flash) | 429 | 429 | 측정 불가 | 무료 티어 일일 20건 소진 |

측정 환경: 같은 프롬프트를 모델별 2~4회 반복. 같은 모델도 3~8초로 흔들려(서버 부하)
"평균"보다 "그때 10초 예산 안에 들어왔는가"를 기준으로 순서를 정했다.

## 3. 부수 발견

- **flash-lite 계열은 `thinkingConfig.thinkingBudget: 0` 을 보내면 400** (`INVALID_ARGUMENT`).
  반면 `3.1-flash-lite`·`3-flash-preview` 는 0 을 받는다. 모델별로 설정을 달리 보내야 한다.
- 429 응답 본문에 `limit: 20, model: gemini-3.8-flash` 처럼 **어느 모델 쿼터인지** 적혀 온다.
  별칭(`-latest`)이 실제 모델로 풀린 뒤의 이름이 찍히므로, 별칭만 보고 판단하면 틀린다.
- 무료 티어 한도는 모델마다 따로 매겨진다(3.8-flash 20건/일, pro 0건/일).

## 4. 적용 결과

- CLI(`src/agent/provider.py`): `GOOGLE_MODEL_CHAIN` =
  `gemini-flash-lite-latest → 3.1-flash-lite → 3-flash-preview → flash-latest`,
  `ChainChatModel` 이 429/503/타임아웃에서 다음 모델로 넘긴다.
  `CCA_MODEL` 로 하나만, `CCA_MODEL_CHAIN` 으로 목록을 바꿀 수 있다.
- 미니앱(`app.py` `GEMINI_CHAIN`): 10초 예산 때문에
  `3.1-flash-lite(7.0초) → 3-flash-preview(6.0) → flash-lite-latest(5.0) → flash-latest(4.0)`.
  첫 모델이 429 로 즉시 실패하면 다음 모델이 남은 시간을 쓴다.
- 선별 프롬프트는 본문 3.5KB·`max_tokens 2048` 로 줄여 10초 안에 들어오게 했다.
