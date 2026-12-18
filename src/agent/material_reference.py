"""Deterministic model for offline workflow reproduction, never used for live analysis.

Outputs are scripted from synthetic examples. These runs demonstrate the graph,
tools and controls; they are not evidence of LLM reasoning quality.
"""
from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import AIMessage, ToolMessage
from langchain_core.outputs import ChatGeneration, ChatResult
from pydantic import Field

from .materials import source_chunks


class MaterialReferenceModel(BaseChatModel):
    output: dict = Field(default_factory=dict)

    @property
    def _llm_type(self):
        return "offline-scripted-material-demo"

    def bind_tools(self, tools, **kwargs):
        return self

    def _generate(self, messages, stop=None, run_manager=None, **kwargs):
        read = {m.name for m in messages if isinstance(m, ToolMessage)}
        if "read_editorial_context" not in read:
            name, args = "read_editorial_context", {}
        elif "read_source_chunks" not in read:
            name, args = "read_source_chunks", {"chunk_ids": [n["chunk_id"] for n in self.output["part_notes"]]}
        else:
            name, args = "MaterialBrief", self.output
        return ChatResult(generations=[ChatGeneration(message=AIMessage(content="", tool_calls=[
            {"name": name, "args": args, "id": "demo-" + name, "type": "tool_call"}]))])


def scripted_brief(source, context):
    """A transparent fixture for documented, synthetic replay events only."""
    parts = source_chunks(source)
    hold = "구체적 수치 필수" in context.get("editorial_memo", "")
    return {"title": "용어 질문과 결과 확인으로 작업을 시작한 제작자", "source_kind": "인터뷰·경험담", "summary": "제작자는 모르는 용어를 AI에게 질문했고, 결과를 직접 확인했다.",
            "part_notes": [{"chunk_id": p["chunk_id"], "summary": p["text"][-90:]} for p in parts],
            "materials": [{"title": "용어를 질문한 경험", "kind": "발언", "content": "제작자는 도구에 용어를 물어봤다고 설명했다.",
                           "source_quote": parts[-1]["text"][-80:], "chunk_id": len(parts)-1}],
            "suggestions": [] if hold else [{"title": "모르는 용어부터 질문하기", "gist": context["audience"] + "의 실제 작업 경험을 글로 제안한다.",
                                             "angle_key": context["allowed_angles"][0], "material_indices": [0], "next_step": "내가 용어를 몰라 막혔던 사례를 추가한다."}],
            "criteria": [{"criterion_id": i, "result": "needs_work" if hold else "pass", "reason": "추가 수치가 필요하다" if hold else "구체적인 경험을 활용할 수 있다"}
                         for i in context["selection_criteria_ids"]],
            "recommendation": "hold" if hold else "recommend", "reason": "사용자 메모에 필요한 수치가 없어 보류" if hold else "독자의 작업에 적용할 경험담",
            "limitations": ["오프라인 시연용 합성 자료와 결정론 모델입니다. 라이브 AI 품질 평가가 아닙니다."]}
