"""CLI.

    python -m src.cli replay --scenario all --offline
    python -m src.cli run --event-id EV-1001 --offline --interactive
    python -m src.cli preset list | use <name> | show <name> | create "<한 줄>" | edit <name> "<한 줄>" | chat
    python -m src.cli approve <id> [--angle N] / reject <id> [--permanent] / undo <id>

출력은 최소한으로 유지한다. 상태 배지 한 줄, 각도 3줄, 그리고 대화형 한 줄 프롬프트가 전부다.
"""

from __future__ import annotations

import argparse
import shutil
import sys
import tempfile
from pathlib import Path

from rich.console import Console

from .agent.provider import ProviderError, get_provider
from .approval import ApprovalError, approve, reject, undo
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
from .gates.pre_filter import run_pre_filter
from .pack import find_pack
from .pipeline import Context, EventResult, badge, process_event
from .preset_wizard import create_preset, edit_preset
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

    run = sub.add_parser("run", help="이벤트 1건 처리")
    run.add_argument("--event-id", required=True)
    run.add_argument("--preset")
    run.add_argument("--state-dir")
    run.add_argument("--interactive", action="store_true")
    run.add_argument(
        "--run-id", help="실행 기록 id 고정(기본: 실행 시각). 여러 건을 같은 runs/<id>.jsonl 에 이어 쓸 때"
    )
    run.set_defaults(func=cmd_run)

    replay = sub.add_parser("replay", help="5대 시나리오 재생")
    replay.add_argument("--scenario", default="all", help="all | s1 | s2 | s3 | s4 | s5")
    replay.add_argument("--preset")
    replay.add_argument("--interactive", action="store_true")
    replay.add_argument("--keep-state", action="store_true", help="기존 state 를 초기화하지 않음")
    replay.add_argument(
        "--run-id",
        help="실행 기록 id 고정(기본: 실행 시각). 시나리오를 나눠 돌릴 때 같은 runs/<id>.jsonl 에 이어 쓴다",
    )
    replay.set_defaults(func=cmd_replay)

    ap = sub.add_parser("approve", help="재료 팩 승인(근거 바인딩)")
    ap.add_argument("event_id")
    ap.add_argument("--angle", type=int, default=1)
    ap.add_argument("--note")
    ap.add_argument("--state-dir")
    ap.set_defaults(func=cmd_approve)

    rj = sub.add_parser("reject", help="거절(기본 단건, --permanent 는 영구)")
    rj.add_argument("event_id")
    rj.add_argument("--permanent", action="store_true")
    rj.add_argument("--reason")
    rj.add_argument("--state-dir")
    rj.set_defaults(func=cmd_reject)

    un = sub.add_parser("undo", help="마지막 승인/거절 되돌리기")
    un.add_argument("event_id")
    un.add_argument("--state-dir")
    un.set_defaults(func=cmd_undo)

    preset = sub.add_parser("preset", help="프리셋 목록/선택/보기/생성/수정")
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
