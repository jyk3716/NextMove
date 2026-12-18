"""E15. Match v0.4.5 inputs across four schedules. Offline unless --run is passed."""

import argparse
import json
import secrets
import sys
from datetime import datetime
from pathlib import Path
from time import perf_counter_ns
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from scripts import evaluate_046 as base
from scripts.inference_timing import elapsed_ms, timed_request
from service.evaluation import save, signature

VERSION = "0.4.6"
REFERENCE_ENGINE = "857f6fb25f03866716fc99be931bf9a65f841ead362a433f311cb83bcd5d5f89"
# Service B. E15 reproduces legacy contexts only on its own transport.
ENGINE_046 = "eec4d399cfd79247adc6375e47e1e1dac5e2b0a1eea0016fa5dcdf3bffe0cd7e"
# E20 adds user-confirmed notice answers. Original request hashes stay pinned.
ENGINE = "efc8e5ad36af9aa9028c3dd5a2a23432f932a37ea40cc5aab9d7f8dac218a220"
# Request hashes only, from the verified E14 run. No personal or raw model data.
REVIEW_HASH = {
    "R03": "1e87cd9511c28fa3d040fbbdf3f5ef9b51a394c16f42de8b4dcf27f307ee16c9",
    "R07": "7af1b65af09ebe7977d2b4eeced7268f17e71d7630bf41af065584d3f0886b67",
    "R11": "3dc09afcacd17ca769d5cc802334c119a4b7eed636c8ac281b4611464b78008e",
}
STAGES = ("extract", "review")
LIMIT = 24
CONDITIONS = {
    "A": ("interleaved", 4096),
    "B": ("interleaved", 6144),
    "C": ("grouped", 4096),
    "D": ("grouped", 6144),
}


def schedule(order):
    if sorted(order) != sorted(CONDITIONS):
        raise ValueError("A, B, C, D를 각각 한 번씩 지정하세요.")
    jobs = []
    for label in order:
        style, review_ctx = CONDITIONS[label]
        pairs = [(k, s) for k in REVIEW_HASH for s in STAGES]
        if style == "grouped":
            pairs.sort(key=lambda pair: STAGES.index(pair[1]))
        for i, (k, stage) in enumerate(pairs, 1):
            ctx = 6144 if stage == "extract" else review_ctx
            prev = jobs[-1] if jobs else None
            jobs.append(
                {
                    "condition": label,
                    "position": i,
                    "id": k,
                    "stage": stage,
                    "num_ctx": ctx,
                    "previous_stage": prev["stage"] if prev else None,
                    "previous_ctx": prev["num_ctx"] if prev else None,
                }
            )
    return jobs


def inputs():
    data, recorded = base.fixtures()
    if signature({n: base.sha(ROOT / n) for n in base.SOURCE_FILES}) != ENGINE:
        raise ValueError("E15 실험용 서비스 소스가 변경됐어요. 비교를 중단합니다.")
    profile = {
        **base.board.profile({**data["profile"], **base.EXTRA_PROFILE}),
        "version": 1,
    }
    cases = {}
    for o, old in zip(data["notices"], recorded["rows"], strict=True):
        k = o["id"]
        if k not in REVIEW_HASH:
            continue
        a = data["annotations"][k]
        manual = {**a, **base.academic(base.source(o))}
        # Deliberately independent of extraction. Same fields and instant as VERIFY_045.
        cases[k] = {
            "notice": o,
            "annotation": a,
            "profile": profile,
            "item": base.assess(o, a, manual, profile),
            "expected": data["expected"][k],
            "extract_hash": old["extract_hash"],
            "review_hash": REVIEW_HASH[k],
            "sample": old["extract"]["diagnostics"]["raw"],
        }
    if set(cases) != set(REVIEW_HASH):
        raise ValueError("평가 공고가 누락됐어요.")
    return cases, recorded["digest"]


def invoke(case, stage, digest):
    if stage == "extract":
        return base.agent.extract(base.source(case["notice"]), diagnostics=True)
    return base.agent.review(
        case["item"],
        case["profile"],
        digest,
        instant=datetime.fromisoformat(case["annotation"]["at"]),
    )


