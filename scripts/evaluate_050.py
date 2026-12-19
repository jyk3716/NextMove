"""E21. Evaluate frozen v0.4.9 on recruitment-kr 1.1.0 without a user DB."""

import argparse
import json
import re
import secrets
from collections import Counter
from datetime import datetime
from hashlib import sha256
from pathlib import Path
from statistics import median
from time import perf_counter_ns

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "evaluation/datasets/v1.1.0"
RESULTS = ROOT / "evaluation/results"
ENGINE = "93554e425d7c4cf47dade78bbe62459a693e50b53b621ba15b59e8e565db0f5c"
DATASET = "ebe49ab2c9ddbaa2e54e7d4650abe4b2ffba0f42b8f413dca487974cfd3fa24b"
REQUESTS = "d7ffe6b82e253740dfb3dbb72a16582ffbb876f08c9ac28b6a3eee6799d3c8e0"
LIMIT = 20
IDS = [f"H{i:02}" for i in range(1, LIMIT + 1)]
AT = "2026-12-19T09:00:00+09:00"
END = "2026-12-26T18:00"


def checked(path, expected):
    raw = path.read_bytes()
    if sha256(raw).hexdigest() != expected:
        raise ValueError(f"동결 파일 변경 · {path.name}")
    return raw


def fixtures():
    lock = json.loads(checked(ROOT / "evaluation/engine-049.json", ENGINE))
    for f, h in lock["files"].items():
        checked(ROOT / f, h)
    manifest = json.loads(checked(DATA / "manifest.json", DATASET))
    data = {
        Path(f).stem: json.loads(checked(DATA / f, h))
        for f, h in manifest["files"].items()
    }
    old = []
    for f, h in manifest["exclude"].items():
        old.extend(json.loads(checked(ROOT / f, h)))
    notices = data["notices"]
    if (
        [n["id"] for n in notices] != IDS
        or list(data["expected"]) != IDS
        or len(old) != 23
    ):
        raise ValueError("표본 ID 또는 수량 오류")
    for field in ("title", "url"):
        normalized = {re.sub(r"\W", "", n[field]).casefold() for n in old + notices}
        if len(normalized) != len(old) + LIMIT:
            raise ValueError("기존 또는 신규 공고 중복")
    from service import clarify, evidence_search
    from service.evaluation import signature

    hashes = {}
    for n in notices:
        k, src = n["id"], n["source"]
        anchors = data["expected"][k]["anchors"]
        if not anchors.keys() <= clarify.TOPICS.keys() or not all(
            q in src for q in anchors.values()
        ):
            raise ValueError("범주 또는 정답 근거 오류")
        hashes[k] = signature(evidence_search.payload(src))
    if signature(hashes) != REQUESTS:
        raise ValueError("근거 탐색 요청 변경")
    return lock, data, hashes


def policy(n, profile):
    """Independent keyword path. Fix topic match and time, never insert gold categories."""
    from service import board, extraction

    fields = extraction.classify(n["source"])
    fields["topics"] = profile["goals"]
    a = board.validate(
        dict(
            **fields,
            title=n["title"],
            source=n["source"],
            org=n["site"],
            docs=["모집처 확인"],
            deadline=END,
        )
    )
    a.update(id=n["id"], applied=False, done=[], art=0, saved=False)
    board.evaluate({"profile": profile, "logs": []}, a, datetime.fromisoformat(AT))
    return {"action": a["decision"], "checks": a["checks"], "approval": a["approval"]}


def score(anchors, hits):
    truth, found = set(anchors), set(hits)
    return {
        "matched": sorted(truth & found),
        "missing": sorted(truth - found),
        "extra": sorted(found - truth),
        "exact": truth == found,
    }


