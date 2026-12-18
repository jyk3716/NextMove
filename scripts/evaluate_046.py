"""v0.4.6 regression on the existing public fixtures. No personal DB or writes to fixtures."""

import argparse
import hashlib
import json
import secrets
from datetime import datetime
from pathlib import Path
from time import perf_counter_ns
from unittest.mock import patch

from scripts.comparison_046 import comparison
from scripts.inference_timing import elapsed_ms, stage_summary, timed_request
from service import agent, board
from service.deadlines import resolve
from service.eligibility import OFFER
from service.evaluation import save, signature
from service.extraction import academic, classify, selection_reason

ROOT = board.ROOT
EVAL = ROOT / "evaluation"
BASELINE = "5b818f747018b49fc86f27b5a03aead4ee98952b610af2436fb7bc4672520dbd"
DATA = EVAL / "datasets/v1.0.0"
MANIFEST = "3a97374a88bb1199143b82a55184231ea18e206a92d45070de66b328f05b8baa"
SAVED = "469e24b7380986dd1b9a3228150a32e11255fc2864a583c9b661804e3f04c6cf"
# Two extra fields already specified in the study protocol (evaluation/README.md).
EXTRA_PROFILE = {"school": "단국대학교", "graduation_month": "2027-08"}
# Fictional answers from the v1.0.0 protocol (evaluation/README.md).
# Only fill detected questions. No ID-based branching in the service.
COMMON = {"adult": "yes", "citizen": "yes"}
ANSWERS = {
    "R01": {"unpublished": "yes"},
    "R02": {"age_range": "yes", "attendance": "yes"},
}


def answered(key, fields):
    return {
        **fields,
        **{k: v for k, v in ANSWERS.get(key, {}).items() if fields.get(k) == "unknown"},
    }


FIELDS = ("kind", "topics", "rules")
SOURCE_FILES = (
    "service/agent.py",
    "service/board.py",
    "service/clarify.py",
    "service/eligibility.py",
    "service/extraction.py",
    "service/deadlines.py",
    "engine/nextmove/policy.py",
    "engine/nextmove/feedback.py",
    "engine/nextmove/evidence.py",
    "engine/nextmove/local_model.py",
    "scripts/evaluate_046.py",
    "scripts/comparison_046.py",
    "scripts/inference_timing.py",
    "service/evaluation.py",
)


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def checked(path, digest):
    if sha(path) != digest:
        raise ValueError(f"기준 파일 변경 감지 · {path.name}")
    return json.loads(path.read_bytes())


def fixtures():
    manifest = checked(DATA / "manifest.json", MANIFEST)
    data = {Path(k).stem: checked(DATA / k, h) for k, h in manifest["files"].items()}
    previous = checked(EVAL / "reference/qwen3-4b.json", SAVED)
    if previous["dataset_sha256"] != MANIFEST or [
        r["id"] for r in previous["rows"]
    ] != [o["id"] for o in data["notices"]]:
        raise ValueError("공고와 기록 불일치")
    return data, previous


def assess(o, a, fields, p):
    values = {k: fields[k] for k in (*FIELDS, *OFFER) if k in fields}
    item = board.validate(
        dict(
            title=o["title"],
            org=o["site"],
            url=o["url"],
            source=source(o),
            docs=[a["todo"]],
            deadline=a["confirmed_end"],
            **values,
        )
    )
    item.update(id="sample", applied=False, done=[], art=0, saved=False)
    board.evaluate({"profile": p, "logs": []}, item, datetime.fromisoformat(a["at"]))
    return item


def source(o):
    return "\n".join(o[k] for k in ("title", "description", "excerpt"))


