"""E26. Fixed v0.5.2 on recruitment-kr 1.2.0. Offline unless --model is given."""

import argparse
import json
import re
import secrets
from collections import Counter
from hashlib import sha256
from pathlib import Path
from statistics import median
from time import perf_counter_ns

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "evaluation/datasets/v1.2.0"
RESULTS = ROOT / "evaluation/results"
ENGINE = "f4964101019024d9cc0fa3b28600f2f991328cef8eb7112d4307f53ea70e2298"
DATASET = "11e59af4149f780ba3901a033cd39faa90853e75e83f056b453704dcd3a30d5b"
REQUESTS = "11ed73a7c942aa829de2ce7f4ac1ec3bba1b8433f24187e8e88a0e8fc4edd6a5"
MODELS = ("qwen3:4b", "qwen3.5:4b")
IDS = [f"C{i:02}" for i in range(1, 21)]


def checked(path, digest):
    content = path.read_bytes()
    if sha256(content).hexdigest() != digest:
        raise ValueError(f"동결 파일 변경 · {path.name}")
    return content


def fixtures():
    lock = json.loads(checked(ROOT / "evaluation/engine-052.json", ENGINE))
    for path, digest in lock["files"].items():
        checked(ROOT / path, digest)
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
        len(old) != 43
        or [n["id"] for n in notices] != IDS
        or list(data["expected"]) != IDS
    ):
        raise ValueError("평가 공고 누락 또는 순서 오류")
    for field in ("title", "url"):
        keys = {re.sub(r"\W", "", n[field]).casefold() for n in old + notices}
        if len(keys) != len(old) + len(IDS):
            raise ValueError("공고 중복")
    from service import clarify, evidence_search
    from service.evaluation import signature

    hashes = {m: {} for m in MODELS}
    for n in notices:
        key, src = n["id"], n["source"]
        gold = data["expected"][key]
        if not gold["anchors"].keys() <= clarify.TOPICS.keys() or not all(
            q and q in src for q in [gold["qualifier"], *gold["anchors"].values()]
        ):
            raise ValueError("범주 또는 기준 구절 불일치")
        for m in MODELS:
            hashes[m][key] = signature({**evidence_search.payload(src), "model": m})
    if signature(hashes) != REQUESTS:
        raise ValueError("모델 요청 변경")
    return lock, data, hashes


def measure(row, reply, model):
    from scripts.evaluate_050 import score
    from service import citations, clarify
    from service.evaluation import signature

    result = citations.inspect(row["source"], reply, model=model)
    hits, audit = result["hits"], result["audit"]
    gold = row["anchors"]
    proposed = {a["topic"] for a in audit if a["topic"] in clarify.TOPICS}
    new = hits.keys() - row["rule_hits"].keys()
    row.update(
        response_hash=signature(reply["message"]["content"]),
        candidates=audit,
        proposed=score(gold, proposed),
        model_hits=hits,
        model=score(gold, hits),
        combined=score(gold, hits.keys() | row["rule_hits"].keys()),
        new_matches=sorted(new & gold.keys()),
        new_extra=sorted(new - gold.keys()),
        lost=sorted((proposed & gold.keys()) - hits.keys()),
    )
    diagnostics(row, "model")


def diagnostics(row, kind):
    # A literal substring is not a verdict on scope or applicant eligibility.
    spans = row[kind + "_hits"]
    row[kind + "_coverage"] = {
        k: {
            "anchor": row["anchors"][k] in spans[k],
            "qualifier": row["qualifier"] in spans[k],
        }
        for k in row[kind]["matched"]
    }


def summary(rows, live):
    from scripts.evaluate_050 import fraction

    out = {"targets": sum(len(r["anchors"]) for r in rows)}
    for key in ["rule", "proposed", "model", "combined"] if live else ["rule"]:
        tp, fp, fn = (
            sum(len(r[key][k]) for r in rows) for k in ("matched", "extra", "missing")
        )
        out[key] = {
            "matched": tp,
            "extra": fp,
            "missing": fn,
            "exact": sum(r[key]["exact"] for r in rows),
            "precision": fraction(tp, tp + fp),
            "recall": fraction(tp, tp + fn),
            "f1": fraction(2 * tp, 2 * tp + fp + fn),
        }
        if key in ("rule", "model"):
            checks = [v for r in rows for v in r[key + "_coverage"].values()]
            out[key]["anchor"] = sum(v["anchor"] for v in checks)
            out[key]["both"] = sum(v["anchor"] and v["qualifier"] for v in checks)
    errors = [r for r in rows if r["policy"]["action"] != r["expected"]]
    out["policy"] = {
        "correct": len(rows) - len(errors),
        "errors": [r["id"] for r in errors],
        "false_recommend": [
            r["id"] for r in errors if r["policy"]["action"] == "RECOMMEND"
        ],
    }
    if live:
        for key in ("new_matches", "new_extra", "lost"):
            out[key] = sum(len(r[key]) for r in rows)
        out["verdicts"] = dict(
            Counter(a["status"] for r in rows for a in r["candidates"])
        )
        out["timing"] = {}
        for key in (
            "request_ms",
            "load_ms",
            "prompt_eval_ms",
            "eval_ms",
            "total_ms",
            "verify_ms",
            "stage_ms",
        ):
            values = [
                r["timing"][key] for r in rows if r["timing"].get(key) is not None
            ]
            if values:
                out["timing"][key] = {
                    "count": len(values),
                    "total": round(sum(values), 3),
                    "median": round(median(values), 3),
                }
    return out


