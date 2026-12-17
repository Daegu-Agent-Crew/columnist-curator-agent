"""CLI.

    python -m src.cli replay --scenario all --offline
    python -m src.cli run --event-id EV-1001 --offline --interactive
    python -m src.cli preset list | use <name> | show <name> | create "<한 줄>" | edit <name> "<한 줄>" | chat
    python -m src.cli approve <id> [--angle N] / reject <id> [--permanent] / undo <id>

출력은 최소한으로 유지한다. 상태 배지 한 줄, 각도 3줄, 그리고 대화형 한 줄 프롬프트가 전부다.
"""

from __future__ import annotations

import argparse
import json
import shutil
import sys
import tempfile
from pathlib import Path

from rich.console import Console

from .agent.provider import ProviderError, get_provider
from .agent.writer import draft_section, live_draft, offline_draft, save_draft
from .approval import ApprovalError, approve, force_select, reject, undo
from .config import (
    ConfigError,
    ROOT,
    activate_preset,
    list_presets,
    load_effective,
    read_persona,
    read_preset,
    set_persona_field,
)
from .drafts import (
    DraftError,
    format_history_rows,
    get_draft,
    latest_text,
    list_drafts,
    migrate_draft_revisions,
    read_revisions,
    restore_version,
    revise_draft,
    versions_of,
)
from .gates.pre_filter import run_pre_filter
from .ingest import IngestError, ingest_url, to_event
from .ingest.core import OFFLINE_CACHE_MISS, append_event, summary as ingest_summary
from .pack import find_pack
from .pipeline import Context, EventResult, badge, process_event
from .preset_wizard import create_preset, edit_preset
from .rubric import (
    GENRE_ORDER,
    RubricError,
    active_criteria_prompt,
    effective_weights,
    evaluate_text,
    format_report,
    genre_for_preset,
    load_config as load_rubric_config,
    load_state as load_rubric_state,
    norm_track,
    save_state as save_rubric_state,
    selection_weights,
    state_for_genre,
    toggle as rubric_toggle,
    toggle_fun as rubric_toggle_fun,
    with_memo,
    with_prompt_override,
)
from .store import Store, reset as reset_state
from .tools.workspace_tools import Workspace

console = Console(highlight=False)
PROMPT = "[1~3 / 4 / a / r / p / u] › "


# --------------------------------------------------------------- helpers
def _root(args) -> Path:
    return Path(getattr(args, "root", None) or ROOT).resolve()


def _provider(args, root: Path):
    if getattr(args, "offline", False):
        return get_provider(offline=True)
    try:
        return get_provider(offline=False, model_spec=getattr(args, "model", None))
    except ProviderError:
        if getattr(args, "model", None):
            raise
        console.print("API 키가 없어 offline(기준 모델)로 실행합니다. 라이브는 .env 에 키를 넣으세요.")
        return get_provider(offline=True)


def _store(root: Path, state_dir: str | None = None) -> Store:
    path = Path(state_dir) if state_dir else root / "state"
    return Store(path)


def _run_id(tag: str) -> str:
    from datetime import datetime

    return datetime.now().strftime("%Y%m%d-%H%M%S") + f"-{tag}"


def _print_result(res: EventResult) -> None:
    console.print(f"{badge(res.verdict)}  {res.event_id}  {res.reason}")
    if res.pack:
        for angle in res.pack.angles:
            console.print(f"   {angle.id}) {angle.title} — {angle.gist}")
        console.print("   4) 내 한 줄 직접 입력")
    if res.invalidation:
        for line in res.invalidation.get("diff", []):
            console.print(f"   - {line}")


def _ask(prompt: str) -> str:
    try:
        return input(prompt).strip()
    except EOFError:
        return ""


def _interactive_action(root: Path, store: Store, cfg, res: EventResult) -> str:
    while True:
        answer = _ask(PROMPT).lower()
        if answer in {"1", "2", "3"} and res.pack:
            angle = res.pack.angles[int(answer) - 1]
            console.print(f"   각도 {answer} 선택 · {angle.title}")
            continue
        if answer == "4" and res.pack:
            line = _ask("   직접 입력 › ")
            console.print(f"   4) {line}" if line else "   직접 입력 없음")
            continue
        if answer == "a":
            if res.pack is None:
                console.print("   승인할 재료 팩이 없습니다(침묵 건)")
                continue
            record = approve(root, store, res.event_id)
            summary = record.get("claim_summary", {})
            console.print(
                f"   승인 · {record.get('pack_id')} · source_hash {str(record.get('source_hash'))[:22]}… "
                f"· verified {summary.get('verified', 0)} · 반론 {record.get('coverage')}"
            )
            return "approve"
        if answer == "r":
            info = reject(root, store, res.event_id, reason="interactive single reject")
            console.print(f"   단건 거절 · {info['angle_key']} ({info['reject_count']}/{info['threshold']}) · 이 기사만 격리")
            return "reject"
        if answer == "p":
            info = reject(root, store, res.event_id, permanent=True, reason="interactive permanent reject")
            console.print(f"   영구 거절 · {info['angle_key']} 전역 규칙 승격")
            return "reject_permanent"
        if answer == "u":
            try:
                info = undo(root, store, res.event_id)
                console.print(f"   되돌림 · seq {info['cancelled']['seq']} {info['cancelled']['kind']}")
            except ApprovalError as exc:
                console.print(f"   {exc}")
            return "undo"
        if not answer:
            console.print("   건너뜀(대기 상태로 남김)")
            return "skip"
        console.print("   1~3, 4, a, r, p, u 중에서 고르세요.")


# --------------------------------------------------------------- commands
def cmd_run(args) -> int:
    root = _root(args)
    store = _store(root, args.state_dir)
    try:
        cfg = load_effective(root, args.preset)
        provider = _provider(args, root)
    except (ConfigError, ProviderError) as exc:
        console.print(f"설정 오류: {exc}")
        return 2
    ws = Workspace(root, store)
    event = ws.article(args.event_id)
    if event is None:
        console.print(f"이벤트 {args.event_id} 를 data/ 에서 찾지 못했습니다.")
        return 2
    ctx = Context(root=root, store=store, provider=provider, cfg=cfg, run_id=args.run_id or _run_id("run"))
    res = process_event(event, ctx)
    _print_result(res)
    if args.interactive and res.pack:
        _interactive_action(root, store, cfg, res)
    console.print(f"run · runs/{ctx.run_id}.jsonl · model {provider.name}")
    return 0


