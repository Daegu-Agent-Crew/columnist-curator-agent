"""모델 추상화: 라이브 LLM 또는 결정론적 기준 모델.

`--offline`(키 없음) 에서도 같은 Deep Agents 그래프가 돌도록, LLM 자리에
도구를 스스로 호출하는 기준 모델을 꽂는다. 그래프·도구·스키마는 두 모드가 동일하다.
"""

from __future__ import annotations

import json
import os
import re
from dataclasses import dataclass
from typing import Any, Sequence

from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import AIMessage, BaseMessage, HumanMessage, ToolMessage
from langchain_core.outputs import ChatGeneration, ChatResult
from pydantic import Field

from ..config import EffectiveConfig
from .reference_reasoner import decide
from .schemas import AgentOutput, Decision

EVENT_RE = re.compile(r"(EV-[0-9A-Za-z]+(?:-[0-9A-Za-z]+)*)")
STRUCTURED_TOOL = "AgentOutput"


class ProviderError(RuntimeError):
    pass


def _content_text(content: Any) -> str:
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        parts = []
        for block in content:
            if isinstance(block, dict):
                parts.append(str(block.get("text", "")))
            else:
                parts.append(str(block))
        return "".join(parts)
    return str(content)


class ReferenceChatModel(BaseChatModel):
    """도구를 순서대로 호출하고 규칙으로 판단하는 기준 모델 (LLM 대체)."""

    bound_tool_names: list[str] = Field(default_factory=list)
    max_rounds: int = 8

    @property
    def _llm_type(self) -> str:
        return "columnist-reference-model"

    def bind_tools(self, tools: Sequence[Any], **kwargs: Any) -> "ReferenceChatModel":
        names: list[str] = []
        for tool in tools:
            if isinstance(tool, dict):
                name = tool.get("name") or (tool.get("function") or {}).get("name")
            else:
                name = getattr(tool, "name", None) or getattr(tool, "__name__", None)
            if name:
                names.append(str(name))
        self.bound_tool_names = names
        return self

    # --- 내부 ---
    def _observed(self, messages: list[BaseMessage]) -> dict[str, Any]:
        observed: dict[str, Any] = {}
        for msg in messages:
            if not isinstance(msg, ToolMessage):
                continue
            key = (msg.tool_call_id or "").replace("call-", "")
            try:
                observed[key] = json.loads(_content_text(msg.content))
            except (json.JSONDecodeError, TypeError):
                observed[key] = {"raw": _content_text(msg.content)}
        return observed

    def _already_final(self, messages: list[BaseMessage]) -> bool:
        for msg in messages:
            if isinstance(msg, AIMessage) and any(
                call.get("name") == STRUCTURED_TOOL for call in (msg.tool_calls or [])
            ):
                return True
        return False

    def _event_id(self, messages: list[BaseMessage]) -> str:
        for msg in messages:
            if isinstance(msg, HumanMessage):
                found = EVENT_RE.search(_content_text(msg.content))
                if found:
                    return found.group(1)
        return ""

    def _call(self, name: str, args: dict[str, Any]) -> AIMessage:
        return AIMessage(
            content="",
            tool_calls=[{"name": name, "args": args, "id": f"call-{name}", "type": "tool_call"}],
        )

    def _generate(
        self,
        messages: list[BaseMessage],
        stop: list[str] | None = None,
        run_manager: Any = None,
        **kwargs: Any,
    ) -> ChatResult:
        messages = list(messages)
        if self._already_final(messages):
            return ChatResult(generations=[ChatGeneration(message=AIMessage(content=""))])

        event_id = self._event_id(messages)
        observed = self._observed(messages)

        plan: list[tuple[str, dict[str, Any]]] = [
            ("read_article_raw", {"event_id": event_id}),
            ("read_published_ledger", {"topic": ""}),
            ("read_rejected_angles", {}),
            ("read_persona_and_constitution", {}),
        ]
        for name, args in plan:
            if name not in self.bound_tool_names or name in observed:
                continue
            return ChatResult(generations=[ChatGeneration(message=self._call(name, args))])

        output = self._decide_from(observed, event_id)
        if STRUCTURED_TOOL not in self.bound_tool_names:
            raise ProviderError(
                "구조화 출력 도구가 모델에 바인딩되지 않았습니다. deepagents 버전을 확인하세요."
            )
        message = AIMessage(
            content="",
            tool_calls=[
                {
                    "name": STRUCTURED_TOOL,
                    "args": output.model_dump(mode="json"),
                    "id": f"call-{STRUCTURED_TOOL}",
                    "type": "tool_call",
                }
            ],
        )
        return ChatResult(generations=[ChatGeneration(message=message)])

    def _decide_from(self, observed: dict[str, Any], event_id: str) -> AgentOutput:
        article = observed.get("read_article_raw") or {}
        if "error" in article or not article:
            return AgentOutput(
                decision=Decision.SILENT_CONSTITUTION,
                reason=f"원문을 읽지 못했습니다({event_id})",
            )
        ledger = (observed.get("read_published_ledger") or {}).get("entries", [])
        rejected = observed.get("read_rejected_angles") or {}
        persona = observed.get("read_persona_and_constitution") or {}
        cfg_data = persona.get("effective_config") or {}
        cfg = EffectiveConfig.from_dict(cfg_data)
        source_hash = article.get("source_hash") or ""
        return decide(article, ledger, rejected, cfg, source_hash)


@dataclass
class Provider:
    model: BaseChatModel
    name: str
    offline: bool


def resolve_model_spec(explicit: str | None = None) -> str:
    spec = (explicit or os.getenv("CCA_MODEL") or "").strip()
    if spec:
        return spec
    if os.getenv("ANTHROPIC_API_KEY"):
        return "anthropic:claude-sonnet-4-6"
    if os.getenv("OPENAI_API_KEY"):
        return "openai:gpt-5.5"
    if os.getenv("GOOGLE_API_KEY"):
        return "google_genai:gemini-flash-latest"
    raise ProviderError(
        "라이브 모드에는 API 키가 필요합니다. .env 에 ANTHROPIC_API_KEY / OPENAI_API_KEY / GOOGLE_API_KEY 중 하나를 넣거나 CCA_MODEL 을 지정하세요. 키 없이 재현하려면 --offline 을 쓰세요."
    )


def get_provider(offline: bool = False, model_spec: str | None = None) -> Provider:
    if offline:
        return Provider(model=ReferenceChatModel(), name="offline:reference-model", offline=True)
    spec = resolve_model_spec(model_spec)
    try:
        from langchain.chat_models import init_chat_model
    except ImportError as exc:  # pragma: no cover
        raise ProviderError("langchain 이 설치되지 않았습니다.") from exc
    try:
        model = init_chat_model(spec, max_retries=1)
    except TypeError:  # 모델 클래스가 max_retries 를 받지 않는 경우
        try:
            model = init_chat_model(spec)
        except Exception as exc:  # pragma: no cover - 키 오류 등
            raise ProviderError(f"모델 초기화 실패({spec}): {exc}") from exc
    except Exception as exc:  # pragma: no cover - 키 오류 등
        raise ProviderError(f"모델 초기화 실패({spec}): {exc}") from exc
    return Provider(model=model, name=spec, offline=False)
