# 실행 기록

`runs/<run_id>.jsonl` 한 줄이 판정 한 건이다. 필드: `ts, run_id, event_id, scenario, verdict, gate, reason, source_hash, pack_id, pack_path, model, tools_used, near_miss`.

제출 요건인 "실행 기록 5건 이상"은 실제 키로 아래를 돌려 채운다.

```bash
python -m src.cli replay --scenario all          # S1~S5 한 번에 (기본값: state 초기화)
```

키 없이 돈 연습 기록은 `runs/offline_sample/`에 예시로 두었다. 제출용 기록(`runs/*.jsonl`)은 실제 키로 돌려 채운다.
