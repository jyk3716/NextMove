"""Fixed notices, one prompt, two repetitions. No DB or network in preview mode."""

import argparse
import json
from copy import deepcopy
from datetime import datetime
from unittest.mock import patch

from service import agent
from service.board import clock, ensure, evaluate, starter
from service.evaluation import output_path, save, signature

ANCHOR = "2026-12-19T00:04:33+09:00"
CLOCKS = (
    "2026-12-18T23:53:47+09:00",
    ANCHOR,
    "2026-12-19T00:04:55+09:00",
    "2026-12-19T00:05:29+09:00",
)
CASES = {
    "백엔드 엔지니어 부트캠프": ("2026-12-24 18:00 KST", "DEFER"),
    "자연어처리 연구 프로젝트": ("2027-01-02 18:00 KST", "RECOMMEND"),
}
REPEATS = 2


def conditions(precision):
    state = starter("demo", datetime.fromisoformat(ANCHOR))
    times = list(
        dict.fromkeys(
            datetime.fromisoformat(t).isoformat(timespec=precision) for t in CLOCKS
        )
    )
    constants = {}
    plan = []
    for index, iso in enumerate(times):
        instant = datetime.fromisoformat(iso)
        for title in list(CASES) if index % 2 == 0 else list(reversed(CASES)):
            deadline, expected = CASES[title]
            item = deepcopy(next(x for x in state["items"] if x["title"] == title))
            evaluate(state, item, instant)
            d = agent.review_input(item, state["profile"], instant, precision=precision)
            ensure(
                item["end"] == deadline
                and item["previous"] is None
                and d["현재 마감"] == deadline
                and d["현재 시각"] == iso
                and d["모집 상태"] == "마감 전",
                "고정 공고 조건이 변경됐습니다.",
            )
            invariant = signature({k: v for k, v in d.items() if k != "현재 시각"})
            ensure(
                constants.setdefault(title, invariant) == invariant,
                "시각 외의 입력이 달라졌습니다.",
            )
            row = {
                "title": title,
                "clock": iso,
                "deadline": deadline,
                "expected": expected,
                "policy": item["decision"],
                "policy_match": item["decision"] == expected,
                "verified_message": item["message"],
                "fixed_hash": invariant,
                "input_hash": signature(d),
            }
            plan.append((row, item, state["profile"], d))
    return plan


def summarize(rows, repeats):
    groups = {}
    for row in rows:
        groups.setdefault((row["title"], row["clock"]), []).append(row)
    result = []
    for (title, iso), values in sorted(groups.items()):
        actions = [
            r.get("model_action") for r in sorted(values, key=lambda r: r["repeat"])
        ]
        full = len(actions) == repeats and all(actions)
        result.append(
            {
                "title": title,
                "clock": iso,
                "actions": actions,
                "stable": len(set(actions)) == 1 if full else None,
            }
        )
    variation = {}
    seconds_pair = {}
    for title in CASES:
        subset = [r for r in result if r["title"] == title]
        pair = [g for g in subset if g["clock"] in CLOCKS[1:3]]
        seconds_pair[title] = (
            pair[0]["actions"][0] != pair[1]["actions"][0]
            if len(pair) == 2 and all(g["stable"] for g in pair)
            else None
        )
        variation[title] = (
            len({r["actions"][0] for r in subset}) > 1
            if len(subset) > 1 and all(r["stable"] for r in subset)
            else None
        )
    return {
        "completed": sum(bool(r.get("model_action")) for r in rows),
        "matches": sum(r.get("match") is True for r in rows),
        "calls": sum(r["calls"] for r in rows),
        "groups": result,
        "changed_across_times": variation,
        "changed_within_minute": seconds_pair,
    }


