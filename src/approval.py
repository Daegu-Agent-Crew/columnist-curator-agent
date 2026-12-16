"""Phase 4: 승인·거절·롤백.

- approve: 원문 해시 + Claim Ledger 요약 + 반론 커버리지를 승인 레코드에 묶는다.
- reject: 기본은 단건 격리, `permanent` 또는 같은 각도 2회 누적이면 전역 규칙으로 승격.
- undo: 취소 이벤트를 남겨 상태를 되돌리고 학습 표본에서 제외한다.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from .config import EffectiveConfig, load_effective
from .pack import find_pack
from .store import PROMOTION_THRESHOLD, Snapshot, Store


class ApprovalError(RuntimeError):
    pass


def _claim_summary(pack: dict[str, Any]) -> dict[str, int]:
    summary = {"verified": 0, "vague": 0, "unsupported": 0}
    for claim in pack.get("claims", []):
        status = str(claim.get("status", "unsupported"))
        summary[status] = summary.get(status, 0) + 1
    return summary


def approve(
    root: Path,
    store: Store,
    event_id: str,
    angle_id: int | None = None,
    note: str = "",
) -> dict[str, Any]:
    pack = find_pack(root, event_id)
    if not pack:
        raise ApprovalError(f"{event_id} 에 승인할 재료 팩이 없습니다(침묵 건은 승인 대상이 아닙니다).")
    angles = pack.get("angles") or []
    chosen = next((a for a in angles if int(a.get("id", 0)) == int(angle_id or 1)), angles[0] if angles else {})
    store.append(
        "approve",
        {
            "event_id": event_id,
            "pack_id": pack.get("pack_id"),
            "angle_id": chosen.get("id"),
            "angle_key": chosen.get("key"),
            "source_hash": pack.get("source_hash"),
            "claim_summary": _claim_summary(pack),
            "coverage": (pack.get("counterargument") or {}).get("coverage"),
            "pack_path": pack.get("pack_path"),
            "note": note,
        },
    )
    snap = store.materialize(root)
    return snap.approvals.get(event_id, {})


def reject(
    root: Path,
    store: Store,
    event_id: str,
    permanent: bool = False,
    reason: str = "",
    angle_key: str | None = None,
    cfg: EffectiveConfig | None = None,
) -> dict[str, Any]:
    cfg = cfg or load_effective(root)
    pack = find_pack(root, event_id)
    if angle_key is None:
        angles = (pack or {}).get("angles") or []
        angle_key = str(angles[0]["key"]) if angles else (cfg.angle_styles[0] if cfg.angle_styles else "core_claim")
    store.append(
        "reject",
        {
            "event_id": event_id,
            "angle_key": angle_key,
            "permanent": bool(permanent),
            "reason": reason,
        },
    )
    snap = store.materialize(root)
    active = [r for r in store.read_history() if r["kind"] == "reject" and r.get("angle_key") == angle_key]
    info = snap.rejected_angles.get(angle_key)
    return {
        "event_id": event_id,
        "angle_key": angle_key,
        "mode": "permanent" if permanent else "temp",
        "reject_count": len(active),
        "threshold": PROMOTION_THRESHOLD,
        "promoted": info is not None,
        "snapshot": snap,
    }


def undo(root: Path, store: Store, event_id: str) -> dict[str, Any]:
    history = store.read_history()
    cancelled = {int(r.get("target_seq", -1)) for r in history if r["kind"] == "undo"}
    target = None
    for rec in reversed(history):
        if rec["kind"] in ("approve", "reject", "force") and str(rec.get("event_id")) == event_id:
            if int(rec.get("seq", -1)) not in cancelled:
                target = rec
                break
    if target is None:
        raise ApprovalError(f"{event_id} 에 취소할 승인/거절 기록이 없습니다.")
    store.append(
        "undo",
        {
            "event_id": event_id,
            "target_seq": target["seq"],
            "cancelled_kind": target["kind"],
            "reason": "manual undo",
        },
    )
    snap = store.materialize(root)
    return {"event_id": event_id, "cancelled": target, "snapshot": snap}


def status(store: Store) -> Snapshot:
    return store.snapshot()


def force_select(
    root: Path,
    store: Store,
    event: dict[str, Any],
    cfg: EffectiveConfig,
) -> dict[str, Any]:
    """침묵(SILENT) 판정 글에 대한 `임의 선별` — 작가가 직접 각도·질문을 연다.

    미니앱의 `[임의 선별]` 버튼과 같은 동작이다. 게이트 판정을 뒤집지 않고
    "작가가 직접 열었다"는 사실을 원장(history)에 `force` 로 남겨 `undo` 로 되돌릴 수 있게 한다.
    """
    from .agent.reference_reasoner import build_pack, classify_claims
    from .gates.pre_filter import content_hash
    from .pack import save_pack

    event_id = str(event.get("event_id"))
    claims = classify_claims(event)
    digest = content_hash(event)
    pack = build_pack(event, claims, cfg, digest, [])
    md_path, _json_path = save_pack(
        root, pack, event,
        notes=["임의 선별: 작가가 침묵 판정을 뒤집고 직접 각도를 열었습니다(게이트 판정 자체는 유지)."],
    )
    store.append(
        "force",
        {
            "event_id": event_id,
            "pack_id": pack.event_id,
            "source_hash": digest,
            "pack_path": str(md_path.relative_to(root)),
            "verified": sum(1 for c in claims if c.status.value == "verified"),
        },
    )
    return {
        "event_id": event_id,
        "pack": pack,
        "pack_path": str(md_path.relative_to(root)),
        "verified": sum(1 for c in claims if c.status.value == "verified"),
    }


def needs_reapproval(snap: Snapshot, event_id: str) -> bool:
    rec = snap.approvals.get(event_id)
    return bool(rec and rec.get("status") == "INVALIDATED")