def baseline_hash(body, stage):
    # E15 alone recreates the legacy review request. The service always uses B.
    if body["options"]["num_ctx"] != 6144:
        raise ValueError("서비스 문맥 길이 변경 감지")
    return signature(with_context(body, 4096) if stage == "review" else body)


def prepare(cases, digest):
    """Check all six request templates offline before sending the first generation request."""
    from nextmove import local_model

    hashes = {}
    for k, case in cases.items():
        for stage in STAGES:
            # One dummy return per builder. No HTTP, no evaluation of dummy actions.
            sample = (
                case["sample"]
                if stage == "extract"
                else {
                    "proposed_action": "DEFER",
                    "rationale": "사전 검사",
                    "checklist": [],
                }
            )
            reply = {
                "model": "qwen3:4b",
                "done": True,
                "message": {"content": json.dumps(sample)},
            }
            with patch.object(local_model, "request", return_value=reply) as stub:
                invoke(case, stage, digest)
            if stub.call_count != 1:
                raise ValueError("예상과 다른 요청 횟수")
            endpoint, body = stub.call_args.args
            if (
                endpoint != "/api/chat"
                or baseline_hash(body, stage) != case[stage + "_hash"]
            ):
                raise ValueError(
                    f"{k} {stage} 요청이 E14와 달라요. 설치 환경과 지시문을 확인하세요."
                )
            for ctx in [6144] if stage == "extract" else [4096, 6144]:
                hashes[k, stage, ctx] = signature(with_context(body, ctx))
    return hashes


def with_context(body, ctx):
    return {**body, "options": {**body["options"], "num_ctx": ctx}}


def assess_output(case, stage, out):
    expected = case["expected"]
    if stage == "review":
        return {
            "action": out["action"],
            "rationale": out["rationale"],
            "policy": case["item"]["decision"],
            "correct": out["action"] == expected["action"],
        }
    o, a = case["notice"], case["annotation"]
    # Use confirmed deadline and deliverables as in E14. Score auto-fill separately.
    item = base.assess(o, a, out, case["profile"])
    date = out["deadline_info"]["value"]
    fields = {k: out[k] for k in base.FIELDS}
    return {
        "deadline": date,
        "deadline_ok": date == expected["deadline"],
        "fields": fields,
        "fields_ok": {
            k: out[k] == a[k] if k == "kind" else set(out[k]) == set(a[k])
            for k in fields
        },
        "policy": item["decision"],
        "correct": item["decision"] == expected["action"],
        "raw_matches_reference": signature(out["diagnostics"]["raw"])
        == signature(case["sample"]),
    }


def measure(job, case, digest, hashes, run, path):
    from nextmove import local_model

    send = local_model.request
    metrics = job["timing"] = {}
    stage = job["stage"]

    def guard(endpoint, body):
        if endpoint != "/api/chat" or "request_hash" in job or run["calls"] >= LIMIT:
            raise RuntimeError("추가 요청 차단")
        original = baseline_hash(body, stage)
        wire = with_context(body, job["num_ctx"])
        actual = signature(wire)
        if (
            original != case[stage + "_hash"]
            or actual != hashes[job["id"], stage, job["num_ctx"]]
        ):
            raise RuntimeError("통제 입력 변경 감지")
        job.update(baseline_hash=original, request_hash=actual)
        run["calls"] += 1
        save(path, run)
        result = timed_request(send, endpoint, wire, metrics)
        job["done_reason"] = result.get("done_reason")
        if (
            not result.get("done")
            or result.get("done_reason") == "length"
            or result.get("model") != run["model"]
        ):
            raise RuntimeError("응답 누락·잘림 또는 모델 불일치")
        job["response_hash"] = signature(json.loads(result["message"]["content"]))
        return result

    started = perf_counter_ns()
    try:
        if base.agent.available() != digest:
            raise RuntimeError("모델 연결 또는 해시 변경")
        with patch.object(local_model, "request", side_effect=guard):
            out = invoke(case, stage, digest)
        if "response_hash" not in job:
            raise RuntimeError("모델 응답 기록 누락")
    finally:
        metrics["stage_ms"] = elapsed_ms(started)
    job["result"] = assess_output(case, stage, out)


