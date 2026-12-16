"""Deep Agents 판단 루프.

`create_deep_agent(model=..., tools=[읽기 도구 4종], response_format=AgentOutput)` 한 번으로
읽기 -> 판단 -> 구조화 출력까지 끝난다. 라이브/오프라인은 model 만 다르다.
"""

from __future__ import annotations

from typing import Any

from langchain_core.messages import AIMessage, BaseMessage, HumanMessage, ToolMessage

from ..config import EffectiveConfig
from ..tools.workspace_tools import Workspace, build_read_tools
from .prompts import build_system_prompt, build_task_prompt
from .provider import Provider
from .schemas import AgentOutput

AGENT_NAME = "constitutional_curator"
READ_TOOLS = ("read_article_raw", "read_published_ledger", "read_rejected_angles", "read_persona_and_constitution")


class CurationError(RuntimeError):
    pass


def build_agent(provider: Provider, ws: Workspace, cfg: EffectiveConfig):
    from deepagents import create_deep_agent

    return create_deep_agent(
        model=provider.model,
        tools=build_read_tools(ws),
        system_prompt=build_system_prompt(cfg),
        response_format=AgentOutput,
        name=AGENT_NAME,
    )


def tool_trace(messages: list[BaseMessage]) -> list[str]:
    names: list[str] = []
    for msg in messages:
        if isinstance(msg, AIMessage):
            for call in msg.tool_calls or []:
                name = str(call.get("name"))
                if name not in names:
                    names.append(name)
    return names


def missing_read_tools(trace: list[str]) -> list[str]:
    return [name for name in READ_TOOLS if name not in trace]


def decide_event(
    event: dict[str, Any], ws: Workspace, provider: Provider, cfg: EffectiveConfig
) -> tuple[AgentOutput, list[str], list[BaseMessage]]:
    agent = build_agent(provider, ws, cfg)
    prompt = build_task_prompt(event, cfg)
    try:
        result = agent.invoke({"messages": [HumanMessage(content=prompt)]})
    except Exception as exc:  # pragma: no cover - 라이브 모델 오류
        raise CurationError(f"에이전트 실행 실패: {exc}") from exc

    messages = list(result.get("messages") or [])
    raw = result.get("structured_response")
    if raw is None:
        tool_msgs = [m for m in messages if isinstance(m, ToolMessage)]
        detail = tool_msgs[-1].content if tool_msgs else "응답 없음"
        raise CurationError(f"구조화 판정이 비었습니다: {str(detail)[:200]}")
    output = raw if isinstance(raw, AgentOutput) else AgentOutput.model_validate(raw)
    return output, tool_trace(messages), messages
