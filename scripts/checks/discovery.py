"""Offline E29 and E30. Run python -B -m scripts.checks.discovery from repo root."""
from collections import Counter
from datetime import datetime
from hashlib import sha256
import json
from pathlib import Path
import tempfile

from service import board, notice, scout

NOW = datetime(2026, 12, 19, 11, tzinfo=board.KST)
FILES = {
    "GENERALIZATION_LIVE_20261219_103003_9263721e.json":
        "cef67f0f0755fc2971b938cdb08c863e341e3b5894f5878e2c601b368685af16",
    "GENERALIZATION_LIVE_20261219_103221_0796f432.json":
        "62a52746dd18755d2f0201bfc9a79106b6eea49ed3e449ea77cdb7d505aebc5c",
}


def replay():
    scores = []
    for name, digest in FILES.items():
        path = board.ROOT / "evaluation" / "results" / name
        if not path.exists():
            continue
        blob = path.read_bytes()
        assert sha256(blob).hexdigest() == digest
        d = json.loads(blob)
        assert d["complete"] and len(d["rows"]) == d["calls"] == 20
        assert {r["id"] for r in d["rows"]} == {f"C{i:02d}" for i in range(1, 21)}
        totals = Counter()
        for row in d["rows"]:
            props = [dict(topic=a["topic"], quote=a["quote"]) for a in row["candidates"]]
            content = json.dumps({"candidates": props}, ensure_ascii=False)
            reply = dict(model=d["model"], done=True, message=dict(content=content))
            checked = notice.checked_candidates(row["source"], reply, model=d["model"])
            found = {a["topic"] for a in checked["candidates"]}
            truth = set(row["anchors"])
            old = row["model"]
            assert set(old["matched"]) <= found
            assert found - truth <= set(old["extra"])
            totals.update(candidates=len(props), expected=len(truth), old_hits=len(old["matched"]),
                          old_extra=len(old["extra"]), hits=len(truth & found), extra=len(found - truth))
        scores.append(dict(model=d["model"], sha256=digest, **totals))
    return scores


def run():
    with tempfile.TemporaryDirectory() as tmp:
        db = scout.WatchBoard(Path(tmp) / "temporary.db")
        s = db.action("demo", now=NOW)
        records = []
        for step, cnt in [("start", 1), ("repeat", 0), ("earlier", 1), ("lost", 1), ("public", 0)]:
            s = db.action("demo", "scenario", {"step":step}, s["rev"], NOW)
            r = s["radar"]
            assert r["alerts"] == cnt
            rows = [dict(title=c["title"], decision=c["decision"], reason=c["reason"],
                         deadline=c["fields"]["deadline"], activity=c["activity"],
                         changes=c["changes"]) for c in r["cards"].values()]
            if step == "public":
                assert [c["deadline"] for c in rows] == [
                    "2027-01-07T18:00", "2026-12-21T20:00", "2026-12-01T21:00", "2026-12-04T18:00", ""]
            else:
                assert [c["decision"] for c in rows] == ["SILENT", "DEFER", {
                    "start":"RECOMMEND", "repeat":"RECOMMEND", "earlier":"UPDATE", "lost":"RETRACT"
                }[step]]
            records.append(dict(step=step, alerts=cnt, rows=rows))
        return dict(experiment="E29-E30", mode="offline", at=NOW.isoformat(),
                    model_calls=0, source_requests=0, cases=records,
                    optional_local_replays=replay(), complete=True)


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("Assertions required")
    print(json.dumps(run(), ensure_ascii=False, indent=2))