def _scenario_events(root: Path, store: Store) -> dict[str, dict]:
    ws = Workspace(root, store)
    wanted = ["EV-1001", "EV-1002", "EV-1003", "EV-1001-C1", "EV-2001", "EV-2002", "EV-2003"]
    return {event_id: ws.article(event_id) for event_id in wanted if ws.article(event_id)}


def _gate_preview(root: Path, cfg, event: dict) -> str:
    tmp = Path(tempfile.mkdtemp())
    try:
        gate = run_pre_filter(event, cfg, Store(tmp))
        return gate.verdict if not gate.proceed else "PROCEED"
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def _personalization_diff(root: Path, args, base_pack: dict | None) -> list[str]:
    """같은 입력을 다른 persona.yaml 1줄로 돌려 차이만 뽑는다(원본은 건드리지 않음)."""
    tmp = Path(tempfile.mkdtemp())
    lines: list[str] = []
    try:
        shutil.copytree(root / "config", tmp / "config")
        shutil.copytree(root / "data", tmp / "data")
        (tmp / "state").mkdir()
        (tmp / "outputs" / "ready").mkdir(parents=True)
        set_persona_field(tmp, "audience", "AI 자동화로 부업하는 비전공 실무자")
        cfg = load_effective(tmp, args.preset)
        store = Store(tmp / "state")
        provider = get_provider(offline=True)
        ctx = Context(root=tmp, store=store, provider=provider, cfg=cfg, run_id=_run_id("personalize"))
        event = Workspace(tmp, store).article("EV-1001")
        process_event(event, ctx)
        new_pack = find_pack(tmp, "EV-1001") or {}
        old_angles = (base_pack or {}).get("angles") or []
        new_angles = new_pack.get("angles") or []
        lines.append("   독자층 · 현업 개발자·기획자 → AI 자동화로 부업하는 비전공 실무자")
        for old, new in zip(old_angles, new_angles):
            if old.get("gist") != new.get("gist"):
                lines.append(f"   각도 {old.get('id')} {old.get('title')}")
                lines.append(f"     전 · {old.get('gist')}")
                lines.append(f"     후 · {new.get('gist')}")
        old_q = (base_pack or {}).get("questions") or []
        new_q = new_pack.get("questions") or []
        for i, (old, new) in enumerate(zip(old_q, new_q), start=1):
            if old != new:
                lines.append(f"   질문 {i}")
                lines.append(f"     전 · {old}")
                lines.append(f"     후 · {new}")
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    return lines


def cmd_replay(args) -> int:
    root = _root(args)
    if not args.keep_state:
        reset_state(root / "state")
    store = Store(root / "state")
    try:
        cfg = load_effective(root, args.preset)
        provider = _provider(args, root)
    except (ConfigError, ProviderError) as exc:
        console.print(f"설정 오류: {exc}")
        return 2

    events = _scenario_events(root, store)
    ctx = Context(root=root, store=store, provider=provider, cfg=cfg, run_id=args.run_id or _run_id("replay"))
    mode = "offline(reference-model)" if provider.offline else provider.name
    console.print(f"Constitutional Curator · {mode} · preset {cfg.name} ({cfg.label})")
    console.print("")

    scenario = args.scenario.lower()
    rows: list[tuple[str, EventResult]] = []
    s1_pack: dict | None = None

    def do(label: str, event_id: str, auto_approve: bool = False) -> EventResult:
        event = events.get(event_id)
        if not event:
            raise SystemExit(f"데이터에 {event_id} 가 없습니다.")
        res = process_event(event, ctx)
        rows.append((label, res))
        _print_result(res)
        if res.invalidation:
            pass
        if auto_approve and res.pack:
            record = approve(root, store, res.event_id)
            console.print(
                f"   a 승인 · {record.get('pack_id')} · source_hash 바인딩 · 반론 {record.get('coverage')}"
            )
        elif res.pack and args.interactive:
            _interactive_action(root, store, cfg, res)
        console.print("")
        return res

    if scenario in {"all", "s1"}:
        res = do("S1", "EV-1001", auto_approve=not args.interactive)
        if res.pack:
            s1_pack = find_pack(root, "EV-1001")

    if scenario in {"all", "s2"}:
        do("S2", "EV-1002")

    if scenario in {"all", "s3"}:
        do("S3", "EV-1003")

    if scenario in {"all", "s4"}:
        do("S4", "EV-1001-C1")

    if scenario in {"all", "s5"}:
        console.print("S5 · 거절 이원화 / undo / 개인화")
        # A. 단건 거절은 그 기사만 격리
        first = do("S5a", "EV-2001")
        if first.pack:
            info = reject(root, store, "EV-2001", reason="데모: 단건 거절")
            console.print(
                f"   r 단건 거절 · {info['angle_key']} ({info['reject_count']}/{info['threshold']}) "
                "· 이 기사만 격리, 전역 규칙 아님"
            )
            console.print("")
        # 같은 각도 2회 누적 -> 전역 승격
        second = do("S5b", "EV-2002")
        if second.pack:
            info = reject(root, store, "EV-2002", reason="데모: 같은 각도 2회째")
            console.print(
                f"   r 단건 거절 2회째 · {info['angle_key']} ({info['reject_count']}/{info['threshold']}) "
                f"· 전역 규칙 승격 {'예' if info['promoted'] else '아니오'}"
            )
            console.print("")
        # 재유입은 조용히 침묵(NEAR_MISS 로그만)
        do("S5c", "EV-2003")
        # undo 로 승격 취소
        info = undo(root, store, "EV-2002")
        console.print(
            f"   ↩️ UNDO · seq {info['cancelled']['seq']} {info['cancelled']['kind']} 취소 "
            "→ 영구 각도 해제, 학습 표본에서 제외"
        )
        preview = _gate_preview(root, cfg, events["EV-2003"])
        console.print(f"   같은 기사 재판정(새 상태 기준 코드 게이트): {preview}")
        console.print("")
        # 개인화: persona.yaml 1줄 변경
        # s5 만 단독 실행해도 S1 팩을 디스크에서 찾아 비교 기준으로 쓴다
        lines = _personalization_diff(root, args, s1_pack or find_pack(root, "EV-1001"))
        console.print("S5d · persona.yaml audience 1줄 변경 후 같은 입력 재실행")
        for line in lines:
            console.print(line)
        console.print("")

    verdicts = [res.verdict for _label, res in rows]
    adopted = sum(1 for v in verdicts if v in {"ADOPT", "UPDATE"})
    silenced = sum(1 for v in verdicts if v.startswith("SILENT"))
    invalidated = sum(1 for v in verdicts if v == "INVALIDATED")
    console.print(
        f"요약 · 판정 {len(rows)}건 (채택 {adopted} · 침묵 {silenced} · 무효 {invalidated}) "
        f"· run 로그 runs/{ctx.run_id}.jsonl"
    )
    snap = store.snapshot()
    active = sum(1 for rec in snap.approvals.values() if rec.get("status") == "APPROVED")
    state_line = f"상태 · 승인 {active}건"
    if invalidated:
        state_line += f" · 무효 {invalidated}건(재승인 필요)"
    state_line += f" · 영구 거절 각도 {len(snap.rejected_angles)}건"
    console.print(state_line)
    return 0