def totals(rows):
    metrics = {}
    for name in (
        "request_ms",
        "load_ms",
        "prompt_eval_ms",
        "eval_ms",
        "total_ms",
        "stage_ms",
        "prompt_eval_count",
        "eval_count",
    ):
        values = [r["timing"].get(name) for r in rows]
        metrics[name] = round(sum(values), 3) if None not in values else None
    return metrics


def difference(after, before):
    return {
        key: round(value - before[key], 3) if None not in (value, before[key]) else None
        for key, value in after.items()
    }


def summarize(rows, order):
    plan = schedule(order)
    if len(rows) != LIMIT or any(
        any(r.get(key) != val for key, val in job.items()) or "result" not in r
        for r, job in zip(rows, plan, strict=True)
    ):
        raise ValueError("완결된 4조건 실험만 비교할 수 있어요.")
    groups = {}
    for label in CONDITIONS:
        block = [r for r in rows if r["condition"] == label]
        by_stage = {s: [r for r in block if r["stage"] == s] for s in STAGES}
        extracts = [r["result"] for r in by_stage["extract"]]
        groups[label] = {
            "all": totals(block),
            "without_first": totals(block[1:]),
            "extract": totals(by_stage["extract"]),
            "review": totals(by_stage["review"]),
            "ctx_switches_within": sum(
                r["previous_ctx"] != r["num_ctx"] for r in block[1:]
            ),
            "policy_matches": sum(x["correct"] for x in extracts),
            "review_matches": sum(r["result"]["correct"] for r in by_stage["review"]),
            "deadline_matches": sum(x["deadline_ok"] for x in extracts),
            "field_matches": {
                key: sum(x["fields_ok"][key] for x in extracts) for key in base.FIELDS
            },
        }
    deltas = {}
    for scope in ("all", "without_first", "extract", "review"):
        comparisons = {}
        for after, before in ("BA", "DC", "CA", "DB"):
            a, b = groups[after][scope], groups[before][scope]
            comparisons[after + "-" + before] = difference(a, b)
        comparisons["interaction"] = difference(comparisons["D-C"], comparisons["B-A"])
        deltas[scope] = comparisons
    changes = []
    reference = {(r["id"], r["stage"]): r for r in rows if r["condition"] == "A"}
    for r in rows:
        first = reference[r["id"], r["stage"]]
        diff = [k for k, v in first["result"].items() if r["result"][k] != v]
        if first["response_hash"] != r["response_hash"] or diff:
            changes.append(
                {
                    "condition": r["condition"],
                    "id": r["id"],
                    "stage": r["stage"],
                    "response_changed": first["response_hash"] != r["response_hash"],
                    "changed_fields": diff,
                }
            )
    return {"conditions": groups, "deltas": deltas, "changes_vs_A": changes}


def display(summary):
    for label, g in summary["conditions"].items():
        print(
            f"{label} · 요청 합계 {g['all']['request_ms'] / 1000:.3f}초 · 마감 {g['deadline_matches']}/3 · 추출 후 정책 {g['policy_matches']}/3 · 독립 제안 {g['review_matches']}/3"
        )
        times = g["all"]
        print(
            "  "
            + " · ".join(
                f"{label} {times[key] / 1000:.3f}초"
                if times[key] is not None
                else f"{label} 미제공"
                for label, key in (
                    ("로딩", "load_ms"),
                    ("입력", "prompt_eval_ms"),
                    ("생성", "eval_ms"),
                )
            )
        )
    for name, delta in summary["deltas"]["all"].items():
        adjusted = summary["deltas"]["without_first"][name]["request_ms"]
        print(
            f"{name} · 요청 합계 차이 {delta['request_ms'] / 1000:+.3f}초 · 첫 요청 제외 {adjusted / 1000:+.3f}초"
        )
    print(
        "음수는 시간 감소 · A 대비 응답 또는 결과가 달라진 요청",
        len(summary["changes_vs_A"]),
    )


