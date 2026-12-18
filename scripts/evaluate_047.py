"""E17. Replay known runs offline or measure six independent reviews in AB/BA order."""

import argparse
import secrets
from pathlib import Path
from time import perf_counter_ns

from evaluation.experiments import context_046 as control
from scripts import evaluate_046 as base
from scripts.inference_timing import elapsed_ms
from service import review_guard
from service.evaluation import save, signature

IDS = ("R08", "R09", "R10", "R11", "R12", "R14")
CONTEXT = {"A": 4096, "B": 6144}
LIMIT = 24
RESULTS = base.EVAL / "results"
E16 = "694957419a4a2312c82b412184c3f6058396d9a52a9d2283c0fc54a9f5eb1e1e"


def schedule():
    return [
        {
            "round": n,
            "condition": label,
            "stage": "review",
            "id": key,
            "num_ctx": CONTEXT[label],
        }
        for n, order in enumerate(("AB", "BA"), 1)
        for label in order
        for key in IDS
    ]


def inputs():
    data, prior = base.fixtures()
    ref = base.checked(base.EVAL / "experiments/e14_baseline.json", base.BASELINE)
    if (
        signature({f: base.sha(base.ROOT / f) for f in base.SOURCE_FILES})
        != control.ENGINE
        or ref["digest"] != prior["digest"]
        or ref["dataset_sha256"] != base.MANIFEST
    ):
        raise ValueError("E16 기준 엔진·모델·자료 불일치")
    profile = {
        **base.board.profile({**data["profile"], **base.EXTRA_PROFILE}),
        "version": 1,
    }
    cases = {}
    for notice, old in zip(data["notices"], prior["rows"], strict=True):
        key = notice["id"]
        ann = data["annotations"][key]
        if not ann["confirmed_end"]:
            continue
        fields = {**ann, **base.academic(base.source(notice))}
        cases[key] = {
            "notice": notice,
            "annotation": ann,
            "profile": profile,
            "item": base.assess(notice, ann, fields, profile),
            "expected": data["expected"][key],
            "extract_hash": old["extract_hash"],
            "sample": old["extract"]["diagnostics"]["raw"],
            "review_hash": ref["review_hashes"][key],
        }
    if len(cases) != 14 or not set(IDS) <= cases.keys():
        raise ValueError("독립 검토 대상 불일치")
    return cases, ref


def score(case, proposal):
    audit = review_guard.inspect_review(case["item"], case["profile"], proposal)
    expected = case["expected"]["action"]
    return {
        "action": proposal["action"],
        "rationale": proposal["rationale"],
        "expected": expected,
        "correct": proposal["action"] == expected,
        "guard": audit,
        "verified_message": case["item"]["message"],
    }


def summarize(rows):
    scores = [row["result"] for row in rows]
    return {
        "total": len(scores),
        "matches": sum(r["correct"] for r in scores),
        "false_positive": sum(
            r["action"] == "RECOMMEND" and not r["correct"] for r in scores
        ),
        "missed": sum(
            r["expected"] == "RECOMMEND" and not r["correct"] for r in scores
        ),
        "policy_matches": sum(r["guard"]["policy"] == r["expected"] for r in scores),
        "action_conflicts": sum(r["guard"]["action_conflict"] for r in scores),
        "evidence_conflicts": sum(r["guard"]["evidence"] == "conflict" for r in scores),
        "correct_but_conflicting": sum(
            r["correct"] and r["guard"]["evidence"] == "conflict" for r in scores
        ),
        "unparsed": sum(r["guard"]["evidence"] == "unparsed" for r in scores),
        "blocked": sum(r["guard"]["blocked"] for r in scores),
    }


def replay(folder, cases, ref):
    """Read only exact E14/E16 snapshots. Never use the most recent file as a substitute."""
    targets = {ref["result_sha256"]: "E14", E16: "E16"}
    found = {}
    for path in folder.glob("EVAL_*.json"):
        if path.is_symlink() or not path.is_file() or path.stat().st_size > 500000:
            continue
        digest = base.sha(path)
        if digest not in targets:
            continue
        report = base.checked(path, digest)
        if (
            not report["complete"]
            or report["calls"] != 34
            or report["mode"] != "local_qwen"
        ):
            raise ValueError("전체 실측 파일이 아닙니다.")
        rows = []
        for row in report["rows"]:
            key = row["id"]
            if key in cases:
                if (
                    row["checks"] != cases[key]["item"]["checks"]
                    or row["manual_extra"] != cases[key]["item"]["decision"]
                ):
                    raise ValueError("기준 검토와 재구성한 정책 불일치")
                rows.append({"id": key, "result": score(cases[key], row["proposal"])})
        if [row["id"] for row in rows] != list(cases):
            raise ValueError("독립 검토 누락")
        found[targets.pop(digest)] = {
            "sha256": digest,
            "rows": rows,
            "summary": summarize(rows),
        }
        if not targets:
            break
    return found


