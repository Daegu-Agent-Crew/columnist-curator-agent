#!/usr/bin/env python3
"""원본 mini_app/app.py 의 기발행 유사도 함수를 그대로 실행해 Android 대조용 기대값을 만든다.

- flask·requests 는 가짜 모듈로 막고, app.py 를 material_routes 설치 직전까지 실행한다(네트워크·DB 쓰기 없음).
- 결과는 표준 출력 JSON. `--write` 면 app/src/test/js/fixtures/similarity-golden.json 에 쓴다.
- 사용: python3 android/scripts/similarity-golden.py [--write]
"""
from __future__ import annotations

import json
import os
import sqlite3
import sys
import types

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, "..", ".."))
FIXTURE = os.path.join(HERE, "..", "app", "src", "test", "js", "fixtures", "similarity-golden.json")


def load_original() -> dict:
    flask = types.ModuleType("flask")

    class Flask:
        def __init__(self, *a, **k):
            pass

        def __getattr__(self, name):
            return lambda *a, **k: (lambda fn: fn)

    flask.Flask, flask.jsonify, flask.request = Flask, (lambda *a, **k: None), None
    sys.modules.setdefault("flask", flask)
    sys.modules.setdefault("requests", types.ModuleType("requests"))
    path = os.path.join(ROOT, "mini_app", "app.py")
    src = open(path, encoding="utf-8").read()
    cut = src.index("from mini_app.material_routes import install_material_routes")
    ns = {"__name__": "mini_app_original", "__file__": path}
    exec(compile(src[:cut], path, "exec"), ns)
    return ns


def read_jsonl(path: str) -> list[dict]:
    with open(path, encoding="utf-8") as fh:
        return [json.loads(line) for line in fh if line.strip()]


TEXTS = [
    "", " ", "AI 통제는, 프롬프트가 아니라 구조다!", "가", "가나", "가나다", "ABC def", "a",
    "구조적인 통제가 필요하다", "AI에서는 안전에게서 배운다라고는", "①②③ 숫자 ²³", "𝐀𝐁𝐂 수학 글자",
    "탭\t줄\n바꿈\x1c구분\x85다음　전각﻿끝", "  앞뒤   공백  ", "İstanbul ÉCOLE straße",
    "é 결합 문자", "___ 밑줄_단어 __", "12 34 5678", "😀 이모지만 😀", "ΑΣ ΑΣΑ 그리스",
]

PAIRS = [
    ("구조적 통제", "구조적 통제"), ("구조적 통제", "커피 원두"), ("", "구조"), ("구조", ""),
    ("가", "가"), ("가나", "가나다"), ("AI 통제", "ai 통제"), ("말이 아니라 구조로 통제", "구조로 통제해야 하는 이유"),
    ("METR RCT 결과 개발자 19% 느려짐", "개발자 생산성 측정 RCT에서 19% 감소"), ("!!!", "???"), ("😀", "😀"),
    ("𝐀𝐁 수학", "𝐀𝐁 수학"), ("탭\t구분", "탭 구분"), ("\x1c구분", "구분"),
]


def article_cases(ledger: list[dict]) -> list[dict]:
    first = ledger[0]
    return [
        {"article": {"title": first["title"], "tags": first["tags"]}, "entry": first, "threshold": 2},
        {"article": {"title": "커피 원두 고르는 법", "tags": ["coffee"]}, "entry": first, "threshold": 2},
        {"article": {"title": "", "tags": []}, "entry": {"id": "E", "title": ""}, "threshold": 2},
        {"article": {"title": "구조", "tags": ["a", "b"]}, "entry": {"id": "E", "title": "구조", "tags": ["b", "a"]}, "threshold": 0},
        {"article": {"title": "구조", "tags": ["a", "a", "b"]}, "entry": {"id": "E", "title": "다른 말", "tags": ["a"]}, "threshold": 1},
        {"article": {"title": "새 각도", "tags": ["ai_control", "structure"]}, "entry": first, "threshold": 3},
        {"article": {"title": "x", "claims": [{"text": "주장 하나"}, "주장 둘"], "thesis": "논지", "summary": "요약"},
         "entry": {"id": "E", "title": "y", "thesis": "", "covered_claims": ["주장 하나", "주장 둘"]}, "threshold": 2},
        {"article": {"title": "제목만"}, "entry": {"id": "E", "title": "제목만", "thesis": "", "covered_claims": []}, "threshold": 2},
        {"article": {"title": "Tag Case", "tags": ["AI", "ai"]}, "entry": {"id": "E", "title": "tag case", "tags": ["ai"]}, "threshold": 1},
    ]


