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


def build_agent(provider: Provider, ws: Workspace, cfg: EffectiveConfig, rubric_block: str | None = None):
    from deepagents import create_deep_agent

    return create_deep_agent(
        model=provider.model,
        tools=build_read_tools(ws),
        system_prompt=build_system_prompt(cfg, rubric_block),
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


TRANSIENT_HINTS = (
    "503",
    "429",
    "500",
    "UNAVAILABLE",
    "RESOURCE_EXHAUSTED",
    "INTERNAL",
    "overloaded",
    "rate limit",
    "deadline",
    "timeout",
    "temporarily",
)

MAX_RETRY_WAIT = 180.0


def _retry_settings() -> tuple[int, float]:
    """일시 오류(쿼터·과부하) 재시도 횟수와 기본 대기(초)."""

    import os

    try:
        attempts = max(1, int(os.getenv("CCA_RETRY_ATTEMPTS", "6")))
    except ValueError:
        attempts = 6
    try:
        base = max(0.0, float(os.getenv("CCA_RETRY_BASE", "8")))
    except ValueError:
        base = 8.0
    return attempts, base


def _retry_delay(text: str) -> float | None:
    """서버가 알려준 재시도 대기(초). 일일 쿼터 소진처럼 오래 걸리면 None 을 돌려 바로 실패한다."""

    import re

    delay: float | None = None
    head = re.search(r"retryDelay'?\s*[:=]\s*'?(\d+(?:\.\d+)?)s", text)
    if head:
        delay = float(head.group(1))
    else:
        human = re.search(r"retry in (?:(\d+)h)?(?:(\d+)m)?([0-9.]+)s", text)
        if human:
            hours = float(human.group(1) or 0)
            minutes = float(human.group(2) or 0)
            delay = hours * 3600 + minutes * 60 + float(human.group(3))
    if delay is not None and delay > MAX_RETRY_WAIT:
        return None
    return delay


def _invoke_with_retry(agent: Any, prompt: str) -> Any:
    """라이브 모델의 503/429 같은 일시 오류를 지수 백오프로 넘긴다.

    일일 쿼터 소진(재시도 수천 초)은 기다려도 의미가 없으니 바로 실패시킨다.
    """

    import time

    attempts, base = _retry_settings()
    for attempt in range(1, attempts + 1):
        try:
            return agent.invoke({"messages": [HumanMessage(content=prompt)]})
        except Exception as exc:  # pragma: no cover - 라이브 모델 오류
            text = str(exc)
            transient = (
                any(hint.lower() in text.lower() for hint in TRANSIENT_HINTS)
                or exc.__class__.__name__.lower().find("rate") >= 0
                or exc.__class__.__name__.lower().find("unavailable") >= 0
            )
            delay = _retry_delay(text)
            if not transient or attempt == attempts or delay is None:
                raise CurationError(f"에이전트 실행 실패: {exc}") from exc
            wait = delay + 2 if delay else base * (2 ** (attempt - 1))
            print(
                f"   [retry {attempt}/{attempts}] {text.splitlines()[0][:120]} · {wait:.0f}s 대기",
                flush=True,
            )
            time.sleep(min(wait, MAX_RETRY_WAIT))
    raise CurationError("에이전트 실행 실패: 재시도를 모두 소진했습니다.")


def decide_event(
    event: dict[str, Any],
    ws: Workspace,
    provider: Provider,
    cfg: EffectiveConfig,
    rubric_block: str | None = None,
) -> tuple[AgentOutput, list[str], list[BaseMessage]]:
    agent = build_agent(provider, ws, cfg, rubric_block)
    prompt = build_task_prompt(event, cfg)
    result = _invoke_with_retry(agent, prompt)

    messages = list(result.get("messages") or [])
    raw = result.get("structured_response")
    if raw is None:
        tool_msgs = [m for m in messages if isinstance(m, ToolMessage)]
        detail = tool_msgs[-1].content if tool_msgs else "응답 없음"
        raise CurationError(f"구조화 판정이 비었습니다: {str(detail)[:200]}")
    output = raw if isinstance(raw, AgentOutput) else AgentOutput.model_validate(raw)
    return output, tool_trace(messages), messages