def cmd_approve(args) -> int:
    root = _root(args)
    store = _store(root, args.state_dir)
    try:
        record = approve(root, store, args.event_id, angle_id=args.angle, note=args.note or "")
    except ApprovalError as exc:
        console.print(str(exc))
        return 2
    summary = record.get("claim_summary", {})
    console.print(
        f"승인 · {record.get('event_id')} · {record.get('pack_id')} · 각도 {record.get('angle_id')} "
        f"({record.get('angle_key')}) · verified {summary.get('verified', 0)} · 반론 {record.get('coverage')}"
    )
    console.print(f"   source_hash {record.get('source_hash')}")
    # 채택하면 초안까지 — 미니앱 '채택 시 AI 초안 자동 작성'과 같은 동작
    if not getattr(args, "no_draft", False):
        pack = find_pack(root, args.event_id)
        if pack:
            args.angle = args.angle or 1
            console.print("   초안 자동 작성 · 루브릭 채점")
            _run_draft(root, store, pack, args, note=args.note or "")
    return 0


def cmd_reject(args) -> int:
    root = _root(args)
    store = _store(root, args.state_dir)
    try:
        info = reject(root, store, args.event_id, permanent=args.permanent, reason=args.reason or "")
    except (ApprovalError, ConfigError) as exc:
        console.print(str(exc))
        return 2
    console.print(
        f"거절 · {info['event_id']} · 각도 {info['angle_key']} · {info['mode']} "
        f"({info['reject_count']}/{info['threshold']}) · 전역 승격 {'예' if info['promoted'] else '아니오'}"
    )
    return 0


def cmd_undo(args) -> int:
    root = _root(args)
    store = _store(root, args.state_dir)
    try:
        info = undo(root, store, args.event_id)
    except ApprovalError as exc:
        console.print(str(exc))
        return 2
    console.print(f"되돌림 · {info['event_id']} · seq {info['cancelled']['seq']} {info['cancelled']['kind']} 취소")
    return 0



# --------------------------------------------------------------- rubric
def _rubric(root: Path, preset: str | None = None):
    cfg = load_rubric_config(root)
    state = load_rubric_state(root, cfg, preset or read_persona(root).get("preset"))
    return cfg, state


def _track_args(args) -> str | None:
    """`--track select|write|both` → 'select' | 'write' | None(두 트랙 합집합)."""
    return getattr(args, "track", None) or "both"


def _track_label(track: str | None) -> str:
    return {"select": "선별", "write": "작성"}.get(track or "", "선별+작성")


def _count_label(state, cfg) -> str:
    known = {s.id for s in cfg.subcriteria}
    return (f"선별 {len([s for s in state.select if s in known])} · "
            f"작성 {len([s for s in state.write if s in known])}")


