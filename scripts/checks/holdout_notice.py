"""E68: fixed independent public-notice excerpts; no network/model/personal DB."""
import json
import subprocess
from datetime import datetime
from hashlib import sha256

from scripts.checks.notice_audit import SELECT
from service import board, briefing, scout

DATA = board.ROOT / "evaluation/reference/e68-cases.json"
SELECTED = {"good", "conditional"}


def run():
    raw = DATA.read_bytes()
    data = json.loads(raw)
    cases = data["cases"]
    assert len(cases) == len({c["url"] for c in cases}) == len({c["id"] for c in cases}) == 8
    states, rows = [], []
    for c in cases:
        now = datetime.fromisoformat(c["as_of"] + "T12:00:00+09:00")
        s = board.starter("mine", now)
        s["profile"].update(data["profile"])
        s.update(radar=scout.initial(), now=now.isoformat())
        record = dict(site="dev", official=True, org="공개 모집",
                      **{k: c[k] for k in ("url", "source", "title")})
        for _ in range(2):
            scout.ingest(s, [record], [], now)
        briefing.present(s)
        states.append(s)
        card, = s["radar"]["cards"].values()
        actual = card["brief"]["deadline"]
        expected = c.get("deadline") or c.get("deadline_date")
        date_ok = (actual == expected if "deadline" in c else
                   (actual or "")[:10] == expected) if expected else None
        rows.append(dict(id=c["id"], expected=c["group"], decision=card["decision"],
                         deadline=actual, expected_deadline=expected, date_ok=date_ok,
                         topics=card["fields"]["topics"], repeat_alerts=s["radar"]["alerts"]))
    groups = json.loads(subprocess.check_output(["node", "-e", SELECT], cwd=board.ROOT,
                                                input=json.dumps(states).encode()))
    for row, group in zip(rows, groups, strict=True):
        row["group"] = group
    summary = dict(
        exact=sum(r["group"] == r["expected"] for r in rows),
        total=len(rows),
        expected=sum(r["expected"] in SELECTED for r in rows),
        shown=sum(r["group"] in SELECTED for r in rows),
        hits=sum(r["expected"] in SELECTED and r["group"] in SELECTED for r in rows),
        false_positives=sum(r["expected"] not in SELECTED and r["group"] in SELECTED for r in rows),
        false_negatives=sum(r["expected"] in SELECTED and r["group"] not in SELECTED for r in rows),
        dates_correct=sum(r["date_ok"] is True for r in rows),
        dates_total=sum(r["date_ok"] is not None for r in rows),
        repeat_alerts=sum(r["repeat_alerts"] for r in rows))
    paths = sorted((board.ROOT / "service").glob("*.py")) + [board.ROOT / "web/discover.js"]
    hashes = {p.relative_to(board.ROOT).as_posix(): sha256(p.read_bytes().replace(b"\r\n", b"\n")).hexdigest()
              for p in paths}
    return dict(experiment="E68", mode="fixed_excerpt", complete=True, calls=0, personal_db=False,
                dataset_sha256=sha256(raw).hexdigest(),
                engine_sha256=sha256(json.dumps(hashes, sort_keys=True).encode()).hexdigest(),
                rows=rows, summary=summary)


if __name__ == "__main__":
    print(json.dumps(run(), ensure_ascii=False, indent=2))
