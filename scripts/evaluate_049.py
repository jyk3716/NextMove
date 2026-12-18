"""E20: compare evidence candidates only. No personal DB, action prompt or model retries."""

import argparse
import copy
import secrets
from datetime import datetime
from time import perf_counter_ns

from scripts import evaluate_047 as prior
from scripts.inference_timing import elapsed_ms, timed_request
from service import board, clarify
from service import evidence_search as search
from service.evaluation import save, signature

# Diagnostic labels for questions, separate from the frozen action dataset.
TARGETS = {
    "R04": ["schedule"],
    "R05": ["schedule", "career"],
    "R07": ["schedule", "course", "experience"],
    "R13": ["proof"],
    "R14": ["school_scope"],
}
LIMIT = 5
REQUESTS = "ad31106f36801c9421ece429fba86ea2e19ec3c10dec74afa567a1c5be3b8c48"


def hypothetical(case, value):
    item = copy.deepcopy(case["item"])
    state = {"items": [item], "profile": case["profile"], "logs": []}
    answers = {q["key"]: "yes" for q in clarify.questions(item)}
    answers[next(iter(answers))] = value
    board.mutate(
        state,
        "clarify",
        {"id": item["id"], "stamp": item["stamp"], "answers": answers},
        datetime.fromisoformat(case["annotation"]["at"]),
        "demo",
    )
    return {"decision": item["decision"], "approval": item["approval"]}


def score(key, hits):
    expected, actual = set(TARGETS[key]), set(hits)
    return {
        "matched": sorted(expected & actual),
        "missing": sorted(expected - actual),
        "extra": sorted(actual - expected),
        "exact": actual == expected,
    }


def summarize(rows, live):
    if [r["id"] for r in rows] != list(TARGETS):
        raise ValueError("선별 공고 누락 또는 순서 변경")

    def group(name):
        return {
            "exact": sum(r[name]["exact"] for r in rows),
            **{
                k: sum(len(r[name][k]) for r in rows)
                for k in ("matched", "missing", "extra")
            },
        }

    result = {
        "rule": group("rule"),
        "target_count": sum(map(len, TARGETS.values())),
        "cases": len(rows),
    }
    if live:
        result.update(
            model=group("model"),
            combined=group("combined"),
            new_matches=sum(len(r["new_matches"]) for r in rows),
            rejected=sum(len(r["rejected"]) for r in rows),
            timing=prior.control.totals(rows),
        )
    return result


def run(*, live=False, folder=prior.RESULTS):
    cases, ref = prior.inputs()
    if [k for k, c in cases.items() if c["item"]["decision"] == "DEFER"] != list(
        TARGETS
    ):
        raise ValueError("보류 표본 변경")
    sources = {k: cases[k]["item"]["source"] for k in TARGETS}
    hashes = {k: signature(search.payload(v)) for k, v in sources.items()}
    now = board.clock()
    folder.mkdir(parents=True, exist_ok=True)
    prefix = "EVIDENCE" if live else "EVIDENCE_CHECK"
    path = folder / f"{prefix}_{now:%Y%m%d_%H%M%S}_{secrets.token_hex(4)}.json"
    files = (
        "scripts/evaluate_049.py",
        "service/evidence_search.py",
        "scripts/evaluate_047.py",
        "evaluation/experiments/context_046.py",
    )
    report = {
        "version": "0.4.9",
        "experiment": "E20",
        "started": now.isoformat(),
        "mode": "local_qwen" if live else "offline",
        "model": "qwen3:4b",
        "digest": ref["digest"],
        "engine_sha256": prior.control.ENGINE,
        "dataset_version": "1.0.0",
        "dataset_sha256": prior.base.MANIFEST,
        "request_hashes": hashes,
        "source_sha256": {f: prior.base.sha(board.ROOT / f) for f in files},
        "options": search.OPTIONS,
        "think": False,
        "targets": TARGETS,
        "limit": LIMIT,
        "calls": 0,
        "complete": False,
        "rows": [],
    }
    start = perf_counter_ns()
    save(path, report)
    print("NextMove v0.4.9 · E20 · 개인 DB 미사용", path, flush=True)
    try:
        if len(hashes) != LIMIT or signature(hashes) != REQUESTS:
            raise ValueError("근거 탐색 요청 변경 · 전송 중단")
        report["baseline_matches"] = sum(
            c["item"]["decision"] == c["expected"]["action"] for c in cases.values()
        )
        if report["baseline_matches"] != 14:
            raise ValueError("기존 정책 회귀")
        for key, source in sources.items():
            c = cases[key]
            hits = clarify.matches(source)
            branches = {k: hypothetical(c, k) for k in ("unknown", "no", "yes")}
            row = {
                "id": key,
                "rule_hits": hits,
                "rule": score(key, hits),
                "hypothetical": branches,
            }
            report["rows"].append(row)
            if branches != {
                "unknown": {"decision": "DEFER", "approval": "none"},
                "no": {"decision": "SILENT", "approval": "none"},
                "yes": {"decision": "RECOMMEND", "approval": "pending"},
            }:
                raise ValueError("가상 답변 분기 오류")
            print(key, "규칙", list(hits), "· 가상 응답 세 분기 통과", flush=True)
        if live:
            from nextmove.local_model import request

            for i, row in enumerate(report["rows"], 1):
                key = row["id"]
                source = sources[key]
                body = search.payload(source)
                if signature(body) != hashes[key] or report["calls"] >= LIMIT:
                    raise ValueError("추가 요청 또는 입력 변경")
                if prior.base.agent.available() != ref["digest"]:
                    raise RuntimeError("기준 모델 연결 또는 해시 오류")
                print(f"{i}/{LIMIT} · {key} · 원문 근거 탐색", flush=True)
                report["calls"] += 1
                timing = row["timing"] = {}
                save(path, report)
                began = perf_counter_ns()
                try:
                    raw = timed_request(request, "/api/chat", body, timing)
                    row["response_hash"] = signature(raw.get("message"))
                    found = search.inspect(source, raw)
                finally:
                    timing["stage_ms"] = elapsed_ms(began)
                model = score(key, found["hits"])
                row.update(
                    model=model,
                    model_hits=found["hits"],
                    rejected=found["rejected"],
                    combined=score(key, row["rule_hits"] | found["hits"]),
                    new_matches=sorted(set(model["matched"]) - set(row["rule_hits"])),
                )
                print("모델", model, "인용 제외", found["rejected"], flush=True)
                save(path, report)
            if (
                report["calls"] != LIMIT
                or prior.base.agent.available() != ref["digest"]
            ):
                raise RuntimeError("종료 시 호출 수 또는 모델 해시 불일치")
        report["summary"] = summarize(report["rows"], live)
        report["complete"] = True
        print("기존 정책 14/14 · 실제 호출", report["calls"], "·", report["summary"])
    except (Exception, KeyboardInterrupt) as exc:
        report["error"] = type(exc).__name__
        print("미완료 기록", path, flush=True)
        raise
    finally:
        report.update(finished=board.clock().isoformat(), elapsed_ms=elapsed_ms(start))
        save(path, report)
    print("결과", path)
    return report, path


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run", action="store_true", help="원문 근거 탐색 최대 5회")
    run(live=parser.parse_args().run)
