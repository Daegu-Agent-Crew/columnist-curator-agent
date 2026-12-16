# 재현용 데이터 명세

이 폴더의 세 파일이 5대 시나리오의 입력입니다. 모두 로컬 JSONL이라 네트워크 없이 재현됩니다.

## 파일

| 파일 | 쓰임 |
|---|---|
| `published_ledger.jsonl` | 기발행 칼럼·선문답 원장. 중복 판정의 기준 |
| `events_sample.jsonl` | S1~S4 입력 이벤트 |
| `events_reject_followup.jsonl` | S5 거절 후 재유입 검증 입력 |

## 이벤트 필드

```json
{
  "event_id": "EV-1001",
  "scenario": "S1",
  "type": "article | correction",
  "title": "...",
  "source": "METR",
  "source_url": "https://...",
  "published_at": "2025-07-10",
  "body": "원문 요약 본문",
  "tags": ["agent_productivity", "developer_tools"],
  "claims": [{"text": "주장", "evidence_refs": [0]}],
  "facts": [{"person": "", "event_name": "", "period": "", "figure": "", "quote": "", "source_url": ""}],
  "counterargument": {"text": "", "coverage": "engaged | dodged | missing"},
  "corrects": "EV-1001",
  "changes": ["변경 전 → 변경 후"],
  "synthetic": false
}
```

`evidence_refs`는 주장이 기대는 팩트 인덱스입니다. 라이브 LLM은 원문을 읽고 스스로 판정하지만,
오프라인 기준 모델(rule-based reference model)은 같은 판단을 결정론적으로 재현하기 위해 이 표기를 사용합니다.

`synthetic: true`는 실제 사건이 아니라 재현용으로 만든 예시입니다(현재 S3, EV-9001).
