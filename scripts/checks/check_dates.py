"""No network. Selected lines from three public notices, not full document benchmarks."""

import json
from pathlib import Path
from service.deadlines import resolve


def public_cases():
    return json.loads(
        (Path(__file__).resolve().parents[2] / "tests" / "public_dates.json").read_text(
            encoding="utf-8"
        )
    )


def main():
    n = 0
    cases = public_cases()
    for item in cases:
        meta = resolve(item["excerpt"])
        ok = (
            meta["value"] == item["expected"]
            and bool(meta["warning"]) == item["warning"]
            and bool(meta["quote"])
            and meta["quote"] in item["excerpt"]
        )
        n += int(ok)
        print("PASS" if ok else "FAIL", item["title"], meta["value"], meta["warning"])
    print(f"공개 공고 발췌문 마감 확인 {n}/{len(cases)} · 모델 호출 없음")
    return int(n != len(cases))


if __name__ == "__main__":
    raise SystemExit(main())
