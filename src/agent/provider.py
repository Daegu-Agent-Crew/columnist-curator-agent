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

# 2026-12-17 실측(scratch/cca-gemini-bench.json)으로 정한 Gemini 폴백 체인.
#   1) gemini-flash-lite-latest : 선별 JSON 2.0초·초안 3.0초, 2/2 성공 (thinkingConfig 없이 호출해야 함)
#   2) gemini-3.1-flash-lite    : 선별 2.7초·초안 3.2초, 2/2 성공 (thinkingBudget 0 허용)
#   3) gemini-3-flash-preview   : 선별 3.9초·초안 8.6초, 2/2 성공 (초안이 10초에 근접)
#   4) gemini-flash-latest      : 최신 별칭(=gemini-3.8-flash). 실측 시 무료 티어 일일 한도(20건) 소진으로 429
# 실측에서 제외: gemini-3.5-flash·3.6-flash(타임아웃/503), 3.7-flash(3.8 과 같은 쿼터), pro 계열(무료 티어 0건)
GOOGLE_MODEL_CHAIN: tuple[str, ...] = (
    "google_genai:gemini-flash-lite-latest",
    "google_genai:gemini-3.1-flash-lite",
    "google_genai:gemini-3-flash-preview",
    "google_genai:gemini-flash-latest",
)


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
        return GOOGLE_MODEL_CHAIN[0]
    raise ProviderError(
        "라이브 모드에는 API 키가 필요합니다. .env 에 ANTHROPIC_API_KEY / OPENAI_API_KEY / GOOGLE_API_KEY 중 하나를 넣거나 CCA_MODEL 을 지정하세요. 키 없이 재현하려면 --offline 을 쓰세요."
    )


def resolve_google_chain(explicit: str | None = None) -> list[str]:
    """Gemini 키만 있을 때 쓰는 폴백 체인(실측 우선순위). CCA_MODEL_CHAIN 으로 바꿀 수 있다."""
    override = (os.getenv("CCA_MODEL_CHAIN") or "").strip()
    if override:
        return [part.strip() for part in override.split(",") if part.strip()]
    spec = (explicit or os.getenv("CCA_MODEL") or "").strip()
    if spec:
        return [spec]
    return list(GOOGLE_MODEL_CHAIN)


TRANSIENT_MARKERS = (
    "429", "500", "502", "503", "504", "RESOURCE_EXHAUSTED", "UNAVAILABLE", "INTERNAL",
    "overloaded", "rate limit", "quota", "deadline", "timeout", "temporarily",
)


def _is_transient(exc: Exception) -> bool:
    text = str(exc).lower()
    name = exc.__class__.__name__.lower()
    return any(marker.lower() in text for marker in TRANSIENT_MARKERS) or "rate" in name or "unavailable" in name


class ChainChatModel(BaseChatModel):
    """모델 폴백 체인 — 한 모델이 쿼터(429)·과부하(503)로 막히면 다음 모델로 넘어간다.

    도구 바인딩은 각 모델에 그대로 전파하고, 일시 오류가 아니면 바로 실패시킨다.
    """

    models: list[Any] = Field(default_factory=list)
    specs: list[str] = Field(default_factory=list)
    used: list[str] = Field(default_factory=list)

    @property
    def _llm_type(self) -> str:
        return "columnist-chain-model"

    def bind_tools(self, tools: Sequence[Any], **kwargs: Any) -> "ChainChatModel":
        bound = []
        for model in self.models:
            try:
                bound.append(model.bind_tools(tools, **kwargs))
            except Exception:
                bound.append(model)
        return ChainChatModel(models=bound, specs=list(self.specs), used=list(self.used))

    def _generate(
        self,
        messages: list[BaseMessage],
        stop: list[str] | None = None,
        run_manager: Any = None,
        **kwargs: Any,
    ) -> ChatResult:
        last: Exception | None = None
        for spec, model in zip(self.specs, self.models):
            try:
                result = model._generate(messages, stop=stop, run_manager=run_manager, **kwargs)
                if spec not in self.used:
                    self.used.append(spec)
                return result
            except Exception as exc:
                last = exc
                if not _is_transient(exc):
                    raise
                continue
        raise ProviderError(
            "모든 모델이 일시 오류로 막혔습니다: " + ", ".join(self.specs) + f" ({last})"
        )


def _build_chain(specs: list[str]) -> ChainChatModel | None:
    from langchain.chat_models import init_chat_model

    models: list[Any] = []
    kept: list[str] = []
    last_error: Exception | None = None
    for spec in specs:
        try:
            try:
                model = init_chat_model(spec, max_retries=0)
            except TypeError:
                model = init_chat_model(spec)
            models.append(model)
            kept.append(spec)
        except Exception as exc:  # 키·모델명 오류 → 다음 후보
            last_error = exc
            continue
    if not models:
        raise ProviderError(f"모델 초기화 실패({', '.join(specs)}): {last_error}")
    if len(models) == 1:
        return None  # 단일 모델이면 래퍼 없이 그대로 쓴다
    return ChainChatModel(models=models, specs=kept)


def get_provider(offline: bool = False, model_spec: str | None = None) -> Provider:
    if offline:
        return Provider(model=ReferenceChatModel(), name="offline:reference-model", offline=True)
    explicit = model_spec or os.getenv("CCA_MODEL") or None
    specs = resolve_google_chain(explicit) if (not explicit or explicit.startswith("google_genai")) else [str(explicit)]
    # Google 키만 있는 경우에는 실측 체인을, 다른 provider 를 명시했으면 그 모델 하나를 쓴다.
    if explicit and not explicit.startswith("google_genai"):
        specs = [explicit]
    try:
        chain = _build_chain(specs)
    except ProviderError:
        raise
    except Exception as exc:  # pragma: no cover - 키 오류 등
        raise ProviderError(f"모델 초기화 실패({specs[0]}): {exc}") from exc
    if chain is None:
        name = specs[0]
        from langchain.chat_models import init_chat_model

        try:
            model = init_chat_model(name, max_retries=1)
        except TypeError:
            model = init_chat_model(name)
        return Provider(model=model, name=name, offline=False)
    return Provider(model=chain, name="chain:" + " → ".join(chain.specs), offline=False)