def gate_cases(ns: dict, ledger_rows: list[dict], events: list[dict]) -> list[dict]:
    out = []
    probes = [{"title": e.get("title", ""), "body": e.get("body", "")} for e in events]
    probes += [
        {"title": ledger_rows[0]["title"], "body": "완전히 다른 내용의 본문입니다. 커피와 빵."},
        {"title": ledger_rows[0]["title"] + "!", "body": "제목 문장부호만 다른 경우"},
        {"title": "커피 원두를 고르는 다섯 가지 방법", "body": "로스팅 날짜와 산지를 확인한다."},
        {"title": "", "body": ""},
        {"title": "봄날의 기록!", "body": "회의록 정리 방법과 일정표 공유 규칙."},
        {"title": "프롬프트 통제", "body": "x" * 9000 + " 프롬프트 안전 측정"},
    ]
    conn = sqlite3.connect(":memory:")
    conn.execute("CREATE TABLE published_posts (target TEXT PRIMARY KEY, draft_id TEXT, title TEXT, summary TEXT, "
                 "source_url TEXT, tags_json TEXT, published_at TEXT, url TEXT, record_json TEXT)")
    for row in ledger_rows:
        conn.execute("INSERT INTO published_posts VALUES (?,?,?,?,?,?,?,?,?)",
                     (row["target"], row["draft_id"], row["title"], row["summary"], row["source_url"],
                      json.dumps(row["tags"], ensure_ascii=False), row["published_at"], "", "{}"))
    for threshold in (2, 1):
        for probe in probes:
            title, body = probe["title"], probe["body"][:8000]
            event = {"title": title, "body": body, "tags": ns["derive_tags"](f"{title}\n{body}")}
            ledger = ns["publication_ledger"](conn, title)
            eff = {"banned_phrases": [], "angle_styles": ["core_claim"], "rejected_keywords": [],
                   "selection_criteria": {"duplicate_tag_threshold": threshold, "require_concrete_evidence": False}}
            gate = ns["phase1_gate"](event, eff, {}, ledger, {"rejected_angles": {}})
            # 이 대조는 3단계(기발행 원장)만 본다. 4~6단계(린트) 결과는 Android core.preFilter 가 따로 맡는다.
            ledger_verdict = gate["verdict"] == "SILENT_DUPLICATE"
            out.append({
                "title": probe["title"], "body": probe["body"], "threshold": threshold,
                "ledger_ids": [e["draft_id"] for e in ledger],
                "blocked": ledger_verdict,
                "reason": gate["reason"] if ledger_verdict else "",
                "detail": gate["detail"] if ledger_verdict else {"boundary": gate["detail"].get("boundary", [])},
            })
    return out


def main() -> None:
    ns = load_original()
    ledger = read_jsonl(os.path.join(ROOT, "data", "published_ledger.jsonl"))
    events = read_jsonl(os.path.join(ROOT, "data", "events_sample.jsonl"))
    # 원본 published_posts 행 모양(요약 = 본문 앞 400자). draft_id 를 Android slug 로 쓴다.
    ledger_rows = [{
        "target": f"repo:main:docs/posts/{e['id']}.md", "draft_id": f"2026-12-{10 + i:02d}-{e['id'].lower()}",
        "title": e["title"], "summary": " ".join([e.get("thesis", "")] + list(e.get("covered_claims") or []))[:400],
        "source_url": "", "tags": e.get("tags") or [], "published_at": e.get("published_at", ""),
    } for i, e in enumerate(ledger)]
    # 문장 유사도는 낮지만 제목이 같은 경우(원본 3단계의 ledger_title 대체 경로)를 보려는 합성 행.
    ledger_rows.append({"target": "repo:main:docs/posts/plain.md", "draft_id": "2026-12-20-plain", "title": "봄날의 기록",
                        "summary": "벚꽃 사진 여러 장과 산책 메모를 모았다.", "source_url": "https://example.com/spring",
                        "tags": [], "published_at": "2026-12-20"})
    ns_id = {("POST-" + __import__("hashlib").sha256(r["target"].encode()).hexdigest()[:12]): r["draft_id"] for r in ledger_rows}
    golden = {
        "source": "mini_app/app.py (_sim_norm·_sim_tokens·_sim_text·similarity_match·ledger_similarity·similarity_reason·derive_tags·publication_ledger·phase1_gate 3단계)",
        "norm": [{"text": t, "norm": ns["_sim_norm"](t), "tokens": sorted(ns["_sim_tokens"](t))} for t in TEXTS],
        "text": [{"a": a, "b": b, "score": ns["_sim_text"](a, b)} for a, b in PAIRS],
        "match": [dict(c, result=ns["similarity_match"](c["article"], c["entry"], c["threshold"]),
                       reason=ns["similarity_reason"](ns["similarity_match"](c["article"], c["entry"], c["threshold"])))
                  for c in article_cases(ledger)],
        "ranking": [{"article": {"title": e["title"], "tags": ns["derive_tags"](e["title"] + "\n" + e.get("body", ""))},
                     "rows": ns["ledger_similarity"]({"title": e["title"], "tags": ns["derive_tags"](e["title"] + "\n" + e.get("body", ""))}, ledger, 2)}
                    for e in events],
        "ledger": ledger,
        "publications": ledger_rows,
        "post_ids": ns_id,
        "gate": gate_cases(ns, ledger_rows, events),
        # 정확한 반값(1/128·1/8 의 홀수배)은 Python 이 짝수 쪽으로 반올림한다.
        "rounding": [{"x": x, "r6": round(x, 6), "f2": f"{x:.2f}"}
                     for x in [1 / 128, 3 / 128, 5 / 128, 0.125, 0.375, 0.625, 0.875, 0.1234565, 0.42, 2 / 3, 0.0]],
        "summary": [{"body": b, "summary": __import__("re").sub(r"\s+", " ", b).strip()[:400]}
                    for b in ["  첫 줄\n\n둘째\t줄  ", "가" * 500, "\x1c앞\x85뒤　", "😀" * 401, ""]],
    }
    text = json.dumps(golden, ensure_ascii=False, indent=1, sort_keys=True) + "\n"
    if "--write" in sys.argv:
        os.makedirs(os.path.dirname(FIXTURE), exist_ok=True)
        with open(FIXTURE, "w", encoding="utf-8") as fh:
            fh.write(text)
    else:
        sys.stdout.write(text)


if __name__ == "__main__":
    main()
