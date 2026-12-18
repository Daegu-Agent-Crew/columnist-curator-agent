"""Real Deep Agents graph with a deterministic test model (no provider calls)."""
import json
from typing import Any

import pytest
from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import AIMessage, ToolMessage
from langchain_core.outputs import ChatGeneration, ChatResult
from pydantic import Field

from src.agent.materials import analyze_material, source_chunks, validate_brief, MaterialAnalysisError


def context():
    return {"title": "테스트 자료", "audience": "초보 작가", "selection_criteria_ids": ["ep_1"],
            "allowed_angles": ["core_claim"], "published_ledger": []}


def brief(source, ctx=None):
    ctx = ctx or context()
    chunks = source_chunks(source)
    return {"title": "용어를 질문하며 작업 방향을 찾은 제작자의 경험", "source_kind": "인터뷰·경험담", "summary": "출연자는 용어를 물어보라고 조언했다.",
            "part_notes": [{"chunk_id": p["chunk_id"], "summary": p["text"][-80:]} for p in chunks],
            "materials": [{"title": "용어 질문", "kind": "발언", "content": "출연자는 용어를 물었다.",
                           "source_quote": chunks[-1]["text"][-50:], "chunk_id": len(chunks)-1}],
            "suggestions": [{"title": "질문부터 시작하기", "gist": ctx.get("audience", "독자") + "에게 제안하는 글",
                             "angle_key": "core_claim", "material_indices": [0], "next_step": "내 경험을 추가한다"}],
            "criteria": [{"criterion_id": i, "result": "pass", "reason": "구체적인 경험"} for i in ctx["selection_criteria_ids"]],
            "recommendation": "recommend", "reason": "독자에게 도움이 되는 경험담"}


class ReaderModel(BaseChatModel):
    output: dict = Field(default_factory=dict)
    skip_reads: bool = False
    tool_names: list[str] = Field(default_factory=list)

    @property
    def _llm_type(self):
        return "deterministic-material-test"

    def bind_tools(self, tools, **kwargs):
        self.tool_names = [getattr(t, "name", "") or t.get("name", "") for t in tools]
        return self

    def _generate(self, messages, stop=None, run_manager=None, **kwargs):
        read = {m.name for m in messages if isinstance(m, ToolMessage)}
        if not self.skip_reads and "read_editorial_context" not in read:
            name, args = "read_editorial_context", {}
        elif not self.skip_reads and "read_source_chunks" not in read:
            name, args = "read_source_chunks", {"chunk_ids": [n["chunk_id"] for n in self.output["part_notes"]]}
        else:
            name, args = "MaterialBrief", self.output
        return ChatResult(generations=[ChatGeneration(message=AIMessage(content="", tool_calls=[
            {"name": name, "args": args, "id": "call-"+name, "type": "tool_call"}]))])


def test_full_source_last_chunk_and_trace():
    source = "중간 자료입니다. " * 1000 + "마지막에 출연자가 용어를 먼저 물어보라고 조언했습니다."
    ctx = context()
    result, trace = analyze_material(source, ctx, model=ReaderModel(output=brief(source)))
    assert result["materials"][0]["source_check"]["status"] == "quote_found"
    assert result["materials"][0]["source_check"]["start"] > 8000
    assert trace["read_chars"] == len(source)
    assert trace["chunks_read"] == list(range(len(source_chunks(source))))
    assert {c["tool"] for c in trace["tool_calls"]} == {"read_source_chunks", "read_editorial_context"}


def test_cannot_claim_analysis_without_tool_reads():
    source = "실제 자료를 읽는지 확인하는 테스트입니다."
    with pytest.raises(MaterialAnalysisError, match="조회가 완료되지"):
        analyze_material(source, context(), model=ReaderModel(output=brief(source), skip_reads=True))


def test_missing_quote_is_warning_not_selection():
    source = "실제 원문에는 없는 인용을 검사합니다."
    raw = brief(source)
    raw["materials"][0]["source_quote"] = "이 문장은 원문에 존재하지 않습니다."
    result = validate_brief(raw, source, context())
    assert result["recommendation"] == "recommend"
    assert result["source_review_count"] == 1


def test_disabled_criterion_cannot_reappear():
    source = "원문 전체가 들어있는 테스트 문장입니다."
    raw = brief(source)
    raw["criteria"].append({"criterion_id": "disabled", "result": "needs_work", "reason": "비활성 항목"})
    with pytest.raises(MaterialAnalysisError, match="평가 항목"):
        validate_brief(raw, source, context())


def test_invalid_material_reference_rejected():
    source = "원문 전체가 들어있는 테스트 문장입니다."
    raw = brief(source)
    raw["suggestions"][0]["material_indices"] = [9]
    with pytest.raises(MaterialAnalysisError, match="근거 연결"):
        validate_brief(raw, source, context())


def test_missing_last_part_is_not_complete():
    source = "앞부분 자료 " * 1000 + "마지막 자료"
    raw = brief(source)
    raw["part_notes"].pop()
    with pytest.raises(MaterialAnalysisError, match="모든 원문 구간"):
        validate_brief(raw, source, context())


def test_size_limit_never_silently_truncates():
    with pytest.raises(MaterialAnalysisError, match="잘라 분석하지"):
        source_chunks("가" * 120001)


def test_quote_is_located_even_if_model_misnumbers_chunk():
    source = "첫 번째 구간의 실제 발언입니다. " + "나" * 7000
    raw = brief(source)
    raw["materials"][0].update(source_quote="첫 번째 구간의 실제 발언입니다.", chunk_id=1)
    result = validate_brief(raw, source, context())
    assert result["materials"][0]["source_check"]["status"] == "quote_found"
    assert result["materials"][0]["chunk_id"] == 0


def test_material_numeric_claim_is_not_verified_by_unrelated_quote():
    source = "실험자는 처리 시간이 30% 줄었다고 말했다."
    raw = brief(source)
    raw["materials"][0]["content"] = "처리 시간이 99% 줄었다."
    result = validate_brief(raw, source, context())
    assert result["materials"][0]["source_check"]["status"] == "needs_review"
    assert "99%" in result["materials"][0]["source_check"]["reason"]


def test_cancellation_before_model():
    source = "취소한 작업에는 결과를 만들지 않습니다."
    with pytest.raises(MaterialAnalysisError, match="취소"):
        analyze_material(source, context(), model=ReaderModel(output=brief(source)), cancelled=lambda: True)


@pytest.mark.parametrize("escape, source_ws", [("\\n", "\n"), ("\\r\\n", "\r\n"), ("\\t", "\t")])
def test_quote_with_literal_escape_sequence_matches_source(escape, source_ws):
    source = ("첫째 문단입니다." + source_ws + "둘째 문단의 발언을 확인합니다."
              + source_ws + "셋째 문단입니다.")
    raw = brief(source)
    raw["materials"][0]["source_quote"] = "첫째 문단입니다." + escape + "둘째 문단의 발언을 확인합니다."
    result = validate_brief(raw, source, context())
    check = result["materials"][0]["source_check"]
    assert check["status"] == "quote_found"
    assert check["start"] == 0
    assert result["source_review_count"] == 0
