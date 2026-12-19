"""E25. Offline paired replay of the two fixed E23 candidate streams."""

import argparse
import json
import secrets
from collections import Counter
from hashlib import sha256
from pathlib import Path

from scripts import evaluate_050 as base
from scripts import evaluate_051 as prior
from service import board, citations, conditions, evidence_search
from service.evaluation import save, signature

REFERENCES = {
    "qwen3:4b": (
        "CONDITIONS_LIVE_20261219_095414_6971e82c",
        "9da93b5fb2719c043033e66eb7f19ddec3b7cef467189121c573549f215951c2",
    ),
    "qwen3.5:4b": (
        "CONDITIONS_LIVE_20261219_095626_30448912",
        "da5561fefc24bebd8482eeac2fe5f9bb91911f6dd9d1b0d1d3c67aa5618bf499",
    ),
}


def reference(directory, model):
    stem, digest = REFERENCES[model]
    # Downloads may append a copy number. Only the exact byte hash is trusted.
    for path in sorted(directory.glob(stem + "*.json")):
        raw = path.read_bytes()
        if sha256(raw).hexdigest() == digest:
            return json.loads(raw)
    raise ValueError(f"원본 파일 누락 또는 해시 불일치 · {stem}.json")


def compare(row, model):
    reply = {**prior.reconstruct(row), "model": model}
    src, gold, rule = row["source"], row["anchors"], row["rule_hits"]
    check = dict(row)
    prior.measure(check, reply, model)
    if any(
        check[k] != row[k]
        for k in ("candidates", "model_hits", "model", "combined", "proposed")
    ):
        raise ValueError(f"{row['id']} 기존 판정 재현 실패")
    current = citations.inspect(src, reply, model=model)
    hits = current["hits"]
    if any(q not in src for q in hits.values()):
        raise ValueError("원문 밖 인용 채택")
    audit = [
        {**a, "before": b["status"]}
        for a, b in zip(current["audit"], row["candidates"], strict=True)
    ]
    old = row["model_hits"]
    return {
        "id": row["id"],
        "title": row["title"],
        "source": src,
        "anchors": gold,
        "candidates": audit,
        "before": row["model"],
        "after": base.score(gold, hits),
        "union_before": row["combined"],
        "union_after": base.score(gold, hits.keys() | rule.keys()),
        "lost": sorted((old.keys() & gold.keys()) - hits.keys()),
        "gained": sorted((hits.keys() & gold.keys()) - old.keys()),
        "new_extra": sorted(hits.keys() - old.keys() - gold.keys()),
        "unverified": sorted(set(row["proposed"]["matched"]) - hits.keys()),
        "not_proposed": row["proposed"]["missing"],
        "anchor_mismatch": sorted(
            k for k in hits.keys() & gold.keys() if gold[k] not in hits[k]
        ),
    }


def summary(rows):
    metrics = {}
    for key in ("before", "after", "union_before", "union_after"):
        tp, fp, fn = (
            sum(len(r[key][m]) for r in rows) for m in ("matched", "extra", "missing")
        )
        metrics[key] = {
            "matched": tp,
            "extra": fp,
            "missing": fn,
            "exact": sum(r[key]["exact"] for r in rows),
            "f1": round(2 * tp / (2 * tp + fp + fn), 6),
        }
    for key in (
        "lost",
        "gained",
        "new_extra",
        "unverified",
        "not_proposed",
        "anchor_mismatch",
    ):
        metrics[key] = [r["id"] + "/" + topic for r in rows for topic in r[key]]
    candidates = [a for r in rows for a in r["candidates"]]
    metrics["verdicts"] = dict(Counter(a["status"] for a in candidates))
    metrics["accepted_by_method"] = dict(
        Counter(a["method"] for a in candidates if a["status"] == "accepted")
    )
    return metrics


def replay(d, model, data, hashes):
    if (
        d["version"] != "0.5.1"
        or d["experiment"] != "E23"
        or d["mode"] != "live"
        or d["model"] != model
        or not d["complete"]
        or d["calls"] != base.LIMIT
        or d["limit"] != base.LIMIT
        or d["dataset_sha256"] != base.DATASET
        or d["engine_base_sha256"] != base.ENGINE
        or d["baseline_requests"] != hashes
        or d["think"]
        or d["options"] != evidence_search.OPTIONS
    ):
        raise ValueError("E23 입력 조건 불일치")
    for name, expected in d["code_sha256"].items():
        base.checked(
            base.ROOT
            / ("scripts" if name.startswith("evaluate_") else "service")
            / name,
            expected,
        )
    base.checked(Path(prior.__file__), d["runner_sha256"])
    base.checked(base.ROOT / "scripts/model_trial_051.py", d["trial_sha256"])
    rows = []
    for n, r in zip(data["notices"], d["rows"], strict=True):
        body = {**evidence_search.payload(n["source"]), "model": model}
        if (
            r["id"] != n["id"]
            or r["source"] != n["source"]
            or r["request_hash"] != signature(body)
            or r["anchors"] != data["expected"][n["id"]]["anchors"]
            or r["rule_hits"] != conditions.matches(n["source"])
        ):
            raise ValueError("공고 또는 요청 불일치")
        rows.append(compare(r, model))
    return {
        "model": model,
        "digest": d["digest"],
        "reference_sha256": REFERENCES[model][1],
        "rows": rows,
        "summary": summary(rows),
    }


def run(*, reference_dir=base.RESULTS, folder=base.RESULTS):
    _, data, hashes = base.fixtures()
    now = board.clock()
    report = {
        "version": "0.5.2",
        "experiment": "E25",
        "mode": "replay",
        "started": now.isoformat(),
        "dataset_version": "1.1.0",
        "dataset_sha256": base.DATASET,
        "engine_base_sha256": base.ENGINE,
        "runner_sha256": sha256(Path(__file__).read_bytes()).hexdigest(),
        "validator_sha256": sha256(Path(citations.__file__).read_bytes()).hexdigest(),
        "calls": 0,
        "limit": 0,
        "complete": False,
        "runs": [],
    }
    # No partial scores or files if one reference is missing or incompatible.
    for model in REFERENCES:
        report["runs"].append(
            replay(reference(reference_dir, model), model, data, hashes)
        )
    report["complete"] = True
    folder.mkdir(exist_ok=True, parents=True)
    path = folder / f"CITATIONS_REPLAY_{now:%Y%m%d_%H%M%S}_{secrets.token_hex(4)}.json"
    save(path, report)
    print("NextMove 0.5.2 · E25 · 두 모델 각 20건 재생 · 모델 호출 0회")
    for trial in report["runs"]:
        s = trial["summary"]
        print(trial["model"], "기존", s["before"], "현재", s["after"])
        print(
            "기존 정답 차단",
            s["lost"],
            "새 오탐",
            s["new_extra"],
            "미채택 정답 범주",
            s["unverified"],
        )
    print("결과", path)
    return report, path


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--reference-dir", type=Path, default=base.RESULTS)
    try:
        run(**vars(parser.parse_args()))
    except (ValueError, OSError) as exc:
        parser.exit(1, f"재생 중단 · {exc}\n")
