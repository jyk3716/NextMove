"""E45. Paired reading task on synthetic notices, offline, no stored answers."""
import json
from datetime import timedelta
from pathlib import Path
from random import SystemRandom
from tempfile import TemporaryDirectory
from time import perf_counter

from scripts.checks.auto_review import NOW
from service import scout


def task(day, order):
    moment = NOW + timedelta(days=day)
    records = scout.scenario(moment, "earlier")
    rows = [records[i] for i in order]
    with TemporaryDirectory() as root:
        db = scout.WatchBoard(Path(root)/"trial.db")
        state = db.action("mine", now=moment)
        scout.ingest(state, rows, [dict(site="demo", status="ok", read=3)], moment)
    cards = state["radar"]["cards"]
    manual, assisted, expected = [], [], []
    labels = dict(SILENT="제외", DEFER="확인 필요", RECOMMEND="추천")
    for n, row in enumerate(rows, 1):
        card = cards[scout.identity(row["url"])]
        manual.append(f"[{n}] {row['source']}")
        assisted.append(f"[{n}] {row['title']} · {labels[card['decision']]}\n{card['reason']}")
        if card["decision"] == "RECOMMEND":
            assisted.append("접수 마감 " + card["fields"]["deadline"].replace("T", " "))
    expected = [str(order.index(i)+1) for i in (2, 1)]
    expected.append((moment+timedelta(days=3)).strftime("%m%d"))
    return dict(manual="\n\n".join(manual), assisted="\n\n".join(assisted), expected=expected)


def measure(read=input, clock=perf_counter, rng=None):
    rng = rng or SystemRandom()
    days = rng.sample([0, 2, 4, 6], 2)
    modes = rng.sample(["manual", "assisted"], 2)
    result = []
    print("가상 재학생 · 일반 KDT 수료, 심화 미수강, 내일배움카드 보유 여부 미확인")
    print("추천할 공고 번호, 확인이 필요한 공고 번호, 추천 공고 접수 마감 월일 네 자리를 공백으로 구분하세요.")
    print("두 과제 모두 입력 후 Enter까지 측정합니다. 중단은 Ctrl+C입니다.")
    for mode, day in zip(modes, days):
        order = rng.sample(range(3), 3)
        case = task(day, order)
        read("\n" + ("직접 읽기" if mode == "manual" else "판단 요약 읽기") + " · Enter로 시작 ")
        start = clock()
        print(case[mode])
        response = read("\n번호 번호 월일 > ").split()
        seconds = round(clock()-start, 3)
        result.append(dict(mode=mode, day=day, order=order, correct=response == case["expected"], seconds=seconds))
    return result


if __name__ == "__main__":
    print(json.dumps(measure(), ensure_ascii=False, indent=2))
    print("두 과제가 모두 맞을 때만 읽기 시간을 비교하세요. 검색·설치·모델 실행 시간은 포함하지 않습니다.")
