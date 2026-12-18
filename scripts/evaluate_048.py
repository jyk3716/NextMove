"""E19. Paired review of fourteen fixed dossiers, no extractions or personal data."""

import argparse
import json
import secrets
from datetime import datetime
from pathlib import Path
from time import perf_counter_ns
from unittest.mock import patch

from scripts import evaluate_047 as prior
from scripts.checks import audit_guard
from scripts.inference_timing import elapsed_ms, timed_request
from service import structured_review as structured
from service.evaluation import save, signature

base, control = prior.base, prior.control
LIMIT = 28
OPTIONS = {"temperature": 0, "seed": 42, "num_ctx": 6144, "num_predict": 384}
B_HASH = "5c6629ac731b38c116619a58020f0d822d0871dbe1a28651a3ce1d4cb59ec702"


def schedule(cases):
    return [
        {"id": k, "condition": arm, "stage": "review", "num_ctx": 6144}
        for i, k in enumerate(cases)
        for arm in ("AB" if i % 2 == 0 else "BA")
    ]


def invoke(case, arm, digest):
    if arm == "A":
        return control.invoke(case, "review", digest)
    return structured.review(
        case["item"],
        case["profile"],
        digest,
        instant=datetime.fromisoformat(case["annotation"]["at"]),
    )


def prepare(cases, digest):
    """Build both requests through the real agents with HTTP disabled."""
    from nextmove import local_model

    hashes = {}
    for key, c in cases.items():
        pair = {}
        for arm in "AB":
            sample = {"proposed_action": "DEFER", "checklist": []}
            if arm == "A":
                sample["rationale"] = "사전 검사"
            else:
                sample.update(
                    reason_code="ELIGIBILITY_UNCONFIRMED",
                    failed_rules=[],
                    unknown_rules=[],
                    matched_topics=[],
                )
            reply = {
                "model": "qwen3:4b",
                "done": True,
                "message": {"content": json.dumps(sample)},
            }
            with patch.object(local_model, "request", return_value=reply) as stub:
                invoke(c, arm, digest)
            if stub.call_count != 1:
                raise ValueError("사전 검사 요청 수 불일치")
            endpoint, body = stub.call_args.args
            if (
                endpoint != "/api/chat"
                or body["options"] != OPTIONS
                or body["think"] is not False
            ):
                raise ValueError("생성 설정 불일치")
            pair[arm] = body
        if (
            control.baseline_hash(pair["A"], "review") != c["review_hash"]
            or pair["A"]["messages"][-1] != pair["B"]["messages"][-1]
        ):
            raise ValueError(f"{key} 기준 요청 또는 공고 입력 변경")
        hashes[key] = {arm: signature(body) for arm, body in pair.items()}
    return hashes


def score(case, arm, out):
    if arm == "A":
        return prior.score(case, out)
    audit = structured.inspect_review(case["item"], case["profile"], out)
    expected = case["expected"]["action"]
    return {
        "action": out["proposed_action"],
        "expected": expected,
        "correct": out["proposed_action"] == expected,
        "guard": audit,
        "proposal": out,
        "verified_message": case["item"]["message"],
    }


def measure(row, case, report, path):
    from nextmove import local_model

    send = local_model.request
    metrics = row["timing"] = {}
    arm = row["condition"]

    def guard(endpoint, body):
        if endpoint != "/api/chat" or "request_hash" in row or report["calls"] >= LIMIT:
            raise RuntimeError("추가 요청 차단")
        actual = signature(body)
        if actual != report["request_hashes"][row["id"]][arm]:
            raise RuntimeError("통제 요청 변경")
        row["request_hash"] = actual
        report["calls"] += 1
        save(path, report)
        reply = timed_request(send, endpoint, body, metrics)
        row["done_reason"] = reply.get("done_reason")
        if (
            not reply.get("done")
            or reply.get("model") != report["model"]
            or row["done_reason"] == "length"
        ):
            raise RuntimeError("불완전 응답 또는 모델 불일치")
        row["response_hash"] = signature(json.loads(reply["message"]["content"]))
        return reply

    start = perf_counter_ns()
    try:
        if base.agent.available() != report["digest"]:
            raise RuntimeError("모델 해시 불일치")
        with patch.object(local_model, "request", side_effect=guard):
            out = invoke(case, arm, report["digest"])
        if "response_hash" not in row:
            raise RuntimeError("응답 누락")
    finally:
        metrics["stage_ms"] = elapsed_ms(start)
    row["result"] = score(case, arm, out)