def cmd_rubric(args) -> int:
    root = _root(args)
    action = args.action or "show"
    try:
        cfg, state = _rubric(root, args.preset)
        track = _track_args(args)
        track_key = norm_track(track)
    except RubricError as exc:
        console.print(f"루브릭 오류: {exc}")
        return 2

    if action == "show":
        console.print(f"루브릭 v{cfg.version} · 통과 기준 {cfg.pass_threshold:.1f}점 · {cfg.source_path}")
        console.print("장르 프리셋")
        for key in GENRE_ORDER:
            g = cfg.genre(key)
            mark = "*" if key == state.genre else " "
            weights = ", ".join(f"{k} {v:.2f}" for k, v in g.category_weights.items())
            console.print(f"{mark} {key:<16} {g.label} · {weights} · 기본 체크 {len(g.default_checked)}/{len(cfg.subcriteria)}")
            if g.recommended_fun:
                console.print(f"    추천 재미: {', '.join(g.recommended_fun)}")
        console.print(f"현재 셋팅 · {state.genre} · {_count_label(state, cfg)} · 재미 {', '.join(state.fun_checked) or '없음'}")
        for cat in cfg.categories:
            subs = []
            for s in cat.subcriteria:
                marks = ("선" if s.id in state.select else "-") + ("작" if s.id in state.write else "-")
                subs.append(f"[{marks}] {s.name}")
            console.print(f"   {cat.name} (선별 {len([s for s in cat.subcriteria if s.id in state.select])} · "
                          f"작성 {len([s for s in cat.subcriteria if s.id in state.write])}): " + " · ".join(subs))
        console.print(f"   전체 추가 지침: {state.memo or '(없음)'}")
        if state.track_overrides:
            for name, value in state.track_overrides.items():
                if value:
                    console.print(f"   {_track_label(name)} 트랙 프롬프트: " + ", ".join(value))
        return 0

    if action == "use":
        if not args.value:
            console.print(f"장르를 지정하세요: rubric use <{'|'.join(GENRE_ORDER)}>")
            return 2
        try:
            fresh = state_for_genre(cfg, args.value, keep_fun=state.fun_checked)
            # 장르를 바꿔도 사용자가 쓴 지침·항목 프롬프트는 살린다
            fresh.memo = state.memo
            fresh.prompt_overrides = dict(state.prompt_overrides)
            fresh.track_overrides = {k: dict(v) for k, v in state.track_overrides.items()}
            state = fresh
        except RubricError as exc:
            console.print(str(exc))
            return 2
        path = save_rubric_state(root, state)
        console.print(f"장르 프로파일 · {state.genre} · 두 트랙 기본값 적용 · {path.relative_to(root)}")
        for name in ("select", "write"):
            w = effective_weights(cfg, state, name)
            console.print(f"   {_track_label(name)} · " + ", ".join(f"{i['name']} {i['weight']:.2f}" for i in w["categories"].values()))
        console.print(f"   {_count_label(state, cfg)} · 재미 {', '.join(state.fun_checked) or '없음'}")
        return 0

    if action == "toggle":
        if not args.value:
            console.print("소항목 id 를 지정하세요: rubric toggle ep_1_concrete_evidence --track select")
            return 2
        try:
            state = rubric_toggle(state, cfg, args.value, track=track_key)
        except RubricError as exc:
            console.print(str(exc))
            return 2
        save_rubric_state(root, state)
        cat = cfg.category_of(args.value)
        names = []
        for name in ("select", "write") if track_key is None else (track_key,):
            on = args.value in state.items(name)
            w = effective_weights(cfg, state, name)
            names.append(f"{_track_label(name)} {'켜짐' if on else '꺼짐'}")
            console.print(f"   {_track_label(name)} {cat.name} 재정규화 · "
                          + ", ".join(f"{k} {v:.3f}" for k, v in w["categories"][cat.id]["subweights"].items()))
        console.print(f"토글 · {cfg.sub(args.value).name} → " + " / ".join(names))
        return 0

    if action == "fun":
        if not args.value:
            console.print("재미 항목 id 를 지정하세요: rubric fun fun_humor")
            return 2
        try:
            state = rubric_toggle_fun(state, cfg, args.value)
        except RubricError as exc:
            console.print(str(exc))
            return 2
        save_rubric_state(root, state)
        console.print(f"재미 항목 · {', '.join(state.fun_checked) or '없음'} (표준 점수에 합산하지 않음)")
        return 0

    if action == "memo":
        text = (args.value or " ".join(args.brief or [])).strip()
        state = with_memo(state, text)
        save_rubric_state(root, state)
        console.print(f"전체 추가 지침 · {text or '(지움)'} — 두 트랙 프롬프트에 함께 들어간다")
        return 0

    if action == "prompt":
        if not args.value:
            console.print("항목 id 를 지정하세요: rubric prompt cr_1_core_message \"<항목별 프롬프트>\" --track write")
            return 2
        text = " ".join(args.brief or []).strip()
        state = with_prompt_override(state, args.value, text, track=track_key)
        save_rubric_state(root, state)
        console.print(f"항목 프롬프트 · {args.value} · {_track_label(track_key)} → {text or '(지움)'}")
        return 0

    if action == "weights":
        targets = ("select", "write") if track_key is None else (track_key,)
        for name in targets:
            w = effective_weights(cfg, state, name)
            console.print(f"유효 가중치 · {_track_label(name)} · {w['genre_label']} (합 {w['weight_sum']:.2f})")
            for cid, info in w["categories"].items():
                console.print(f"   {info['name']} {info['weight']:.3f} · " + ", ".join(f"{k} {v:.3f}" for k, v in info["subweights"].items()))
                if info["excluded"]:
                    console.print(f"      제외: {', '.join(info['excluded'])}")
        sel = selection_weights(cfg, state, "select")
        console.print("   선별 축 비중 · " + (", ".join(f"{k} {v:.3f}" for k, v in sel.items()) or "(체크 없음)"))
        return 0

    if action == "promptout":
        console.print(active_criteria_prompt(cfg, state, track=track_key), markup=False)
        return 0

    if action == "eval":
        if not args.value:
            console.print("평가할 초안 파일 경로를 주세요: rubric eval drafts/x.md")
            return 2
        path = Path(args.value)
        if not path.exists():
            console.print(f"파일이 없습니다: {path}")
            return 2
        text = path.read_text(encoding="utf-8")
        result = evaluate_text(cfg, state, text, track=track_key or "write")
        console.print(format_report(result))
        return 0 if result["verdict"] == "PASS" else 1

    if action == "reset":
        path = root / "state" / "rubric_state.json"
        if path.exists():
            path.unlink()
        console.print(f"루브릭 셋팅 초기화 · 프리셋 기본 장르({genre_for_preset(read_persona(root).get('preset'))})로 돌아감")
        return 0

    console.print(f"알 수 없는 rubric 명령: {action}")
    return 2


# --------------------------------------------------------------- revise (초안함 대화형 수정)
def _provider_generate(args, root: Path):
    """(prompt -> (본문, 모델)) 생성기. 키가 없으면 DraftError 로 명확히 실패한다."""
    provider = _provider(args, root)
    if provider.offline:
        raise DraftError(
            "Gemini 키가 없어 초안을 고칠 수 없습니다. .env 의 GOOGLE_API_KEY 또는 --model 로 라이브 모델을 지정하세요. "
            "(이력은 그대로 두었습니다)"
        )

    def generate(prompt: str) -> tuple[str, str]:
        from langchain_core.messages import HumanMessage

        model = provider.model
        try:
            model = model.bind_tools([])
        except Exception:
            pass
        result = model.invoke([HumanMessage(content=prompt)])
        content = result.content
        if isinstance(content, str):
            text = content
        elif isinstance(content, list):
            text = "".join(
                str(block.get("text", "")) if isinstance(block, dict) else str(block)
                for block in content
            )
        else:
            text = json.dumps(content, ensure_ascii=False)
        return text, provider.name

    return generate