def compare(rows):
    if [
        {k: row[k] for k in job} for row, job in zip(rows, schedule(), strict=True)
    ] != schedule():
        raise ValueError("호출 순서 또는 표본 불일치")
    summary = {}
    for label in CONTEXT:
        group = [r for r in rows if r["condition"] == label]
        first, second = group[: len(IDS)], group[len(IDS) :]
        summary[label] = {
            **summarize(group),
            "timing": control.totals(group),
            "changed": {
                field: [
                    x["id"]
                    for x, y in zip(first, second, strict=True)
                    if x["result"][field] != y["result"][field]
                ]
                for field in ("action", "rationale")
            },
        }
    summary["between"] = {}
    for n in (1, 2):
        by_label = {
            label: {
                r["id"]: r["result"]
                for r in rows
                if r["round"] == n and r["condition"] == label
            }
            for label in CONTEXT
        }
        summary["between"][str(n)] = {
            field: [
                k for k in IDS if by_label["A"][k][field] != by_label["B"][k][field]
            ]
            for field in ("action", "rationale")
        }
    return summary


def display(label, stats):
    print(
        label,
        "제안 일치",
        stats["matches"],
        "/",
        stats["total"],
        "오추천",
        stats["false_positive"],
        "설명 충돌",
        stats["evidence_conflicts"],
        "정답 중 설명 충돌",
        stats["correct_but_conflicting"],
        "판독 불가",
        stats["unparsed"],
        "정책 일치",
        stats["policy_matches"],
        flush=True,
    )


def run(*, live=False, folder=RESULTS, reference_dir=None):
    cases, ref = inputs()
    digest = ref["digest"]
    jobs = schedule()
    now = base.board.clock()
    folder.mkdir(parents=True, exist_ok=True)
    prefix = "GUARD" if live else "GUARD_CHECK"
    path = folder / f"{prefix}_{now:%Y%m%d_%H%M%S}_{secrets.token_hex(4)}.json"
    files = (
        "scripts/evaluate_047.py",
        "service/review_guard.py",
        "evaluation/experiments/context_046.py",
        "service/app.py",
    )
    report = {
        "version": "0.4.7",
        "experiment": "E17",
        "mode": "local_qwen" if live else "offline",
        "started": now.isoformat(),
        "model": "qwen3:4b",
        "digest": digest,
        "engine_sha256": control.ENGINE,
        "dataset_version": "1.0.0",
        "dataset_sha256": base.MANIFEST,
        "source_sha256": {f: base.sha(base.ROOT / f) for f in files},
        "review_prompt_hash": signature(base.agent.LOCAL_PROMPT),
        "schedule": jobs,
        "calls": 0,
        "limit": LIMIT,
        "complete": False,
        "rows": [],
    }
    print("NextMove v0.4.7 · E17 · 개인 DB 미사용", path, flush=True)
    start = perf_counter_ns()
    save(path, report)
    try:
        if not live:
            report["replay"] = replay(reference_dir or folder, cases, ref)
            for label in ("E14", "E16"):
                if label in report["replay"]:
                    display(label, report["replay"][label]["summary"])
                else:
                    print(label, "원본 실측 파일 없음 · 해당 재생 생략")
            print(
                "AB → BA ·", *IDS, "· A 4096 / B 6144 · 실측 계획 24회 · 실제 호출 0회"
            )
        else:
            if base.agent.available() != digest:
                raise RuntimeError("E14와 동일한 로컬 모델이 필요합니다. 생성 요청 0회")
            hashes = control.prepare({k: cases[k] for k in IDS}, digest)
            for i, job in enumerate(jobs, 1):
                if report["calls"] >= LIMIT:
                    raise RuntimeError("검토 한도 초과")
                row = dict(job)
                report["rows"].append(row)
                print(
                    f"{i}/24 · {job['round']}회차 {job['condition']} · {job['id']} · num_ctx={job['num_ctx']}",
                    flush=True,
                )
                case = cases[job["id"]]
                control.measure(row, case, digest, hashes, report, path)
                row["result"] = score(case, row["result"])
                result = row["result"]
                print(
                    "제안",
                    result["action"],
                    "정책",
                    result["guard"]["policy"],
                    "설명",
                    result["guard"]["evidence"],
                    flush=True,
                )
                save(path, report)
            if report["calls"] != LIMIT or base.agent.available() != digest:
                raise RuntimeError("모델 해시 또는 호출 수 불일치")
            report["summary"] = compare(report["rows"])
            for label in CONTEXT:
                stats = report["summary"][label]
                display(label, stats)
                print("반복 시 변화", stats["changed"])
            print("조건 간 변화", report["summary"]["between"])
        report["complete"] = True
    except (Exception, KeyboardInterrupt) as exc:
        report["error"] = type(exc).__name__
        print("중단 · 미완료 기록", path, flush=True)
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
    mode.add_argument("--run", action="store_true", help="검토만 24회 실측")
    mode.add_argument(
        "--reference-dir", type=Path, help="기존 E14·E16 실측 파일이 있는 폴더"
    )
    args = parser.parse_args()
    run(live=args.run, reference_dir=args.reference_dir)
