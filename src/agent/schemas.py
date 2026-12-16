"""에이전트 입출력 스키마 (Pydantic).

Deep Agents의 `response_format`으로 그대로 넘겨, 도구 호출 뒤 구조화된 판정을 받는다.
"""

from __future__ import annotations

from enum import Enum
from typing import Optional

from pydantic import BaseModel, Field


class ClaimStatus(str, Enum):
    verified = "verified"
    vague = "vague"
    unsupported = "unsupported"


class Coverage(str, Enum):
    engaged = "engaged"
    dodged = "dodged"
    missing = "missing"


class Decision(str, Enum):
    ADOPT = "ADOPT"
    SILENT_DUPLICATE = "SILENT_DUPLICATE"
    SILENT_CONSTITUTION = "SILENT_CONSTITUTION"
    UPDATE = "UPDATE"


class EvidenceFact(BaseModel):
    """실명·시기·수치가 붙은 실증 팩트 한 건."""

    person: str = Field(description="named person or organization behind the event")
    event_name: str = Field(description="what happened, as a short noun phrase")
    period: str = Field(description="when it happened (year or range)")
    figure: str = Field(description="the number that makes it concrete")
    quote: str = Field(default="", description="verbatim quote from the source, if any")
    source_url: str = Field(default="", description="source link")


class Claim(BaseModel):
    """원문의 핵심 주장과 그 증거 상태."""

    text: str
    status: ClaimStatus
    evidence: list[int] = Field(
        default_factory=list, description="indices into the fact list that support this claim"
    )


class Angle(BaseModel):
    """첫 문단 진입 각도 (작가가 1·2·3 중에 고르는 객관식)."""

    id: int
    key: str = Field(description="angle style key")
    title: str = Field(description="short label shown in the choice list")
    gist: str = Field(description="one or two sentences for how to open the paragraph")


class CounterArgument(BaseModel):
    text: str
    coverage: Coverage = Field(description="how the source handles the strongest objection")


class MaterialPack(BaseModel):
    """작가에게 장전하는 재료 팩. 완성 원고가 아니다."""

    event_id: str
    title: str
    source: str
    source_url: str
    source_hash: str
    facts: list[EvidenceFact]
    claims: list[Claim]
    angles: list[Angle]
    counterargument: CounterArgument
    questions: list[str] = Field(description="three questions that pull the author's own words out")
    ledger_refs: list[str] = Field(default_factory=list, description="related published ledger ids")


class AgentOutput(BaseModel):
    """Deep Agents 판단 결과."""

    decision: Decision
    reason: str = Field(description="one line, Korean, why this decision")
    duplicate_of: list[str] = Field(default_factory=list)
    novelty_note: str = Field(default="")
    correction_note: str = Field(default="")
    pack: Optional[MaterialPack] = None


class RunRecord(BaseModel):
    """runs/<run_id>.jsonl 의 한 줄."""

    ts: str
    run_id: str
    event_id: str
    scenario: str = ""
    verdict: str
    gate: str
    reason: str
    source_hash: str = ""
    pack_id: str = ""
    pack_path: str = ""
    model: str = ""
    tools_used: list[str] = Field(default_factory=list)
    near_miss: bool = False
