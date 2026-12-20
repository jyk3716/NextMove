"""E63. Keep the E58 key intact. Compare board membership separately from labels."""
import json
import subprocess
from datetime import datetime

from scripts.checks import notice_audit as audit
from service import board, briefing, scout
from service.evaluation import signature

EXTRA = audit.DATA.with_name("e63-cases.json")
CHANGED = {"R06", "R08"}


def score(cases, rows, updated):
    expected = {c["id"]: ("good" if updated and c["id"] in CHANGED else c["group"]) for c in cases}
    selected = {"good", "conditional"}
    assert len(expected) == len(rows) == 14 and set(expected) == {r["id"] for r in rows}
    wanted = {k for k, v in expected.items() if v in selected}
    shown = {r["id"] for r in rows if r["group"] in selected}
    return dict(expected=len(wanted), shown=len(shown), hits=len(wanted & shown),
                missed=sorted(wanted - shown), extra=sorted(shown - wanted),
                exact=sum(r["group"] == expected[r["id"]] for r in rows),
                ordinary=sum(r["group"] == "good" for r in rows))


def examples(cases):
    states, rows = [], []
    for c in cases:
        now = datetime.fromisoformat(c["day"] + "T12:00:00+09:00")
        s = board.starter("mine", now)
        s["profile"].update(name="예시", school="단국대학교", adult="yes", citizen="yes",
                            goals=["data", "software", "ai_agent", "mobile", "embedded"])
        s.update(radar=scout.initial(), now=now.isoformat())
        record = dict(site="dev", official=True, org="공개 모집",
                      **{k: c[k] for k in ("url", "title", "source")})
        for _ in range(2):
            scout.ingest(s, [record], [], now)
        briefing.present(s)
        states.append(s)
        card, = s["radar"]["cards"].values()
        b = card["brief"]
        actions = [t["label"] for t in b["tasks"] if t["kind"] == "준비"]
        rows.append(dict(id=c["id"], decision=card["decision"], tasks=actions, facts=b["facts"],
                         missing=[t for t in c["tasks"] if not any(t in label for label in actions)],
                         repeat=s["radar"]["alerts"]))
    groups = json.loads(subprocess.check_output(["node", "-e", audit.SELECT], cwd=board.ROOT,
                                                input=json.dumps(states).encode()))
    for row, group in zip(rows, groups, strict=True):
        row["group"] = group
    return rows


def run():
    cases = json.loads(audit.DATA.read_bytes())
    extra = json.loads(EXTRA.read_bytes())
    original = json.loads(audit.DATA.with_name("e58-results.json").read_bytes())["replay"]
    current = audit.run()
    assert original["dataset"] == current["dataset"]
    sample = [dict(c, tasks=tasks) for c, tasks in zip(
        [c for c in cases if c["id"] in CHANGED], [["지도교수", "팀원"], ["부문", "시제품"]], strict=True)]
    rows = examples(sample + extra)
    assert len({c["url"] for c in cases + extra}) == 17
    return dict(experiment="E63", mode="excerpt", calls=0, complete=True, dataset=signature(cases + extra),
                policies={label: {name: score(cases, report["rows"], updated)
                                  for name, report in [("before", original), ("after", current)]}
                          for label, updated in [("E58", False), ("E63", True)]},
                changed=sorted(CHANGED), cases=rows, regression=current["summary"])


if __name__ == "__main__":
    print(json.dumps(run(), ensure_ascii=False, indent=2))