def reserve_trial(path, model):
    """Reserve one 20-case run per model, including interrupted attempts."""
    for previous in path.parent.glob("GENERALIZATION_LIVE_*.json"):
        if previous == path:
            continue
        saved = json.loads(previous.read_bytes())
        if saved.get("model") == model and saved.get("calls"):
            raise RuntimeError(f"기존 E26 실측 또는 중단 기록 확인 · {previous.name}")
    # Concurrent launchers can pass the scan together. Only one may start.
    marker = path.parent / (".E26_" + model.replace(":", "_") + ".run")
    try:
        with marker.open("x", encoding="utf-8") as f:
            f.write(path.name)
    except FileExistsError as exc:
        raise RuntimeError(f"이미 시작한 E26 실행 확인 · {marker.name}") from exc


def trial(report, path, requests):
    from nextmove.local_model import request

    from scripts.inference_timing import elapsed_ms, timed_request
    from scripts.model_trial_051 import installed
    from service import evidence_search
    from service.evaluation import save, signature

    model = report["model"]

    def verify():
        if installed(request, model) != report["digest"]:
            raise RuntimeError("E23과 모델 해시 불일치")

    for i, row in enumerate(report["rows"], 1):
        verify()
        body = {**evidence_search.payload(row["source"]), "model": model}
        row["request_hash"] = signature(body)
        if report["calls"] >= len(IDS) or row["request_hash"] != requests[row["id"]]:
            raise ValueError("요청 변경 또는 한도 초과")
        if i == 1:
            reserve_trial(path, model)
        print(f"{i}/{len(IDS)} {model} {row['id']} · 근거 탐색", flush=True)
        report["calls"] += 1
        timing = row["timing"] = {}
        save(path, report)
        started = perf_counter_ns()
        try:
            reply = timed_request(request, "/api/chat", body, timing)
            before = perf_counter_ns()
            measure(row, reply, model)
            timing["verify_ms"] = elapsed_ms(before)
        finally:
            timing["stage_ms"] = elapsed_ms(started)
        save(path, report)
    verify()


def run(*, folder=RESULTS, model=None):
    lock, data, hashes = fixtures()
    if model is not None and model not in MODELS:
        raise ValueError("지원하지 않는 평가 모델")
    from scripts import evaluate_050 as base
    from scripts import evaluate_051 as prior
    from scripts.inference_timing import elapsed_ms
    from service import board, conditions, evidence_search
    from service.evaluation import save

    start = perf_counter_ns()
    mode = "live" if model else "offline"
    folder.mkdir(parents=True, exist_ok=True)
    path = (
        folder
        / f"GENERALIZATION_{mode.upper()}_{board.clock():%Y%m%d_%H%M%S}_{secrets.token_hex(4)}.json"
    )
    rows = []
    report = {
        "version": "0.5.3",
        "experiment": "E26",
        "mode": mode,
        "engine_version": lock["version"],
        "engine_commit": lock["commit"],
        "engine_sha256": ENGINE,
        "dataset_version": "1.2.0",
        "dataset_sha256": DATASET,
        "requests_sha256": REQUESTS,
        "runner_sha256": sha256(Path(__file__).read_bytes()).hexdigest(),
        "at": base.AT,
        "deadline": base.END,
        "started": board.clock().isoformat(),
        "options": evidence_search.OPTIONS.copy(),
        "think": False,
        "model": model,
        "digest": lock["models"].get(model),
        "complete": False,
        "calls": 0,
        "limit": len(IDS) if model else 0,
        "rows": rows,
    }
    print(
        "NextMove v0.5.3 · 엔진 v0.5.2 · 데이터셋 v1.2.0 · 가상 프로필",
        model or "규칙만",
        path,
        flush=True,
    )
    try:
        profile = {**board.profile(data["profile"]), "version": 1}
        for n in data["notices"]:
            gold = data["expected"][n["id"]]
            hits = conditions.matches(n["source"])
            row = dict(
                **n,
                **gold,
                policy=prior.policy(n, profile),
                rule_hits=hits,
                rule=base.score(gold["anchors"], hits),
            )
            row["expected"] = row.pop("action")
            diagnostics(row, "rule")
            rows.append(row)
        save(path, report)
        if model:
            trial(report, path, hashes[model])
        if report["calls"] != report["limit"] or [r["id"] for r in rows] != IDS:
            raise ValueError("실행 수량 오류")
        fixtures()
        report["summary"] = summary(rows, bool(model))
        report["complete"] = True
        print("모델 호출", report["calls"], report["summary"])
    except (Exception, KeyboardInterrupt) as exc:
        report["error"] = type(exc).__name__
        print("미완료 · 비교 제외", path)
        raise
    finally:
        report.update(finished=board.clock().isoformat(), elapsed_ms=elapsed_ms(start))
        save(path, report)
    return report, path


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model", choices=MODELS)
    run(model=parser.parse_args().model)