def cmd_revise(args) -> int:
    root = _root(args)
    try:
        cfg, state = _rubric(root, getattr(args, "preset", None))
    except RubricError as exc:
        console.print(f"루브릭 오류: {exc}")
        return 2
    if args.list:
        migrate_draft_revisions(root, cfg, state)
        rows = list_drafts(root)
        console.print(f"초안함 · {len(rows)}건")
        for row in rows:
            _text, score = latest_text(root, row)
            count = len(versions_of(read_revisions(root, str(row.get("draft_id"))))) or 1
            bits = [str(row.get("draft_id")), str(row.get("event_id") or ""), str(row.get("title") or "")[:36], f"{count}버전"]
            if isinstance(score, dict) and score.get("total") is not None:
                bits.append(f"{score.get('verdict')} {float(score['total']):.1f}")
            console.print("   " + " · ".join(b for b in bits if b))
        if not rows:
            console.print("   (초안 없음 — `curator approve EV-1001` 또는 `curator draft EV-1001`)")
        return 0
    if not args.draft_id:
        console.print("초안 id 가 필요합니다. `revise DR-1 \"고칠 지시\"` · `revise --list`")
        return 2
    try:
        migrate_draft_revisions(root, cfg, state)
        draft = get_draft(root, args.draft_id)
    except DraftError as exc:
        console.print(str(exc))
        return 2
    if draft is None:
        console.print(f"초안 {args.draft_id} 이(가) 초안함에 없습니다. `revise --list` 로 확인하세요.")
        return 2

    revisions = read_revisions(root, args.draft_id)
    versions = [r for r in revisions if r.get("kind") == "draft"]


    if args.history:
        console.print(f"초안 {args.draft_id} · {draft.get('event_id', '')} · {draft.get('title', '')}")
        rows = format_history_rows(revisions)
        for line in rows or ["   (이력 없음)"]:
            console.print(f"   {line}")
        return 0

    if args.show:
        n = int(args.show)
        if n < 1 or n > len(versions):
            console.print(f"버전 {n} 이 없습니다(1~{len(versions) or 1}).")
            return 2
        console.print(f"초안 {args.draft_id} v{n} · {len(versions[n - 1].get('content') or '')}자")
        console.print("")
        console.print(str(versions[n - 1].get("content") or ""))
        return 0

    if args.copy:
        try:
            info = restore_version(root, args.draft_id, int(args.copy))
        except DraftError as exc:
            console.print(str(exc))
            return 2
        console.print(f"복사 · {args.draft_id} v{info['copied']} → v{info['version']} (새 버전으로 되살림)")
        return 0

    instruction = " ".join(args.instruction or []).strip()
    if not instruction:
        console.print("어떻게 고칠지 한 줄로 적어 주세요: `revise DR-1 \"첫 문단을 3문장으로 줄여라\"`")
        return 2
    try:
        effective = load_effective(root, getattr(args, "preset", None))
        generate = _provider_generate(args, root)
        info = revise_draft(
            root, args.draft_id, instruction,
            generate=generate, cfg=cfg, state=state,
            audience=effective.audience, tone=effective.tone,
            banned_phrases=effective.banned_phrases,
            rubric_block=active_criteria_prompt(cfg, state, track="write"),
        )
    except (DraftError, ConfigError, ProviderError) as exc:
        console.print(f"수정 실패 · {exc}")
        return 2
    except Exception as exc:
        console.print(f"수정 실패 · {exc} (이력은 그대로 두었습니다)")
        return 2
    console.print(f"수정 · {info['draft_id']} v{info['version']} · {info['model_used']} · {len(info['draft']['content'])}자")
    console.print(f"   변경 요약 · {info['response_comment']}")
    console.print(format_report(info["rubric"]))
    console.print(f"   이력 · `revise {info['draft_id']} --history` · 버전 {info['version']}건 누적")
    return 0



# --------------------------------------------------------------- draft / force
def _pack_for(root: Path, store: Store, event_id: str, args):
    pack = find_pack(root, event_id)
    if pack:
        return pack
    ws = Workspace(root, store)
    event = ws.article(event_id)
    if event is None:
        return None
    try:
        cfg = load_effective(root, getattr(args, "preset", None))
        provider = _provider(args, root)
    except (ConfigError, ProviderError) as exc:
        console.print(f"설정 오류: {exc}")
        return None
    ctx = Context(root=root, store=store, provider=provider, cfg=cfg, run_id=_run_id("draft-prep"))
    res = process_event(event, ctx)
    if res.pack is None:
        console.print(f"{badge(res.verdict)} {event_id} · {res.reason} — 재료 팩이 없습니다. `curator force {event_id}` 로 직접 열 수 있습니다.")
        return None
    return find_pack(root, event_id)


def _run_draft(root: Path, store: Store, pack: dict, args, note: str = "") -> int:
    from .agent.schemas import MaterialPack

    try:
        cfg = load_effective(root, getattr(args, "preset", None))
        rubric_cfg, state = _rubric(root, getattr(args, "preset", None))
    except (ConfigError, RubricError) as exc:
        console.print(f"설정 오류: {exc}")
        return 2
    if getattr(args, "genre", None):
        try:
            state = state_for_genre(rubric_cfg, args.genre, keep_fun=state.fun_checked)
        except RubricError as exc:
            console.print(str(exc))
            return 2
    model_pack = MaterialPack.model_validate(pack)
    note = note or getattr(args, "note", "") or ""
    angle_id = int(getattr(args, "angle", None) or 1)
    directive = ""
    try:
        from .config import directive_path

        dpath = directive_path(root)
        directive = dpath.read_text(encoding="utf-8") if dpath.exists() else ""
    except Exception:
        directive = ""

    if getattr(args, "offline", False):
        text, model_name = offline_draft(model_pack, cfg, angle_id), "offline:draft-template"
    else:
        provider = _provider(args, root)
        if provider.offline:
            text, model_name = offline_draft(model_pack, cfg, angle_id), "offline:draft-template"
        else:
            try:
                text, model_name = live_draft(
                    model_pack, provider, cfg, rubric_cfg, state,
                    angle_id=angle_id, note=note, directive=directive,
                )
            except Exception as exc:
                console.print(f"초안 생성 실패: {exc}")
                return 2

    result = evaluate_text(rubric_cfg, state, text)
    angle = next((a for a in pack.get("angles") or [] if int(a.get("id", 0)) == angle_id), (pack.get("angles") or [{}])[0])
    meta = {
        "title": pack.get("title", ""),
        "angle_label": f"{angle.get('id')} · {angle.get('title') or angle.get('key')}",
        "model": model_name,
    }
    path = save_draft(root, str(pack.get("event_id")), text, result, meta)
    console.print(f"초안 · {str(pack.get('event_id'))} · {model_name} · {len(text)}자 · {path.relative_to(root)}")
    console.print(format_report(result))
    section = draft_section(model_pack, rubric_cfg, state)
    console.print(f"   루브릭 셋팅 · {section['genre_label']} · 체크 {len(section['checked_subcriteria'])}개 · 통과 {section['pass_threshold']:.1f}")
    return 0 if result["verdict"] == "PASS" else 0