def summarize(rows):
    known = [r for r in rows if r["end"]]
    ambiguous = [r for r in rows if not r["end"]]

    def action(k):
        return {
            "matches": sum(r.get(k) == r["expected"] for r in known),
            "invalid": sum(r.get(k) == "INVALID" for r in known),
            "false_positive": sum(
                r.get(k) == "RECOMMEND" and r["expected"] != "RECOMMEND" for r in known
            ),
            "missed": sum(
                r.get(k) != "RECOMMEND" and r["expected"] == "RECOMMEND" for r in known
            ),
            "total": len(known),
        }

    paths = (
        "manual",
        "manual_extra",
        "keyword",
        "hybrid_base",
        "hybrid",
        "selective",
        "keyword_common",
        "hybrid_common",
        "selective_common",
        "keyword_confirmed",
        "hybrid_confirmed",
        "selective_confirmed",
        "model",
    )
    keys = [key for key in paths if all(key in r for r in known)]

    def dates(key):
        return {
            "matches": sum(r[key]["value"] == r["end"] for r in known),
            "safe": sum(not r[key]["value"] for r in ambiguous),
            "wrong": sum(
                bool(r[key]["value"]) and r[key]["value"] != r["end"] for r in rows
            ),
        }

    return {
        "deadlines": dates("date")["matches"],
        "wrong_date": dates("date")["wrong"],
        "safe": dates("date")["safe"],
        "fields": {k: sum(r["fields_ok"][k] for r in rows) for k in FIELDS},
        "by_path": {
            key: {
                "fields": {
                    field: sum(r["path_scores"][key][field] for r in rows)
                    for field in FIELDS
                },
                "dates": dates(key + "_date"),
                "joint": sum(
                    r[key + "_date"]["value"] == r["end"] and r[key] == r["expected"]
                    for r in known
                ),
            }
            for key in ("keyword", "hybrid", "selective")
            if key in keys
        },
        "actions": {k: action(k) for k in keys},
        "timing": stage_summary(rows),
        "selected": sum(bool(r["route"]) for r in rows),
    }


def verify_request(body, stage, expected):
    # Verify the actual service body, never override its context during E16.
    options = body["options"]
    if options["num_ctx"] != 6144:
        raise RuntimeError("B 조건 문맥 길이 변경")
    original = (
        body
        if stage == "extract"
        else {**body, "options": {**options, "num_ctx": 4096}}
    )
    if signature(original) != expected:
        raise RuntimeError("E14 기준 요청과 불일치")


