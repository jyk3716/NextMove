"""E46. Counterbalanced, offline human reading trial."""
from datetime import datetime
from itertools import product
import json
from random import SystemRandom
import re
from secrets import token_hex
from statistics import median
import sys
from time import perf_counter

from scripts.checks.review_sets import CONTEXT, NOW, PROFILE, SETS, prepare
from service import board
from service.evaluation import save, signature

MODES = {"manual": "직접 검토", "assisted": "NextMove 요약"}
FIELDS = {"recommend": "추천", "defer": "확인 필요", "deadline": "접수 마감"}
RESULTS = board.ROOT / "evaluation" / "results"


def schedule(rng):
    # Rotate all three roles within a pair. Each position occurs 1–2 times per mode.
    pairs = rng.sample("1234", 4)
    first = rng.sample(["manual", "assisted"] * 2, 4)
    base = rng.sample(range(3), 3)
    orders = [base[i:] + base[:i] for i in range(3)]
    orders.append(list(reversed(rng.choice(orders))))
    rng.shuffle(orders)
    rotations = [[o[1:] + o[:1], o[2:] + o[:2]] for o in orders]
    alternatives = rng.choice([seq for seq in product(*rotations)
                               if all(len(set(column)) == 3 for column in zip(*seq))])
    plan = []
    for pair, start, direct, assisted in zip(pairs, first, orders, alternatives):
        modes = list(MODES) if start == "manual" else list(reversed(MODES))
        for mode, side in zip(modes, rng.sample("AB", 2)):
            plan.append(dict(case=pair + side, mode=mode,
                             order=direct if mode == "manual" else assisted))
    return plan


def score(step, response):
    date = SETS[step["case"]][0][2]
    expected = [str(step["order"].index(i) + 1) for i in (0, 1)] + [date.replace(".", "")[-4:]]
    words = response.split()
    valid = bool(re.fullmatch(r"[123] [123] [0-9]{4}", " ".join(words)))
    fields = {key: valid and words[i] == expected[i] for i, key in enumerate(FIELDS)}
    return dict(format_ok=valid, fields=fields, correct=all(fields.values()))


def summarize(rows):
    if len(rows) != len(SETS) or {r["case"] for r in rows} != set(SETS):
        raise ValueError("세트 중복 또는 누락")
    stats = {}
    for mode in MODES:
        group = [r for r in rows if r["mode"] == mode]
        if len(group) != 4 or len({r["case"][0] for r in group}) != 4:
            raise ValueError("방식별 배정 오류")
        times = [r["seconds"] for r in group]
        correct = sum(r["correct"] for r in group)
        stats[mode] = dict(tasks=len(group), correct=correct, accuracy_pct=100 * correct / len(group),
                           field_correct={k: sum(r["fields"][k] for r in group) for k in FIELDS},
                           format_errors=sum(not r["format_ok"] for r in group),
                           median_seconds=round(median(times), 4), total_seconds=round(sum(times), 3))
    manual, assisted = (stats[m]["median_seconds"] for m in MODES)
    stats["median_reduction_pct"] = round(100 * (manual - assisted) / manual, 2) if manual else None
    return stats


def run(path, read=input, clock=perf_counter, rng=None, *, kind="simulation"):
    cases = {key: prepare(key) for key in SETS}
    plan = schedule(rng or SystemRandom())
    rows = []
    report = dict(experiment="E46", dataset="review-v1", kind=kind, fixed_at=NOW.isoformat(),
                  dataset_sha256=signature([PROFILE, CONTEXT, SETS, cases]),
                  started=board.clock().isoformat(), complete=False, planned=len(plan), rows=rows)
    save(path, report)
    print("NextMove · E46   |   가상 공고 3개씩 총 8회   |   각 회차 시작 전에 쉬어도 됩니다.")
    print(CONTEXT)
    print("자격 충족은 추천, 정보 부족은 확인 필요, 자격 불일치는 제외입니다.")
    print("추천 번호, 확인 필요 번호, 추천 공고의 접수 마감 월일을 공백으로 구분하세요.")
    print("입력 예시  2 3 0309   (3월 9일)  ·  형식 오류도 오답입니다.")
    print("공고 표시부터 답안 Enter까지 측정합니다. Ctrl+C로 중단하면 비교하지 않습니다.")
    print("입력 원문은 파일에 저장하지 않습니다. 채점 결과는 종료 후 확인하세요.")
    try:
        for n, step in enumerate(plan, 1):
            mode = step["mode"]
            items = cases[step["case"]][mode]
            body = "\n\n".join(f"[{j}] {items[i]}" for j, i in enumerate(step["order"], 1))
            read(f"\n{n}/8 · {MODES[mode]} · 준비되면 Enter > ")
            print(CONTEXT, flush=True)
            start = clock()
            print(body, flush=True)
            response = read("\n추천 번호  확인 필요 번호  추천 접수 마감(MMDD) > ")
            elapsed = round(clock() - start, 3)
            rows.append(dict(**step, seconds=elapsed, **score(step, response)))
            save(path, report)
    except (EOFError, KeyboardInterrupt):
        print("\n측정 중단 · 완료한 회차만 보관합니다.")
    if len(rows) == len(plan):
        report.update(complete=True, summary=summarize(rows))
    report["ended"] = board.clock().isoformat()
    save(path, report)
    return report


def display(report):
    if not report["complete"]:
        return
    stats = report["summary"]
    print("\n검토 결과 · 1인 가상 과제, 오답 포함, 탐색·설치·모델 실행 시간 제외")
    for mode, label in MODES.items():
        s = stats[mode]
        print(f"{label}   전체 정답 {s['correct']}/4 ({s['accuracy_pct']:g}%)   "
              f"중앙값 {s['median_seconds']:g}초   합계 {s['total_seconds']:g}초")
        print("   " + "   ".join(f"{name} {s['field_correct'][key]}/4" for key, name in FIELDS.items()))
    diff = stats["median_reduction_pct"]
    if diff is not None:
        change = "감소" if diff > 0 else "증가" if diff < 0 else "변화 없음"
        print(f"원문 대비 요약 응답 시간 중앙값 {abs(diff):g}% {change}")
    for n, row in enumerate(report["rows"], 1):
        if not row["correct"]:
            errors = [name for key, name in FIELDS.items() if not row["fields"][key]]
            print(f"{n}회차 · {MODES[row['mode']]} · 오답 항목  " +
                  (", ".join(errors) if row["format_ok"] else "입력 형식"))


def main():
    if not sys.stdin.isatty() or not sys.stdout.isatty():
        print("사람 측정은 입출력 리디렉션 없이 터미널에서 실행하세요.")
        return 2
    RESULTS.mkdir(parents=True, exist_ok=True)
    path = RESULTS / f"e46_{datetime.now(board.KST):%Y%m%d_%H%M%S}_{token_hex(4)}.json"
    print("측정 기록 위치", path)
    report = run(path, kind="human")
    display(report)
    print("저장 완료", path)
    return 0 if report["complete"] else 1
