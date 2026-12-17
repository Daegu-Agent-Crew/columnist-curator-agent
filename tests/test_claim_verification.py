"""이슈 #7 ② — verified 주장 원문 대조 게이트 테스트."""

from __future__ import annotations

from src.agent.reference_reasoner import decide
from src.agent.schemas import AgentOutput, ClaimStatus, Decision
from src.config import load_effective
from src import pipeline
from src.pipeline import claim_supported_by_source, process_event, validate_pack
from src.tools.workspace_tools import Workspace


def _source(project, event_id: str) -> str:
    article = Workspace(project).article(event_id)
    assert article is not None
    return f"{article.get('title', '')}\n{article.get('body', '')}"


def test_claim_supported_matching_number(project):
    source = _source(project, "EV-1001")
    ok, why = claim_supported_by_source("AI 도구를 허용하면 숙련 개발자의 작업 시간이 19% 늘었다", source)
    assert ok is True
    assert "수치" in why


def test_claim_supported_rejects_fake_verified_number(project):
    source = _source(project, "EV-1001")
    ok, why = claim_supported_by_source("AI 도구를 허용하면 작업 시간이 99% 늘었다", source)
    assert ok is False
    assert "99%" in why or "불일치" in why


def test_claim_supported_allows_aggregate_number_with_source_numbers(project):
    # '88명'은 34명+54명 합계라 원문에 직접 없지만 39%·38%가 원문에 있어야 통과한다
    source = _source(project, "EV-1001")
    ok, _why = claim_supported_by_source("전문가 88명은 39%·38% 단축을 예측했다", source)
    assert ok is True


def test_claim_supported_token_only_claims(project):
    source = _source(project, "EV-1001-C1")
    ok, _why = claim_supported_by_source("표본 선택 편향으로 효과 크기를 신뢰할 수 없다", source)
    assert ok is True

    fake_ok, fake_why = claim_supported_by_source("화성 기지에서 원자로 사고가 났다", source)
    assert fake_ok is False
    assert "불일치" in fake_why


def test_validate_pack_flags_fake_verified_claim(project):
    cfg = load_effective(project)
    article = Workspace(project).article("EV-1001")
    output = decide(article, [], {}, cfg, "sha256:test")
    pack = output.pack
    assert pack is not None
    assert validate_pack(pack, cfg, article) == []

    pack.claims[0].text = "AI 도구를 허용하면 작업 시간이 99% 늘었다"
    # pydantic 모델을 복사해 원래 결정론 팩은 건드리지 않는다
    problems = validate_pack(pack, cfg, article)
    assert any("원문 대조 실패" in p for p in problems), problems
    assert any("99%" in p for p in problems), problems


def test_validate_pack_without_source_keeps_backward_compatibility(project):
    cfg = load_effective(project)
    article = Workspace(project).article("EV-1001")
    pack = decide(article, [], {}, cfg, "sha256:test").pack
    assert pack is not None
    pack.claims[0].text = "AI 도구를 허용하면 작업 시간이 99% 늘었다"
    assert validate_pack(pack, cfg) == []


def test_pipeline_rejects_pack_with_fake_verified_claim(project, event, make_ctx, monkeypatch):
    cfg = load_effective(project)
    article = event("EV-1001")
    fake_pack = decide(article, [], {}, cfg, "sha256:test").pack
    assert fake_pack is not None
    fake_pack.claims[0].text = "AI 도구를 허용하면 작업 시간이 99% 늘었다"
    fake_pack.claims[0].status = ClaimStatus.verified
    output = AgentOutput(decision=Decision.ADOPT, reason="가짜 검증 주장", pack=fake_pack)

    def fake_decide(_event, _ws, _provider, _cfg, _rubric=None):
        return output, ["read_article_raw"], []

    monkeypatch.setattr(pipeline, "decide_event", fake_decide)
    ctx = make_ctx()
    res = process_event(article, ctx)

    assert res.verdict == "SILENT_CONSTITUTION"
    assert res.gate == "phase3"
    assert res.pack is None
    assert "원문 대조 실패" in res.reason
    assert not list((project / "outputs" / "ready").glob("*ev-1001*"))
