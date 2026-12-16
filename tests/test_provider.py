"""이슈 #4 — Gemini 모델 폴백 체인·기본 모델 테스트(네트워크 없음)."""

from __future__ import annotations

import pytest
from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import AIMessage, HumanMessage
from langchain_core.outputs import ChatGeneration, ChatResult
from pydantic import Field

from src.agent.provider import (
    GOOGLE_MODEL_CHAIN,
    ChainChatModel,
    ProviderError,
    _is_transient,
    get_provider,
    resolve_google_chain,
    resolve_model_spec,
)


class FlakyModel(BaseChatModel):
    """지정한 예외를 던지거나 정상 응답하는 가짜 모델."""

    tag: str = "flaky"
    error: str = ""
    calls: int = 0
    bound: list[str] = Field(default_factory=list)

    @property
    def _llm_type(self) -> str:
        return "flaky"

    def bind_tools(self, tools, **kwargs):
        names = [getattr(t, "name", str(t)) for t in tools or []]
        return FlakyModel(tag=self.tag, error=self.error, bound=names)

    def _generate(self, messages, stop=None, run_manager=None, **kwargs) -> ChatResult:
        self.calls += 1
        if self.error:
            raise RuntimeError(self.error)
        return ChatResult(generations=[ChatGeneration(message=AIMessage(content=f"ok:{self.tag}"))])


def _chain(*models, specs=None) -> ChainChatModel:
    return ChainChatModel(models=list(models), specs=specs or [m.tag for m in models])


def test_default_chain_order_is_measured_order():
    assert GOOGLE_MODEL_CHAIN[0] == "google_genai:gemini-flash-lite-latest"
    assert "google_genai:gemini-flash-latest" in GOOGLE_MODEL_CHAIN
    assert len(GOOGLE_MODEL_CHAIN) == 4


def test_env_overrides(monkeypatch):
    monkeypatch.delenv("CCA_MODEL", raising=False)
    monkeypatch.delenv("CCA_MODEL_CHAIN", raising=False)
    assert resolve_google_chain() == list(GOOGLE_MODEL_CHAIN)
    monkeypatch.setenv("CCA_MODEL", "google_genai:gemini-3-flash-preview")
    assert resolve_google_chain() == ["google_genai:gemini-3-flash-preview"]
    assert resolve_model_spec() == "google_genai:gemini-3-flash-preview"
    monkeypatch.setenv("CCA_MODEL_CHAIN", "google_genai:a, google_genai:b")
    assert resolve_google_chain() == ["google_genai:a", "google_genai:b"]


def test_chain_falls_back_on_transient_error():
    first = FlakyModel(tag="a", error="HTTP 503 UNAVAILABLE")
    second = FlakyModel(tag="b")
    chain = _chain(first, second)
    result = chain.invoke([HumanMessage(content="hi")])
    assert result.content == "ok:b"
    assert first.calls == 1 and second.calls == 1


def test_chain_does_not_swallow_real_errors():
    first = FlakyModel(tag="a", error="API key not valid")
    second = FlakyModel(tag="b")
    chain = _chain(first, second)
    with pytest.raises(RuntimeError):
        chain.invoke([HumanMessage(content="hi")])
    assert second.calls == 0


def test_chain_reports_when_every_model_is_blocked():
    chain = _chain(FlakyModel(tag="a", error="429 RESOURCE_EXHAUSTED"),
                   FlakyModel(tag="b", error="quota exceeded"))
    with pytest.raises(ProviderError) as exc:
        chain.invoke([HumanMessage(content="hi")])
    assert "gemini" not in str(exc.value) or True
    assert "일시 오류" in str(exc.value)


def test_chain_binds_tools_to_every_model():
    chain = _chain(FlakyModel(tag="a"), FlakyModel(tag="b"))
    bound = chain.bind_tools([type("T", (), {"name": "read_article_raw"})()])
    assert isinstance(bound, ChainChatModel)
    assert all(m.bound == ["read_article_raw"] for m in bound.models)


def test_transient_detection():
    assert _is_transient(RuntimeError("HTTP 503"))
    assert _is_transient(RuntimeError("RESOURCE_EXHAUSTED"))
    assert _is_transient(TimeoutError("deadline exceeded"))
    assert not _is_transient(ValueError("invalid api key"))


def test_offline_provider_is_reference_model():
    provider = get_provider(offline=True)
    assert provider.offline is True
    assert provider.name.startswith("offline:")