def inspect_candidates(source, reply):
    """Keep the engine verdict. Use the same checker on singletons to identify rejects."""
    from service import evidence_search as search

    result = search.inspect(source, reply)
    raw = json.loads(reply["message"]["content"])["candidates"]
    audit = []
    accepted = {}
    for obj in raw:
        single = {**reply, "message": {"content": json.dumps({"candidates": [obj]})}}
        verdict = search.inspect(source, single)
        k, q = (
            (obj.get("topic"), obj.get("quote"))
            if isinstance(obj, dict)
            else (None, None)
        )
        if verdict["rejected"]:
            reason = verdict["rejected"][0]
        elif k in accepted:
            reason = "duplicate"
        else:
            accepted[k] = q
            reason = "accepted"
        audit.append(
            {
                "topic": k if isinstance(k, str) else None,
                "quote": q if isinstance(q, str) else None,
                "status": reason,
            }
        )
    if (
        accepted != result["hits"]
        or [a["status"] for a in audit if a["status"] != "accepted"]
        != result["rejected"]
    ):
        raise ValueError("후보별 진단과 동결 검사 결과 불일치")
    return accepted, audit


def measure(row, reply):
    from service.clarify import TOPICS
    from service.evaluation import signature

    row["response_hash"] = signature(reply.get("message"))
    hits, audit = inspect_candidates(row["source"], reply)
    anchors = row["anchors"]
    for a in audit:
        quote = a["quote"] or ""
        a["lines"] = [
            i
            for i, line in enumerate(row["source"].splitlines(), 1)
            if quote and quote in line
        ]
        anchor = anchors.get(a["topic"])
        a["anchor_found"] = anchor in quote if anchor else None
    raw = {a["topic"] for a in audit if a["topic"] in TOPICS}
    row.update(
        candidates=audit,
        model_hits=hits,
        proposed=score(anchors, raw),
        model=score(anchors, hits),
        combined=score(anchors, hits.keys() | row["rule_hits"].keys()),
    )
    row["new_matches"] = sorted(
        set(row["combined"]["matched"]) - set(row["rule"]["matched"])
    )
    row["new_extra"] = sorted(set(row["combined"]["extra"]) - set(row["rule"]["extra"]))


def fraction(a, b):
    return round(a / b, 6) if b else None


def summarize(rows, live):
    if [r["id"] for r in rows] != IDS:
        raise ValueError("공고 순서 또는 수량 오류")

    def group(name):
        scores = [r[name] for r in rows]
        tp, fn, fp = (
            sum(len(s[k]) for s in scores) for k in ("matched", "missing", "extra")
        )
        return {
            "matched": tp,
            "missing": fn,
            "extra": fp,
            "exact": sum(s["exact"] for s in scores),
            "precision": fraction(tp, tp + fp),
            "recall": fraction(tp, tp + fn),
            "f1": fraction(2 * tp, 2 * tp + fp + fn),
            "unnecessary_on_controls": sum(
                not r["anchors"] and bool(r[name]["extra"]) for r in rows
            ),
        }

    pos = [r for r in rows if r["expected"] == "RECOMMEND"]
    neg = [r for r in rows if r["expected"] != "RECOMMEND"]
    actions = {
        "matches": sum(r["policy"]["action"] == r["expected"] for r in rows),
        "false_positive": [
            r["id"] for r in neg if r["policy"]["action"] == "RECOMMEND"
        ],
        "missed": [r["id"] for r in pos if r["policy"]["action"] != "RECOMMEND"],
        "recommend_cases": len(pos),
        "defer_cases": len(neg),
    }
    summary = {
        "cases": len(rows),
        "target_count": sum(len(r["anchors"]) for r in rows),
        "rule": group("rule"),
        "rule_ms": round(sum(r["rule_ms"] for r in rows), 3),
        "policy": actions,
    }
    if live:
        times = [r["timing"] for r in rows]
        totals = {}
        for k in (
            "request_ms",
            "total_ms",
            "load_ms",
            "prompt_eval_ms",
            "eval_ms",
            "stage_ms",
            "prompt_eval_count",
            "eval_count",
        ):
            vals = [t.get(k) for t in times]
            totals[k] = round(sum(vals), 3) if None not in vals else None
        waits = [t["request_ms"] for t in times]
        totals.update(
            median_request_ms=median(waits),
            mean_request_ms=round(sum(waits) / len(waits), 3),
        )
        summary.update(
            proposed=group("proposed"),
            model=group("model"),
            combined=group("combined"),
            new_matches=sum(len(r["new_matches"]) for r in rows),
            new_extra=sum(len(r["new_extra"]) for r in rows),
            verdicts=dict(Counter(v["status"] for r in rows for v in r["candidates"])),
            timing=totals,
        )
    return summary