def cmd_draft(args) -> int:
    root = _root(args)
    store = _store(root, args.state_dir)
    pack = _pack_for(root, store, args.event_id, args)
    if not pack:
        return 2
    return _run_draft(root, store, pack, args)


def cmd_force(args) -> int:
    root = _root(args)
    store = _store(root, args.state_dir)
    ws = Workspace(root, store)
    event = ws.article(args.event_id)
    if event is None:
        console.print(f"이벤트 {args.event_id} 를 data/ 에서 찾지 못했습니다.")
        return 2
    try:
        cfg = load_effective(root, args.preset)
    except ConfigError as exc:
        console.print(f"설정 오류: {exc}")
        return 2
    info = force_select(root, store, event, cfg)
    pack = info["pack"]
    console.print(f"임의 선별 · {info['event_id']} · verified {info['verified']}건 · {info['pack_path']}")
    for angle in pack.angles:
        console.print(f"   {angle.id}) {angle.title} — {angle.gist}")
    console.print("   4) 내 한 줄 직접 입력")
    console.print(f"   a 승인 · `curator approve {info['event_id']} --angle N` · 되돌리기 `curator undo {info['event_id']}`")
    return 0



# --------------------------------------------------------------- ingest
def cmd_ingest(args) -> int:
    root = _root(args)
    try:
        result = ingest_url(
            root,
            args.url,
            offline=args.offline,
            cookies_path=args.cookies,
            with_audio=not args.no_audio,
            stt=args.stt,
            use_cache=not args.refetch,
        )
    except IngestError as exc:
        console.print(f"수집 오류: {exc}")
        return 2
    console.print(f"수집 · {args.url}")
    console.print(f"   {ingest_summary(result)}")
    if result.title:
        console.print(f"   제목 · {result.title[:100]}")
    if result.body:
        console.print(f"   본문 · {len(result.body)}자 · 발행일 {result.published_at or '(미상)'}")

    if result.status == OFFLINE_CACHE_MISS or not result.body.strip():
        console.print("   → 본문을 붙여 넣어 `curator run` 으로 넘기거나, 온라인에서 한 번 수집해 캐시를 만드세요.")
        return 1 if result.status != "NEEDS_STT" else 0

    tags = [t.strip() for t in (args.tags or "").split(",") if t.strip()] or None
    event = to_event(result, event_id=args.event_id, tags=tags, request_line=args.request_line or "")
    if args.json:
        console.print(json.dumps(event, ensure_ascii=False, indent=2))
    if args.out:
        path = append_event(root, event, args.out)
        console.print(f"   이벤트 · {event['event_id']} · {path.relative_to(root)}")
        console.print(f"   다음 · `curator run --event-id {event['event_id']} --offline`")
    else:
        console.print(f"   이벤트 · {event['event_id']} (저장하지 않음 — --out events_ingested.jsonl 로 저장)")
    return 0



# --------------------------------------------------------------- collect (글감 자동 수집)
def cmd_collect(args) -> int:
    root = _root(args)
    from .ingest import sources as sources_mod

    only = None
    if getattr(args, "source", None):
        only = [s for chunk in args.source for s in str(chunk).split(",") if s.strip()]
    try:
        report = sources_mod.collect(
            root,
            offline=args.offline,
            ai=bool(args.ai),
            limit=args.limit,
            api_key=getattr(args, "api_key", None),
            only=only,
        )
    except sources_mod.SourcesError as exc:
        console.print(f"수집 오류: {exc}")
        return 2

    if args.json:
        console.print(json.dumps(report, ensure_ascii=False, indent=2), soft_wrap=True, markup=False)
        return 0 if report.get("ok") else 1

    s = report["summary"]
    console.print(
        f"글감 수집 · 켜진 출처 {s['sources']}곳 · 읽음 {s['fetched']}건 · "
        f"신규 {s['new']}건 · 중복 {s['duplicates']}건 · 오류 {s['errors']}건"
    )
    for row in report["sources"]:
        bits = [f"{row['name']}", f"읽음 {row['fetched']}", f"신규 {row['new']}", f"중복 {row['duplicates']}"]
        console.print("   " + " · ".join(bits))
        if row.get("error"):
            console.print(f"     ! {row['error']}")
        elif row.get("skipped"):
            console.print(f"     · {row['skipped']}")
    for item in report["new"][:20]:
        console.print(f"   + {item['event_id']} · {item['verdict']} · {str(item['title'])[:70]}")
    if s["new"] == 0:
        console.print("   (새 글감 없음 — 이미 본 글감이거나 출처가 비어 있습니다)")
    if report.get("errors"):
        console.print("   오류 출처는 위 목록의 ! 줄을 확인하세요(다음 실행에서 다시 시도합니다).")
    path = Path(report["path"])
    try:
        console.print(f"저장 · {path.relative_to(root)} ({s['new']}건)")
    except ValueError:
        console.print(f"저장 · {path} ({s['new']}건)")
    if s["ai_judged"]:
        console.print(f"   AI 판정 {s['ai_judged']}건 · 모델 응답 기록은 각 글감의 model_used 에 남습니다")
    else:
        console.print("   다음 · AI 판정은 `--ai` + GOOGLE_API_KEY 로 (기본은 무료 — 수집+1차 검사만)")
    return 0 if report.get("ok") else 1


