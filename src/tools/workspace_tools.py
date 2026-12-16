"""Deep Agents가 호출하는 읽기 전용 도구.

에이전트는 쓰기 도구가 필요 없다. 원문·원장·거절 이력·설정을 읽고 판단만 한다.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from langchain_core.tools import tool

from ..agent.prompts import CONSTITUTION
from ..config import EffectiveConfig, ROOT, load_effective
from ..gates.pre_filter import content_hash
from ..store import Store


class Workspace:
    """로컬 데이터·상태·설정 묶음."""

    def __init__(self, root: Path | str = ROOT, store: Store | None = None, preset: str | None = None):
        self.root = Path(root)
        self.data_dir = self.root / "data"
        self.store = store or Store(self.root / "state")
        self.preset = preset

    # --- 데이터 ---
    def _read_jsonl(self, name: str) -> list[dict[str, Any]]:
        path = self.data_dir / name
        if not path.exists():
            return []
        rows: list[dict[str, Any]] = []
        for line in path.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if line:
                rows.append(json.loads(line))
        return rows

    def events(self) -> list[dict[str, Any]]:
        rows: list[dict[str, Any]] = []
        for name in ("events_sample.jsonl", "events_reject_followup.jsonl", "events_ingested.jsonl"):
            rows.extend(self._read_jsonl(name))
        return rows

    def article(self, event_id: str) -> dict[str, Any] | None:
        for row in self.events():
            if row.get("event_id") == event_id:
                article = dict(row)
                article.setdefault("source_hash", content_hash(row))
                return article
        return None

    def ledger(self) -> list[dict[str, Any]]:
        return self._read_jsonl("published_ledger.jsonl")

    def config(self, preset: str | None = None) -> EffectiveConfig:
        return load_effective(self.root, preset or self.preset)


def build_read_tools(ws: Workspace):
    """에이전트에 넘길 읽기 도구 4종."""

    @tool
    def read_article_raw(event_id: str) -> str:
        """Read the full raw article (title, body, claims, facts, counterargument) for an event id."""
        article = ws.article(event_id)
        if article is None:
            return json.dumps({"error": f"unknown event_id: {event_id}"}, ensure_ascii=False)
        return json.dumps(article, ensure_ascii=False)

    @tool
    def read_published_ledger(topic: str = "") -> str:
        """Read the ledger of already published columns (id, tags, thesis, covered claims, sources)."""
        entries = ws.ledger()
        if topic:
            needle = topic.lower()
            entries = [
                row
                for row in entries
                if needle in row.get("title", "").lower()
                or any(needle in str(tag).lower() for tag in row.get("tags", []))
            ]
        return json.dumps({"entries": entries}, ensure_ascii=False)

    @tool
    def read_rejected_angles() -> str:
        """Read angles the author rejected before (temporary and permanently excluded)."""
        snap = ws.store.snapshot()
        return json.dumps(
            {
                "permanent": snap.rejected_angles,
                "temporary": snap.temp_rejected,
                "promotion_threshold": 2,
            },
            ensure_ascii=False,
        )

    @tool
    def read_persona_and_constitution() -> str:
        """Read the active preset + personal overrides and the columnist constitution rules."""
        cfg = ws.config()
        return json.dumps(
            {"effective_config": cfg.to_dict(), "constitution": CONSTITUTION},
            ensure_ascii=False,
        )

    return [read_article_raw, read_published_ledger, read_rejected_angles, read_persona_and_constitution]