def summarize(rows, cases):
    if len(rows) != LIMIT or any(
        any(row.get(k) != v for k, v in job.items())
        for row, job in zip(rows, schedule(cases), strict=True)
    ):
        raise ValueError("완료된 14쌍만 비교할 수 있습니다.")
    stats = {}
    results = {}
    for arm in "AB":
        group = [r for r in rows if r["condition"] == arm]
        results[arm] = {r["id"]: r["result"] for r in group}
        values = results[arm].values()
        stats[arm] = {
            **prior.summarize(group),
            "timing": control.totals(group),
            "blocked_recommendations": [
                k
                for k, r in results[arm].items()
                if r["expected"] == "RECOMMEND" and r["guard"]["blocked"]
            ],
            "blocked_when_correct": sum(
                r["guard"]["blocked"] and r["correct"] for r in values
            ),
        }
        if arm == "B":
            stats[arm].update(
                evidence_exact=sum(r["guard"]["evidence"] == "exact" for r in values),
                field_matches={
                    k: sum(k not in r["guard"]["flags"] for r in values)
                    for k in (
                        "reason_code",
                        "failed_rules",
                        "unknown_rules",
                        "matched_topics",
                    )
                },
                checklist_matches=sum(r["guard"]["checklist_ok"] for r in values),
            )
    a, b = stats["A"], stats["B"]
    stats["timing_B_minus_A"] = control.difference(b["timing"], a["timing"])
    stats["changes"] = {
        key: [
            k
            for k in cases
            if results["A"][k]["correct"] != flag and results["B"][k]["correct"] == flag
        ]
        for key, flag in (("improved", True), ("regressed", False))
    }
    stats["criteria_met"] = (
        b["matches"] >= a["matches"]
        and b["false_positive"] < a["false_positive"]
        and not b["missed"]
        and not b["blocked_recommendations"]
        and b["evidence_exact"] == 14
    )
    return stats


def run(*, live=False, folder=prior.RESULTS, reference_dir=None):
    cases, ref = prior.inputs()
    now = base.board.clock()
    folder.mkdir(parents=True, exist_ok=True)
    prefix = "STRUCT" if live else "STRUCT_CHECK"
    path = folder / f"{prefix}_{now:%Y%m%d_%H%M%S}_{secrets.token_hex(4)}.json"
    files = (
        "scripts/evaluate_048.py",
        "scripts/evaluate_047.py",
        "scripts/checks/audit_guard.py",
        "evaluation/experiments/context_046.py",
        "service/structured_review.py",
        "service/review_guard.py",
        "service/app.py",
    )
    report = {
        "version": "0.4.8",
        "experiment": "E19",
        "mode": "local_qwen" if live else "offline",
        "model": "qwen3:4b",
        "digest": ref["digest"],
        "engine_sha256": control.ENGINE,
        "dataset_version": "1.0.0",
        "dataset_sha256": base.MANIFEST,
        "started": now.isoformat(),
        "source_sha256": {f: base.sha(base.ROOT / f) for f in files},
        "options": OPTIONS,
        "think": False,
        "prompt_hashes": {
            "A": signature(base.agent.LOCAL_PROMPT),
            "B": signature(structured.PROMPT),
        },
        "schedule": schedule(cases),
        "limit": LIMIT,
        "calls": 0,
        "complete": False,
        "rows": [],
    }
    print("NextMove v0.4.8 · E19 · 개인 DB 미사용 ·", path, flush=True)
    start = perf_counter_ns()
    save(path, report)
    try:
        if not live:
            report["audit"] = audit_guard.replay(reference_dir or folder)
            for label in ("E16", "E14"):
                data = report["audit"].get(label)
                if data:
                    print(
                        label,
                        "정상 차단",
                        len(data["blocked_clean"]),
                        "/",
                        len(data["clean"]),
                        "오류 통과",
                        data["wrong_pass"],
                    )
                else:
                    print(label, "원본 없음 · 정상 차단 미평가")
            print(
                "A 서술형 / B 구조화 · AB·BA 교대 · 14쌍 · 실측 최대 28회 · 현재 호출 0회"
            )
        else:
            if base.agent.available() != ref["digest"]:
                raise RuntimeError("기준 모델 필요 · 생성 요청 0회")
            hashes = report["request_hashes"] = prepare(cases, ref["digest"])
            if signature({k: v["B"] for k, v in hashes.items()}) != B_HASH:
                raise ValueError("구조화 요청 기준 변경 · 생성 요청 0회")
            for i, job in enumerate(report["schedule"], 1):
                row = dict(job)
                report["rows"].append(row)
                print(f"{i}/{LIMIT} · {row['id']} · {row['condition']}", flush=True)
                measure(row, cases[row["id"]], report, path)
                r = row["result"]
                print(
                    "제안",
                    r["action"],
                    "기대",
                    r["expected"],
                    "근거",
                    r["guard"]["evidence"],
                    flush=True,
                )
                save(path, report)
            if report["calls"] != LIMIT or base.agent.available() != ref["digest"]:
                raise RuntimeError("모델 또는 호출 수 변경")
            summary = report["summary"] = summarize(report["rows"], cases)
            for arm in "AB":
                prior.display(arm, summary[arm])
                print("검토 합계(ms)", summary[arm]["timing"]["stage_ms"])
            print(
                "B 근거 일치",
                summary["B"]["evidence_exact"],
                "/14 · 기준 충족",
                summary["criteria_met"],
            )
        report["complete"] = True
    except (Exception, KeyboardInterrupt) as exc:
        report["error"] = type(exc).__name__
        print("중단 · 미완료", path, flush=True)
        raise
    finally:
        report.update(
            finished=base.board.clock().isoformat(), elapsed_ms=elapsed_ms(start)
        )
        save(path, report)
    print("결과", path)
    return report, path


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--run", action="store_true", help="14쌍 독립 검토만 실측")
    mode.add_argument("--reference-dir", type=Path, help="E14·E16 전체 실측 원본 폴더")
    args = parser.parse_args()
    run(live=args.run, reference_dir=args.reference_dir)