def _print_presets(root: Path) -> None:
    persona = read_persona(root)
    active = persona.get("preset") or "-"
    for row in list_presets(root):
        mark = "*" if row["name"] == active else " "
        console.print(f"{mark} {row['name']:<22} {row['label']}")
    overrides = [k for k, v in persona.items() if k != "preset" and v not in (None, [], "")]
    if overrides:
        console.print(f"  개인 오버라이드: {', '.join(overrides)}")


def cmd_preset(args) -> int:
    root = _root(args)
    action = args.action or "list"

    if action == "list":
        _print_presets(root)
        return 0

    if action == "use":
        if not args.name:
            console.print("프리셋 이름이 필요합니다: preset use <name>")
            return 2
        try:
            activate_preset(root, args.name)
        except ConfigError as exc:
            console.print(str(exc))
            return 2
        console.print(f"활성 프리셋 · {args.name} (config/persona.yaml 의 preset 한 줄)")
        return 0

    if action == "show":
        name = args.name or read_persona(root).get("preset")
        try:
            data = read_preset(root, str(name))
        except ConfigError as exc:
            console.print(str(exc))
            return 2
        import yaml

        console.print(yaml.safe_dump(data, allow_unicode=True, sort_keys=False).strip())
        return 0

    if action in {"create", "chat", "edit"}:
        brief = " ".join(args.brief or []).strip()
        explicit_name = args.name
        # `preset create "한 줄"` 처럼 이름 없이 부르면 첫 위치 인자가 요청문이 된다
        if action in {"create", "chat"} and explicit_name and not brief:
            brief, explicit_name = explicit_name, None
        asker = (lambda _q: "") if args.yes else (lambda q: _ask(q + " › "))
        if action == "chat" and not brief:
            brief = _ask("한 줄로 무엇을 바꾸거나 만들까요? › ")
        if not brief:
            console.print("한 줄 요청이 필요합니다.")
            return 2
        try:
            if action == "edit" or (action == "chat" and args.edit):
                name = explicit_name or args.edit
                if not name:
                    console.print("수정할 프리셋 이름이 필요합니다: preset edit <name> \"<한 줄>\"")
                    return 2
                result = edit_preset(root, name, brief, offline=args.offline, asker=asker, model_spec=args.model)
                data = result["data"]
                sel = data.get("selection_criteria", {})
                console.print(f"프리셋 수정 · {result['name']} · {result['path'].relative_to(root)}")
                console.print(f"   변경 · {', '.join(result['changed'])}")
                console.print(f"   독자 · {data['audience']} / 톤 · {data['tone']}")
                console.print(
                    f"   선별 · 실패담 필수 {sel.get('require_field_case')}, verified {sel.get('min_verified_facts')}건"
                )
                console.print(f"   각도 · {', '.join(data['angle_styles'])}")
                if result["asked"]:
                    console.print(f"   확인 질문 · {', '.join(result['asked'])}")
            else:
                result = create_preset(
                    root,
                    brief,
                    offline=args.offline,
                    name=explicit_name,
                    label=args.label,
                    asker=asker,
                    model_spec=args.model,
                )
                data = result["data"]
                sel = data.get("selection_criteria", {})
                console.print(f"프리셋 생성 · {result['name']} · {result['path'].relative_to(root)}")
                console.print(f"   독자 · {data['audience']} / 톤 · {data['tone']}")
                console.print(
                    f"   선별 · 실패담 필수 {sel.get('require_field_case')}, verified {sel.get('min_verified_facts')}건"
                )
                console.print(f"   각도 · {', '.join(data['angle_styles'])}")
                if result["asked"]:
                    console.print(f"   확인 질문 · {', '.join(result['asked'])}")
                else:
                    console.print("   한 줄에 필요한 정보가 모두 있어 질문 없이 생성했습니다.")
                console.print("   활성 프리셋으로 지정됨")
        except ConfigError as exc:
            console.print(str(exc))
            return 2
        except Exception as exc:  # NeedsInput 포함
            console.print(f"프리셋 처리 실패: {exc}")
            return 2
        return 0

    console.print(f"알 수 없는 preset 명령: {action}")
    return 2