def run(*, live=False, folder=RESULTS):
    lock, data, hashes = fixtures()
    from scripts.inference_timing import elapsed_ms, timed_request
    from service import board, clarify, evidence_search
    from service.evaluation import save, signature

    now = board.clock()
    folder.mkdir(parents=True, exist_ok=True)
    prefix = "HOLDOUT" if live else "HOLDOUT_CHECK"
    path = folder / f"{prefix}_{now:%Y%m%d_%H%M%S}_{secrets.token_hex(4)}.json"
    rows = []
    report = {
        "experiment": "E21",
        "version": "0.5.0",
        "engine_version": lock["version"],
        "engine_commit": lock["commit"],
        "engine_lock_sha256": ENGINE,
        "dataset_version": "1.1.0",
        "dataset_sha256": DATASET,
        "runner_sha256": sha256(Path(__file__).read_bytes()).hexdigest(),
        "mode": "local_qwen" if live else "offline",
        "started": now.isoformat(),
        "model": lock["model"],
        "digest": lock["digest"],
        "options": evidence_search.OPTIONS.copy(),
        "think": False,
        "request_hashes": hashes,
        "limit": LIMIT,
        "calls": 0,
        "complete": False,
        "rows": rows,
        "scenario": {"at": AT, "deadline": END},
    }
    start = perf_counter_ns()
    print(
        "NextMove v0.5.0 · 평가 엔진 v0.4.9 · 데이터셋 v1.1.0 · 개인 DB 미사용",
        path,
        flush=True,
    )
    try:
        profile = {**board.profile(data["profile"]), "version": 1}
        for n in data["notices"]:
            k, source = n["id"], n["source"]
            exp = data["expected"][k]
            began = perf_counter_ns()
            hits = clarify.matches(source)
            took = elapsed_ms(began)
            rows.append(
                dict(
                    **n,
                    anchors=exp["anchors"],
                    note=exp["note"],
                    expected=exp["action"],
                    policy=policy(n, profile),
                    rule_hits=hits,
                    rule=score(exp["anchors"], hits),
                    rule_ms=took,
                )
            )
        save(path, report)
        if live:
            from nextmove import local_model

            def verify():
                if local_model.installed_digest() != lock["digest"]:
                    raise RuntimeError("로컬 Qwen3 모델 해시 불일치")

            for i, row in enumerate(rows, 1):
                verify()
                k = row["id"]
                body = evidence_search.payload(row["source"])
                if signature(body) != hashes[k] or report["calls"] >= LIMIT:
                    raise ValueError("요청 변경 또는 한도 초과")
                print(f"{i}/{LIMIT} {k} {row['title']} · 근거 탐색", flush=True)
                report["calls"] += 1
                timing = row["timing"] = {}
                save(path, report)
                began = perf_counter_ns()
                try:
                    raw = timed_request(local_model.request, "/api/chat", body, timing)
                    measure(row, raw)
                finally:
                    timing["stage_ms"] = elapsed_ms(began)
                save(path, report)
            verify()
        if report["calls"] != (LIMIT if live else 0):
            raise ValueError("호출 수 불일치")
        fixtures()
        report["summary"] = summarize(rows, live)
        report["complete"] = True
        print("모델 호출", report["calls"], report["summary"])
    except (Exception, KeyboardInterrupt) as exc:
        report["error"] = type(exc).__name__
        print("미완료 기록 · 비교 제외", path, flush=True)
        raise
    finally:
        report.update(finished=board.clock().isoformat(), elapsed_ms=elapsed_ms(start))
        save(path, report)
    print("결과", path)
    return report, path


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--run", action="store_true", help="로컬 Qwen3로 최대 20회 실측"
    )
    run(live=parser.parse_args().run)