def run(*, live=False, order="ABCD", folder=base.EVAL / "results"):
    jobs = schedule(order)
    cases, digest = inputs()
    now = base.board.clock()
    prefix = "CTX" if live else "CTX_PLAN"
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"{prefix}_{now:%Y%m%d_%H%M%S}_{secrets.token_hex(4)}.json"
    report = {
        "version": VERSION,
        "experiment": "E15",
        "sampling": {
            "temperature": 0,
            "seed": 42,
            "think": False,
            "num_predict": {"extract": 640, "review": 384},
        },
        "conditions": {
            k: {"order": style, "extract_ctx": 6144, "review_ctx": ctx}
            for k, (style, ctx) in CONDITIONS.items()
        },
        "mode": "local_qwen" if live else "plan",
        "runner_sha256": base.sha(Path(__file__)),
        "engine_version": VERSION,
        "engine_sha256": ENGINE,
        "reference_engine_sha256": REFERENCE_ENGINE,
        "dataset_id": "recruitment-kr",
        "dataset_version": "1.0.0",
        "dataset_sha256": base.MANIFEST,
        "model": "qwen3:4b",
        "digest": digest,
        "review_prompt_hash": signature(base.agent.LOCAL_PROMPT),
        "reference_sha256": base.SAVED,
        "started": now.isoformat(),
        "order": order,
        "cases": {
            k: {
                "title": x["notice"]["title"],
                "at": x["annotation"]["at"],
                "expected": x["expected"]["action"],
                "extract_hash": x["extract_hash"],
                "review_hash": x["review_hash"],
            }
            for k, x in cases.items()
        },
        "schedule": jobs,
        "calls": 0,
        "complete": False,
        "rows": [],
    }
    print("NextMove v0.4.6 · E15 ·", report["mode"], path, flush=True)
    save(path, report)
    started = perf_counter_ns()
    try:
        if not live:
            for label in order:
                print(
                    label,
                    " → ".join(
                        f"{j['id']} {j['stage']}({j['num_ctx']})"
                        for j in jobs
                        if j["condition"] == label
                    ),
                )
            print("예정 24회 · 실제 호출 0회 · 개인 DB 미사용")
        else:
            if base.agent.available() != digest:
                raise RuntimeError(
                    "E14와 동일한 로컬 qwen3:4b 모델과 실행 환경이 필요해요."
                )
            hashes = prepare(cases, digest)
            print("기준 요청 6개 확인 · 추가 예열 없이 최대 24회", flush=True)
            for i, job in enumerate(jobs, 1):
                row = dict(job)
                report["rows"].append(row)
                print(
                    f"{i}/24 {row['condition']} {row['id']} {row['stage']} num_ctx={row['num_ctx']}",
                    flush=True,
                )
                measure(row, cases[row["id"]], digest, hashes, report, path)
                print(f"  요청 {row['timing']['request_ms'] / 1000:.3f}초", flush=True)
                save(path, report)
            if report["calls"] != LIMIT or base.agent.available() != digest:
                raise RuntimeError("최종 호출 수 또는 모델 해시 불일치")
            report["summary"] = summarize(report["rows"], order)
            display(report["summary"])
        report["complete"] = True
    except (Exception, KeyboardInterrupt) as exc:
        report["error"] = type(exc).__name__
        print("실험 중단 · 불완전한 결과는 비교에서 제외합니다.", path, flush=True)
        raise
    finally:
        report.update(
            finished=base.board.clock().isoformat(), elapsed_ms=elapsed_ms(started)
        )
        save(path, report)
    return report, path


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run", action="store_true", help="로컬 모델 최대 24회 호출")
    parser.add_argument("--order", default="ABCD", help="조건별 실행 순서. 예: DCBA")
    args = parser.parse_args()
    run(live=args.run, order=args.order)