def experiment(path, precision="minutes", live=False):
    plan = conditions(precision)
    digest = agent.available() if live else None
    if live and not digest:
        raise ValueError(
            "Ollama에서 로컬 qwen3:4b를 확인하세요. 모델 요청은 없었습니다."
        )
    rows = []
    out = {
        "version": "0.4.5",
        "mode": "fixed_deadline" if live else "offline_plan",
        "started": clock().isoformat(),
        "precision": precision,
        "model": "qwen3:4b" if live else None,
        "digest": digest,
        "anchor": ANCHOR,
        "prompt": "044",
        "prompt_hash": signature(agent.LOCAL_PROMPT),
        "repeats": REPEATS if live else 0,
        "planned": len(plan) * REPEATS if live else 0,
        "conditions": [x[0] for x in plan],
        "rows": rows,
        "complete": False,
    }
    print("가상 공고 2건 · 마감 고정 · 현재 시각만 변경 · 개인 DB 사용 안 함")
    for r, *_ in plan:
        print(
            r["clock"],
            r["title"],
            "마감",
            r["deadline"],
            "정책",
            r["policy"],
            "/ 기대",
            r["expected"],
        )
    if not live:
        out.update(complete=True, summary=summarize([], 0))
        save(path, out)
        print("입력 대조 완료 · 모델 호출 0회 · 모델 성능은 평가하지 않았습니다.")
        return out
    from nextmove import local_model

    class ControlError(ValueError):
        pass

    def require(condition, reason):
        if not condition:
            raise ControlError(reason)

    send = local_model.request
    fixed, exact = {}, {}
    print(
        "각 조건 2회 · 최대",
        out["planned"],
        "회 · 중단 시 완료한 행만 남습니다.",
        flush=True,
    )
    for rep in range(REPEATS):
        for base, item, profile, d in plan if rep % 2 == 0 else reversed(plan):
            ensure(
                agent.available() == digest,
                "모델 연결 또는 해시 변경으로 중단했습니다.",
            )
            row = dict(base, repeat=rep + 1, calls=0)

            def guarded(endpoint, body, row=row, d=d):
                require(endpoint == "/api/chat" and not row["calls"], "추가 호출 차단")
                check = deepcopy(body)
                system, user = check["messages"]
                require(
                    system["role"] == "system"
                    and user["role"] == "user"
                    and agent.LOCAL_PROMPT in system["content"]
                    and user["content"] == json.dumps(d, ensure_ascii=False),
                    "실제 요청과 계획이 다릅니다.",
                )
                user["content"] = json.dumps(
                    {**d, "현재 시각": "<clock>"}, ensure_ascii=False
                )
                h = signature(check)
                require(
                    fixed.setdefault(row["title"], h) == h,
                    "시간 이외의 요청이 달라져 중단했습니다.",
                )
                k = (row["title"], row["clock"])
                full = signature(body)
                require(
                    exact.setdefault(k, full) == full,
                    "반복 입력이 달라져 중단했습니다.",
                )
                row.update(
                    request_hash=full,
                    request_fixed_hash=h,
                    system_hash=signature(system),
                    calls=1,
                )
                return send(endpoint, body)

            print(
                f"{len(rows) + 1}/{out['planned']}",
                row["title"],
                row["clock"],
                "반복",
                rep + 1,
                flush=True,
            )
            try:
                with patch.object(local_model, "request", guarded):
                    ans = agent.review(
                        item,
                        profile,
                        digest,
                        instant=datetime.fromisoformat(row["clock"]),
                        precision=precision,
                    )
                ensure(row["calls"] == 1, "실제 요청을 확인할 수 없습니다.")
                row.update(
                    model_action=ans["action"],
                    rationale=ans["rationale"],
                    match=ans["action"] == row["expected"],
                )
            except ControlError:
                raise
            except Exception as exc:
                if not row["calls"]:
                    raise
                row["error"] = type(exc).__name__
            rows.append(row)
            print(
                "  제안",
                row.get("model_action", "미완료"),
                "/ 기대",
                row["expected"],
                flush=True,
            )
            out["summary"] = summarize(rows, REPEATS)
            out["complete"] = len(rows) == out["planned"] == out["summary"]["completed"]
            if len(rows) != out["planned"]:
                out["summary"]["changed_across_times"] = dict.fromkeys(CASES)
            save(path, out)
    if precision == "seconds":
        for title, changed in out["summary"]["changed_within_minute"].items():
            print(
                title,
                "00:04:33 ↔ 00:04:55",
                {True: "행동 다름", False: "행동 동일", None: "판정 보류"}[changed],
            )
    for group in out["summary"]["groups"]:
        print(
            group["title"],
            group["clock"],
            " / ".join(x or "미완료" for x in group["actions"]),
        )
    for title, changed in out["summary"]["changed_across_times"].items():
        print(
            title,
            "시각 간 행동 차이",
            {True: "있음", False: "없음", None: "판정 보류"}[changed],
        )
    print("선별 사례의 반복 관찰입니다. 전체 정확도나 인과관계로 해석하지 마세요.")
    return out


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--run", action="store_true")
    parser.add_argument("--seconds", action="store_true")
    args = parser.parse_args()
    path = output_path(
        ("CLOCK_SEC" if args.seconds else "CLOCK_MIN") if args.run else "PLAN"
    )
    print("결과 저장 위치", path, flush=True)
    try:
        out = experiment(path, "seconds" if args.seconds else "minutes", args.run)
    except (ValueError, OSError, ImportError, KeyboardInterrupt) as exc:
        print("실험 중단", str(exc) or type(exc).__name__)
        return 1
    return int(
        not out["complete"] or not all(c["policy_match"] for c in out["conditions"])
    )


if __name__ == "__main__":
    raise SystemExit(main())
