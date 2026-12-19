"""Score two local replays of the same public snapshot, including absent candidates."""
import argparse
from collections import Counter
import json
from pathlib import Path

LABELS = Path(__file__).resolve().parents[2] / "evaluation/reference/e37-labels.json"
CACHE = "dc1b6ef31f1a603c41d056447affa98b5fb7d9e3b296e1aed8690d047c9e44f6"


def score(labels, cases):
    gold = {x["key"]: x for x in labels}
    actual = {x["key"]: x for x in cases}
    if len(gold) != len(labels) or len(actual) != len(cases) or not actual.keys() <= gold.keys():
        raise ValueError("키 중복 또는 표본 불일치")
    counts, misses = Counter(), []
    for key, ref in gold.items():
        item = actual.get(key)
        hit = bool(item and item["decision"] in ("RECOMMEND", "UPDATE"))
        kind = {"yes": ("fn", "tp"), "no": ("tn", "fp"), "unknown": ("unresolved", "unverified_alert")}
        flag = kind[ref["label"]][int(hit)]
        counts[flag] += 1
        if flag in ("fn", "fp", "unverified_alert"):
            reason = "missing" if not item else "no_body" if not item["official"] else "decision"
            misses.append(dict(key=key, title=ref["title"], outcome=flag, stage=reason))
    tp, fp, fn, tn = (counts[k] for k in ("tp", "fp", "fn", "tn"))
    return dict(tp=tp, fp=fp, fn=fn, tn=tn, unresolved=counts["unresolved"],
                unverified_alert=counts["unverified_alert"], missing=len(gold)-len(actual),
                precision=tp/(tp+fp) if tp+fp else None, recall=tp/(tp+fn) if tp+fn else None,
                miss_rate=fn/(tp+fn) if tp+fn else None,
                accuracy=(tp+tn)/(tp+fp+fn+tn) if tp+fp+fn+tn else None, errors=misses)


def evaluate(result):
    cases = result["cases"]
    if (result.get("mode") != "offline-html" or result["hashes"]["zip"] != CACHE
            or result["repeat_alerts"] != 0 or result["personal_db"] or result["model_calls"]
            or result["unique"] != len(cases) or sum(x["official"] for x in cases) != result["official"]
            or Counter(c["decision"] for c in cases) != result["after"]
            or any(c["decision"] not in {"RECOMMEND", "UPDATE", "DEFER", "SILENT"} for c in cases)):
        raise ValueError("입력 캐시·판정 집계·반복 동작 확인 필요")
    return score(json.loads(LABELS.read_text(encoding="utf8")), cases)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("baseline", type=Path)
    parser.add_argument("candidate", type=Path)
    args = parser.parse_args()
    results = [json.loads(p.read_text(encoding="utf-8-sig")) for p in (args.baseline, args.candidate)]
    if results[0]["now"] != results[1]["now"]:
        raise ValueError("검사 시각 불일치")
    print(json.dumps(dict(zip(("before", "after"), map(evaluate, results))), ensure_ascii=False, indent=2))
