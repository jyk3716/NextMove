"""Revalidate previously saved facts. This does not run the language model."""

import sys
import json
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from nextmove.runtime import ROOT, context, materialize
from nextmove.policy import assess
from nextmove.store import Store


def verify(path):
    old = json.loads(Path(path).read_text(encoding="utf-8-sig"))
    assert old["version"] == "0.2.0" and old["mode"] == "gemini_live"
    events = json.loads((ROOT / "fixtures/events.json").read_text(encoding="utf8"))
    profile = json.loads((ROOT / "fixtures/profile.json").read_text(encoding="utf8"))
    store = Store(":memory:")
    for row in old["events"]:
        event = next(e for e in events if row["event_id"] == e["id"])
        a = row["assessment"]
        submission = {
            k: a[k]
            for k in [
                "program_type",
                "topics",
                "checklist",
                "proposed_action",
                "rationale",
            ]
        }
        submission["requirements"] = [r["kind"] for r in a["rules"]]
        raw, prev, p = context(event, profile, store.latest(event["notice_id"]))
        faq = (
            (ROOT / "fixtures/faqs" / event["faq"]).read_text(encoding="utf8")
            if event.get("faq")
            else ""
        )
        r = assess(p, event, raw, faq, prev, materialize(raw, faq, submission))
        assert a["deadline"] == r["assessment"]["deadline"]
        store.record(r)
        for key in [
            "decision",
            "reason",
            "eligibility",
            "notifications",
            "artifacts",
            "fingerprint",
        ]:
            if r[key] != row[key]:
                raise AssertionError((row["event_id"], key))
        print(row["event_id"], r["decision"], r["reason"], "PASS")
    store.close()
    all_rows = old["events"] + ([old["error"]] if old.get("error") else [])
    for k in ("input_tokens", "output_tokens", "total_tokens"):
        print(k, sum(u[k] for r in all_rows for u in r["usage"]))
    print("calls", sum(r["model_calls"] for r in all_rows))
    print(
        "completed_seconds", round(sum(r["elapsed_seconds"] for r in old["events"]), 2)
    )


if __name__ == "__main__":
    verify(sys.argv[1])
