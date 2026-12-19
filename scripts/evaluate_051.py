"""E22 regression and E23 optional local evidence comparison. No personal DB."""

import argparse
import json
import secrets
from collections import Counter
from datetime import datetime
from hashlib import sha256
from pathlib import Path
from statistics import median
from time import perf_counter_ns

from scripts import evaluate_050 as baseline
from scripts.inference_timing import elapsed_ms
from service import board, clarify, condition_evidence, conditions, evidence_search
from service.evaluation import save, signature

REFERENCE = "HOLDOUT_20261219_092602_acf656aa.json"
REFERENCE_SHA = "6401f4c2c78709b132be73a2062c7cba686bf5af2db03322e87a768a3f5bf231"


def policy(n, profile):
    fields = conditions.classify(n["source"])
    fields["topics"] = profile["goals"]
    item = board.validate(
        dict(
            **fields,
            title=n["title"],
            org=n["site"],
            source=n["source"],
            docs=["모집처 확인"],
            deadline=baseline.END,
        )
    )
    item.update(id=n["id"], applied=False, done=[], art=0, saved=False)
    board.evaluate(
        {"profile": profile, "logs": []}, item, datetime.fromisoformat(baseline.AT)
    )
    return {
        "action": item["decision"],
        "checks": item["checks"],
        "approval": item["approval"],
    }


def replay(path):
    # E21 stored the ordered candidate array with verdicts, not the HTTP body.
    report = json.loads(baseline.checked(path, REFERENCE_SHA))
    if (
        not report["complete"]
        or report["calls"] != baseline.LIMIT
        or [r["id"] for r in report["rows"]] != baseline.IDS
    ):
        raise ValueError("미완료 응답")
    return {r["id"]: r for r in report["rows"]}


def reconstruct(row):
    candidates = [{"topic": a["topic"], "quote": a["quote"]} for a in row["candidates"]]
    return {
        "model": condition_evidence.DEFAULT,
        "done": True,
        "message": {"content": json.dumps({"candidates": candidates})},
    }


def measure(row, reply, model):
    result = condition_evidence.inspect(row["source"], reply, model=model)
    gold = row["anchors"]
    raw = {q["topic"] for q in result["audit"] if q["topic"] in clarify.TOPICS}
    hits = result["hits"]
    new = hits.keys() - row["rule_hits"].keys()
    row.update(
        proposed=baseline.score(gold, raw),
        model=baseline.score(gold, hits),
        model_hits=hits,
        candidates=result["audit"],
        combined=baseline.score(gold, hits.keys() | row["rule_hits"].keys()),
        new_matches=sorted(new & gold.keys()),
        new_extra=sorted(new - gold.keys()),
        response_hash=signature(reply["message"]["content"]),
    )


def summary(rows, measured):
    out = {}
    for name in ["old_rule", "rule"] + (
        ["proposed", "model", "combined"] if measured else []
    ):
        out[name] = {
            "matched": sum(len(r[name]["matched"]) for r in rows),
            "extra": sum(len(r[name]["extra"]) for r in rows),
            "exact": sum(r[name]["exact"] for r in rows),
        }
    for name in ("old_policy", "policy"):
        out[name] = {
            "correct": sum(r[name]["action"] == r["expected"] for r in rows),
            "false_recommend": [
                r["id"]
                for r in rows
                if r[name]["action"] == "RECOMMEND" and r["expected"] != "RECOMMEND"
            ],
        }
    if measured:
        out["verdicts"] = dict(
            Counter(a["status"] for r in rows for a in r["candidates"])
        )
        for key in ("new_matches", "new_extra"):
            out[key] = sum(len(r[key]) for r in rows)
    if rows and "timing" in rows[0]:
        out["timing"] = {}
        for key in ("request_ms", "load_ms", "prompt_eval_ms", "eval_ms", "stage_ms"):
            values = [r["timing"][key] for r in rows if r["timing"].get(key) is not None]
            if values:
                out["timing"][key] = {
                    "count": len(values),
                    "total": round(sum(values), 3),
                    "median": round(median(values), 3),
                }
    return out


def run(*, folder=baseline.RESULTS, reference_dir=None, model=None):
    lock, data, hashes = baseline.fixtures()
    ref = (reference_dir or folder) / REFERENCE
    stored = (
        replay(ref) if not model and (reference_dir is not None or ref.exists()) else {}
    )
    mode = "live" if model else "replay" if stored else "offline"
    path = (
        folder
        / f"CONDITIONS_{mode.upper()}_{board.clock():%Y%m%d_%H%M%S}_{secrets.token_hex(4)}.json"
    )
    folder.mkdir(parents=True, exist_ok=True)
    rows = []
    report = {
        "version": "0.5.1",
        "experiment": "E23" if model else "E22",
        "mode": mode,
        "engine_base_sha256": baseline.ENGINE,
        "dataset_version": "1.1.0",
        "dataset_sha256": baseline.DATASET,
        "code_sha256": {
            Path(m.__file__).name: sha256(Path(m.__file__).read_bytes()).hexdigest()
            for m in (baseline, conditions, condition_evidence)
        },
        "runner_sha256": sha256(Path(__file__).read_bytes()).hexdigest(),
        "reference_sha256": REFERENCE_SHA if stored else None,
        "model": model or (lock["model"] if stored else None),
        "digest": lock["digest"] if stored else None,
        "options": evidence_search.OPTIONS.copy(),
        "think": False,
        "baseline_requests": hashes,
        "started": board.clock().isoformat(),
        "limit": baseline.LIMIT if model else 0,
        "calls": 0,
        "complete": False,
        "rows": rows,
    }
    start = perf_counter_ns()
    print("NextMove 0.5.1", mode, report["model"] or "규칙만", path, flush=True)
    try:
        profile = {**board.profile(data["profile"]), "version": 1}
        for n in data["notices"]:
            src = n["source"]
            k = n["id"]
            truth = data["expected"][k]
            gold = truth["anchors"]
            hits = conditions.matches(src)
            row = dict(
                **n,
                anchors=gold,
                expected=truth["action"],
                old_policy=baseline.policy(n, profile),
                policy=policy(n, profile),
                old_rule=baseline.score(gold, clarify.matches(src)),
                rule_hits=hits,
                rule=baseline.score(gold, hits),
            )
            rows.append(row)
            if stored:
                previous = stored[k]
                if (
                    previous["source"] != src
                    or previous["policy"] != row["old_policy"]
                    or previous["rule"] != row["old_rule"]
                ):
                    raise ValueError("E21 기준 불일치")
                reply = reconstruct(previous)
                if (
                    evidence_search.inspect(src, reply)["hits"]
                    != previous["model_hits"]
                ):
                    raise ValueError("후보 복원 실패")
                measure(row, reply, lock["model"])
                row.pop("response_hash")
                row["old_model"] = previous["model"]
                row["old_combined"] = previous["combined"]
                row["old_verdicts"] = [a["status"] for a in previous["candidates"]]
        save(path, report)
        if model:
            from scripts.model_trial_051 import trial

            trial(model, report, path, measure)
        if report["calls"] != report["limit"]:
            raise ValueError("호출 수 불일치")
        baseline.fixtures()
        report["summary"] = summary(rows, bool(stored or model))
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
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--reference-dir", type=Path)
    group.add_argument("--model", choices=condition_evidence.MODELS)
    run(**vars(parser.parse_args()))
