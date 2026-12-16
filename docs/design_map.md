# 설계 → 코드 대응

| 설계(상세 설계서) | 코드 |
|---|---|
| Phase 1 코드 하드 게이트 | `src/gates/pre_filter.py` (중복 ID/해시 → 거절 각도 → 실증 → 클리셰/금지) |
| 한국어 Anti-Slop 린터 | `src/gates/linter.py` (금지 구문, 대비 구문, 과장 형용사, 클리셰, 연도·수치·기관 패턴) |
| Phase 2 Read Tools | `src/tools/workspace_tools.py` (`read_article_raw`, `read_published_ledger`, `read_rejected_angles`, `read_persona_and_constitution`) |
| Deep Agents 판단 루프 | `src/agent/graph.py` — `create_deep_agent(model, tools, system_prompt, response_format=AgentOutput)` |
| Claim Ledger / 반론 커버리지 | `src/agent/schemas.py` (`Claim`, `CounterArgument.coverage`) |
| Phase 3 재료 팩 | `src/pack.py` (`outputs/ready/<date>-<event_id>.md|.json`) |
| Phase 4 승인·거절·롤백 | `src/approval.py` + `src/store.py` (append-only `history.jsonl`, 파생 상태) |
| S4 정정 무효화 | `src/pipeline.py::_invalidate_previous` (source_hash 불일치 → INVALIDATED + diff) |
| Phase 5 추적·대시보드 | `src/pipeline.py` run 로그, `src/cli.py` 상태 배지 |
| 쉬운 층(프리셋) | `config/presets/*.yaml`, `src/config.py::load_effective` |
| 입맛 층(1줄 오버라이드) | `config/persona.yaml`, `src/config.py::set_persona_field` |
| 한 줄 프리셋 생성/수정 | `src/preset_wizard.py` (충분하면 즉시, 부족할 때만 질문) |