# --------------------------------------------------------------- parser
def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="curator",
        description="Constitutional Curator · 헌법 기반 전속 칼럼니스트 자료 선별 비서",
    )
    parser.add_argument("--root", help="저장소 루트(기본: 현재 패키지 루트)")
    parser.add_argument("--offline", action="store_true", help="API 키 없이 기준 모델로 실행")
    parser.add_argument("--model", help="provider:model (예: anthropic:claude-sonnet-4-6)")
    sub = parser.add_subparsers(dest="command", required=True)

    # README 예시처럼 서브커맨드 뒤에 `--offline`·`--model` 을 써도 받는다.
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--offline", action="store_true", default=argparse.SUPPRESS,
                        help="API 키 없이 기준 모델로 실행")
    common.add_argument("--model", default=argparse.SUPPRESS, help="provider:model")

    run = sub.add_parser("run", help="이벤트 1건 처리", parents=[common])
    run.add_argument("--event-id", required=True)
    run.add_argument("--preset")
    run.add_argument("--state-dir")
    run.add_argument("--interactive", action="store_true")
    run.add_argument(
        "--run-id", help="실행 기록 id 고정(기본: 실행 시각). 여러 건을 같은 runs/<id>.jsonl 에 이어 쓸 때"
    )
    run.set_defaults(func=cmd_run)

    replay = sub.add_parser("replay", help="5대 시나리오 재생", parents=[common])
    replay.add_argument("--scenario", default="all", help="all | s1 | s2 | s3 | s4 | s5")
    replay.add_argument("--preset")
    replay.add_argument("--interactive", action="store_true")
    replay.add_argument("--keep-state", action="store_true", help="기존 state 를 초기화하지 않음")
    replay.add_argument(
        "--run-id",
        help="실행 기록 id 고정(기본: 실행 시각). 시나리오를 나눠 돌릴 때 같은 runs/<id>.jsonl 에 이어 쓴다",
    )
    replay.set_defaults(func=cmd_replay)

    ap = sub.add_parser("approve", help="재료 팩 승인(근거 바인딩)", parents=[common])
    ap.add_argument("event_id")
    ap.add_argument("--angle", type=int, default=1)
    ap.add_argument("--note")
    ap.add_argument("--no-draft", action="store_true", help="채택 후 초안 자동 작성 건너뛰기")
    ap.add_argument("--preset")
    ap.add_argument("--state-dir")
    ap.set_defaults(func=cmd_approve)

    rj = sub.add_parser("reject", help="거절(기본 단건, --permanent 는 영구)", parents=[common])
    rj.add_argument("event_id")
    rj.add_argument("--permanent", action="store_true")
    rj.add_argument("--reason")
    rj.add_argument("--state-dir")
    rj.set_defaults(func=cmd_reject)

    un = sub.add_parser("undo", help="마지막 승인/거절 되돌리기", parents=[common])
    un.add_argument("event_id")
    un.add_argument("--state-dir")
    un.set_defaults(func=cmd_undo)

    ing = sub.add_parser("ingest", help="URL 한 줄 수집 → 표준 이벤트 JSON", parents=[common])
    ing.add_argument("url")
    ing.add_argument("--cookies", help="Netscape cookies.txt 경로(로그인 벽 대응)")
    ing.add_argument("--no-audio", action="store_true", help="YouTube 무자막일 때 오디오 추출 생략")
    ing.add_argument("--stt", action="store_true", help="무자막 오디오를 Gemini 로 전사해 본문 채우기")
    ing.add_argument("--refetch", action="store_true", help="캐시를 무시하고 다시 가져오기")
    ing.add_argument("--out", default="events_ingested.jsonl", help="이벤트를 덧붙일 JSONL 파일(data/)")
    ing.add_argument("--event-id")
    ing.add_argument("--tags", help="쉼표로 구분한 태그(기본: 본문 키워드 추정)")
    ing.add_argument("--request-line", default="")
    ing.add_argument("--json", action="store_true", help="이벤트 JSON 출력")
    ing.set_defaults(func=cmd_ingest)

    co = sub.add_parser("collect", help="켜 둔 출처(config/sources.yaml)에서 새 글감 자동 수집", parents=[common])
    co.add_argument("--limit", type=int, help="출처당 가져올 최대 건수(기본: sources.yaml 의 limit)")
    co.add_argument("--ai", action="store_true",
                    help="상위 N건을 Gemini 로 판정(무료 한도 보호 — 기본은 수집+1차 검사만)")
    co.add_argument("--source", action="append", help="이 출처 id 만 수집(쉼표 구분, 여러 번 가능)")
    co.add_argument("--api-key", help="Gemini API 키(기본: GOOGLE_API_KEY)")
    co.add_argument("--json", action="store_true", help="수집 보고서 JSON 출력")
    co.set_defaults(func=cmd_collect)

    rb = sub.add_parser("rubric", help="통합 글 평가 루브릭 셋팅(장르·선별/작성 트랙·항목 프롬프트·전체 지침)", parents=[common])
    rb.add_argument("action", nargs="?", default="show",
                    choices=["show", "use", "toggle", "fun", "memo", "prompt", "weights",
                             "promptout", "eval", "reset"])
    rb.add_argument("value", nargs="?", help="장르 키 / 소항목 id / 재미 항목 id / 파일 경로 / 지침 문장")
    rb.add_argument("brief", nargs="*", help="항목별 프롬프트·전체 지침 문장")
    rb.add_argument("--track", choices=["select", "write", "both"],
                    help="어느 트랙에 적용할지(기본 both) — select=선별, write=작성·채점")
    rb.add_argument("--preset")
    rb.set_defaults(func=cmd_rubric)

    rv = sub.add_parser("revise", help="초안함 대화형 수정 — 버전 이력(draft_revisions)", parents=[common])
    rv.add_argument("draft_id", nargs="?", help="초안 id (DR-1 등) · --list 는 생략 가능")
    rv.add_argument("instruction", nargs="*", help="한 줄 수정 지시")
    rv.add_argument("--history", action="store_true", help="버전·지시·응답 목록")
    rv.add_argument("--show", type=int, help="n번 버전 본문")
    rv.add_argument("--copy", type=int, help="n번 버전을 새 버전으로 되살리기")
    rv.add_argument("--list", action="store_true", help="초안함 목록")
    rv.add_argument("--preset")
    rv.set_defaults(func=cmd_revise)

    dr = sub.add_parser("draft", help="재료 팩으로 초안 작성 + 루브릭 채점", parents=[common])
    dr.add_argument("event_id")
    dr.add_argument("--angle", type=int, default=1)
    dr.add_argument("--note", default="")
    dr.add_argument("--genre", choices=list(GENRE_ORDER), help="이번 초안에만 적용할 장르")
    dr.add_argument("--preset")
    dr.add_argument("--state-dir")
    dr.set_defaults(func=cmd_draft)

    fc = sub.add_parser("force", help="침묵(SILENT) 글에 임의 선별 — 각도·질문 직접 열기", parents=[common])
    fc.add_argument("event_id")
    fc.add_argument("--preset")
    fc.add_argument("--state-dir")
    fc.set_defaults(func=cmd_force)

    preset = sub.add_parser("preset", help="프리셋 목록/선택/보기/생성/수정", parents=[common])
    preset.add_argument("action", nargs="?", default="list", choices=["list", "use", "show", "create", "edit", "chat"])
    preset.add_argument("name", nargs="?", help="프리셋 이름 (use/show/edit)")
    preset.add_argument("brief", nargs="*", help="한 줄 요청 (create/edit/chat)")
    preset.add_argument("--edit", help="preset chat 에서 수정 대상")
    preset.add_argument("--label")
    preset.add_argument("--yes", action="store_true", help="부족 항목을 기본값으로 채움")
    preset.set_defaults(func=cmd_preset)
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if getattr(args, "root", None) is None:
        args.root = str(ROOT)
    return int(args.func(args) or 0)


if __name__ == "__main__":
    sys.exit(main())
