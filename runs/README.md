# 실행 기록

`runs/<run_id>.jsonl` 한 줄이 판정 한 건이다. 필드: `ts, run_id, event_id, scenario, verdict, gate, reason, source_hash, pack_id, pack_path, model, tools_used, near_miss`.

제출 요건인 "실행 기록 5건 이상"은 실제 키로 아래를 돌려 채운다.

```bash
python -m src.cli replay --scenario all          # S1~S5 한 번에 (기본값: state 초기화)
```

키 없이 돈 연습 기록은 `runs/offline_sample/`에 예시로 두었다. 제출용 기록(`runs/*.jsonl`)은 실제 키로 돌려 채운다.

## 라이브 실행 기록 — `20261216-live.jsonl`

2026-12-16, Gemini API 키로 실제 모델을 붙여 S1~S5를 돌린 기록이다. 판정 7건.

| 시나리오 | 이벤트 | 판정 | 게이트 | 읽기 도구 4종 | 모델 |
| --- | --- | --- | --- | --- | --- |
| S1 | EV-1001 | ADOPT | phase2 | 전부 호출 | `google_genai:gemini-flash-latest` |
| S2 | EV-1002 | SILENT_DUPLICATE (PUB-001 중복) | phase2 | 전부 호출 | `google_genai:gemini-3.5-flash` |
| S3 | EV-1003 | SILENT_CONSTITUTION (실증 없음) | phase1 | 해당 없음(모델 호출 전 차단) | `google_genai:gemini-3.5-flash` |
| S4 | EV-1001-C1 | INVALIDATED (정정 4건) | phase2 | 전부 호출 | `google_genai:gemini-3.5-flash` |
| S5 | EV-2001 | ADOPT → 단건 거절 1/2 | phase2 | 전부 호출 | `google_genai:gemini-3.5-flash` |
| S5 | EV-2002 | ADOPT → 단건 거절 2/2 (전역 승격) | phase2 | 전부 호출 | `google_genai:gemini-3.5-flash` |
| S5 | EV-2003 | SILENT_REJECTED (near_miss, 재유입) | phase1 | 해당 없음(모델 호출 전 차단) | `google_genai:gemini-3.5-flash` |

- S5 마지막에 `undo`로 전역 승격을 취소했고(seq 4 reject 취소), 같은 기사를 코드 게이트로 다시 판정하니 `PROCEED`로 돌아왔다.
- S5d 개인화: `config/persona.yaml` 의 `audience` 한 줄만 "현업 개발자·기획자" → "AI 자동화로 부업하는 비전공 실무자"로 바꾸고 같은 입력을 다시 돌리면 각도 3개·질문 3개 문장이 그 독자층 기준으로 바뀐다.
- 모델이 두 개인 이유: 무료 티어는 모델당 일일 요청 한도가 있어 `gemini-flash-latest`(gemini-3.8-flash)가 S1 실행 뒤 소진됐다. 나머지 시나리오는 `--model google_genai:gemini-3.5-flash`로 이어 돌렸다. 모델만 다를 뿐 그래프·도구·스키마는 동일하다.
- 샌드박스 명령 시간 제한 때문에 `--scenario all` 한 번 대신 `s1 → s2 → s3 → s4 → s5`를 `--keep-state --run-id 20261216-live`로 이어 돌려 같은 파일에 쌓았다. state 흐름은 `--scenario all`과 같다.