def run(live=False, folder=EVAL / "results", *, selective=False):
    if selective and not live:
        raise ValueError("선택 실측은 live=True로 실행하세요.")
    started_ns = perf_counter_ns()
    now = board.clock()
    data, prior = fixtures()
    reference = checked(EVAL / "experiments/e14_baseline.json", BASELINE)
    if (
        reference["dataset_sha256"] != MANIFEST
        or prior["digest"] != reference["digest"]
    ):
        raise ValueError("E14 기준 자료 불일치")
    # E14 and the frozen reference share all 20 extraction requests.
    hashes = {
        "extract": {r["id"]: r["extract_hash"] for r in prior["rows"]},
        "review": reference["review_hashes"],
    }
    digest = agent.available() if live else prior["digest"]
    if not digest:
        raise RuntimeError("로컬 qwen3:4b 연결을 확인하세요. 생성 요청 0회")
    if digest != reference["digest"]:
        raise RuntimeError("E14 모델 해시 불일치 · 생성 요청 0회")
    folder.mkdir(exist_ok=True, parents=True)
    path = folder / f"EVAL_{now:%Y%m%d_%H%M%S}_{secrets.token_hex(4)}.json"
    rows = []

    def profile(**extra):
        return dict(board.profile(dict(data["profile"], **extra)), version=1)

    base = profile()
    full = profile(**EXTRA_PROFILE)
    common = profile(**EXTRA_PROFILE, **COMMON)
    run = {
        "version": "0.4.6",
        "experiment": "E16" if not selective else "selective",
        "condition": "B" if not selective else None,
        "num_ctx": {"extract": 6144, "review": None if selective else 6144},
        "order": "interleaved" if not selective else "extract_only",
        "baseline_sha256": BASELINE,
        "baseline_result_sha256": reference["result_sha256"],
        "engine_version": "0.4.6",
        "dataset_version": "1.0.0",
        "engine_sha256": signature({n: sha(ROOT / n) for n in SOURCE_FILES}),
        "dataset_id": "recruitment-kr",
        "dataset_sha256": MANIFEST,
        "model": "qwen3:4b",
        "digest": digest,
        "reference_sha256": SAVED,
        "mode": "selective_qwen" if selective else "local_qwen" if live else "replay",
        "started": now.isoformat(),
        "extra_profile": EXTRA_PROFILE,
        "optional_profile": COMMON,
        "simulated_answers": ANSWERS,
        "review_prompt_hash": signature(agent.LOCAL_PROMPT)
        if live and not selective
        else None,
        "complete": False,
        "calls": 0,
        "rows": rows,
    }

    def checkpoint():
        save(path, run)

    def once(row, stage, fn):
        from nextmove import local_model

        start = perf_counter_ns()
        metrics = row.setdefault("timing", {})[stage] = {}
        send = local_model.request

        def guard(endpoint, body):
            key = stage + "_hash"
            if (
                key in row
                or run["calls"] >= (20 if selective else 34)
                or endpoint != "/api/chat"
                or body["model"] != "qwen3:4b"
            ):
                raise RuntimeError("추가 호출 차단")
            verify_request(body, stage, hashes[stage][row["id"]])
            row[key] = signature(body)
            metrics["num_ctx"] = body["options"]["num_ctx"]
            metrics["baseline_hash"] = hashes[stage][row["id"]]
            run["calls"] += 1
            checkpoint()
            result = timed_request(send, endpoint, body, metrics)
            metrics["done_reason"] = result.get("done_reason")
            if (
                result.get("model") != run["model"]
                or not result.get("done")
                or result.get("done_reason") == "length"
            ):
                raise RuntimeError("응답 누락·잘림 또는 모델 불일치")
            return result

        try:
            if agent.available() != digest:
                raise RuntimeError("모델 연결 또는 해시 변경")
            print(
                row["id"],
                "추출 중" if stage == "extract" else "독립 검토 중",
                flush=True,
            )
            with patch.object(local_model, "request", guard):
                result = fn()
            if stage + "_hash" not in row:
                raise RuntimeError("모델 요청 기록 누락")
            return result
        except Exception as exc:
            metrics["error"] = type(exc).__name__
            raise
        finally:
            metrics["stage_ms"] = elapsed_ms(start)
            checkpoint()

    def process(o, old):
        k = o["id"]
        a = data["annotations"][k]
        src = source(o)
        keyword = classify(src)
        route = selection_reason(src, keyword)
        r = {"id": k, "title": o["title"], "route": route, "keyword_date": resolve(src)}
        rows.append(r)
        print(k, o["title"], flush=True)
        variants = {"keyword": keyword}
        if not selective or route:
            draft = (
                once(r, "extract", lambda: agent.extract(src, diagnostics=True))
                if live
                else agent.finalize(
                    src, old["extract"]["diagnostics"]["raw"], diagnostics=True
                )
            )
            r["extract"] = draft
            if not selective:
                r["hybrid_date"] = draft["deadline_info"]
                variants["hybrid"] = draft
        variants["selective"] = r["extract"] if route else keyword
        r["selective_date"] = (
            r["extract"]["deadline_info"] if route else r["keyword_date"]
        )
        main = "selective" if selective else "hybrid"
        r["date"] = r[main + "_date"]
        checkpoint()
        if a["confirmed_end"]:
            manual = dict(a, **academic(src))
            item = assess(o, a, manual, full)
            r.update(
                manual_extra=item["decision"],
                checks=item["checks"],
                manual=assess(o, a, a, base)["decision"],
            )
            if live and not selective:
                moment = datetime.fromisoformat(a["at"])
                r["evidence"] = agent.review_input(item, full, moment)
                r["proposal"] = once(
                    r,
                    "review",
                    lambda: agent.review(item, full, digest, instant=moment),
                )
                r["model"] = r["proposal"]["action"]

            def score(name, fields, prof):
                try:
                    r[name] = assess(o, a, fields, prof)["decision"]
                except board.Bad as exc:
                    r[name] = "INVALID"
                    r[name + "_error"] = str(exc)

            if "hybrid" in variants:
                score("hybrid_base", variants["hybrid"], base)
            for name, fields in variants.items():
                score(name, fields, full)
                score(name + "_common", fields, common)
                score(name + "_confirmed", answered(k, fields), common)
        # Never use expected labels to select requests, questions or answers.
        t = data["expected"][k]
        r.update(expected=t["action"], end=t["deadline"])
        r["path_scores"] = {
            name: {
                f: fields[f] == a[f] if f == "kind" else set(fields[f]) == set(a[f])
                for f in FIELDS
            }
            for name, fields in variants.items()
        }
        r["fields_ok"] = r["path_scores"][main]
        checkpoint()
        print(
            k,
            r["date"]["value"] or "직접 확인",
            r.get(main, "행동 제외"),
            "누적 호출",
            run["calls"],
            flush=True,
        )

    print("NextMove v0.4.6 · 모집 공고 회귀 검사 ·", run["mode"], path, flush=True)
    if not selective:
        print(
            "B · 공고별 추출 → 독립 검토 · num_ctx 6144 · 개인 DB 미사용",
            "최대 34회" if live else "재생 · 모델 호출 0회",
            flush=True,
        )
    try:
        for o, old in zip(data["notices"], prior["rows"], strict=True):
            process(o, old)
        stats = summarize(rows)
        planned = stats["selected"] if selective else 34 if live else 0
        if run["calls"] != planned or (live and agent.available() != digest):
            raise RuntimeError("모델 해시 또는 호출 수 불일치")
        if live and not selective:
            stats["vs_e14"] = comparison(rows, reference)
        run.update(complete=True, summary=stats)
    finally:
        run.update(
            finished=board.clock().isoformat(), elapsed_ms=elapsed_ms(started_ns)
        )
        if run["complete"] and live and not selective:
            stats["vs_e14"]["elapsed_ms"] = {
                "before": reference["elapsed_ms"],
                "current": run["elapsed_ms"],
                "delta": round(run["elapsed_ms"] - reference["elapsed_ms"], 3),
            }
        checkpoint()
    print(
        "호출",
        run["calls"],
        "마감",
        stats["deadlines"],
        "/14 · 오입력",
        stats["wrong_date"],
        "· 보류",
        stats["safe"],
        "/6",
    )
    for name, score in stats["actions"].items():
        print(
            name,
            score["matches"],
            "/14 · 무효",
            score["invalid"],
            "· 오추천",
            score["false_positive"],
            "· 추천 누락",
            score["missed"],
        )
    print(
        "전체 경과",
        round(run["elapsed_ms"] / 1000, 2),
        "초 · 선택 추출 대상",
        stats["selected"],
        "/20",
    )
    for name, record in stats["timing"].items():
        print(
            name,
            record["calls"],
            "회 · 평균 요청 대기",
            record["request_ms"]["mean"],
            "ms",
        )
    if "vs_e14" in stats:
        delta = stats["vs_e14"]
        for group, timing in delta["timing"].items():
            wait = timing["request_ms"]
            print(
                group,
                "요청 합계(ms) · v0.4.5",
                wait["before"],
                "→",
                wait["current"],
                "· 차이",
                wait["delta"],
            )
        print("마감·분류 정오·행동 변화", len(delta["changes"]), "개")
        for change in delta["changes"]:
            print(
                change["id"], change["field"], change["before"], "→", change["current"]
            )
    print("결과", path)
    return run, path


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    group = parser.add_mutually_exclusive_group()
    group.add_argument(
        "--qwen", action="store_true", help="로컬 추출 20회 + 별도 행동 검토 14회"
    )
    group.add_argument(
        "--selective", action="store_true", help="선택 추출만 실측, 독립 검토 생략"
    )
    args = parser.parse_args()
    run(args.qwen or args.selective, selective=args.selective)
