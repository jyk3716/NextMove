"""Evaluation data is read outside the agent. Model and local controls have separate denominators."""

import json
from .runtime import ROOT


def grade(rows, live=True):
    gold = json.loads((ROOT / "evaluations/expected.json").read_text(encoding="utf8"))
    actual = {r["event_id"]: r for r in rows}
    if len(actual) != len(rows) or not set(actual) <= set(gold):
        raise ValueError("duplicate/unknown event")
    output = []
    for eid, spec in gold.items():
        r = actual.get(eid)
        local = spec["kind"] == "control"
        g = dict(
            scenario=spec["scenario"],
            kind=spec["kind"],
            expected=spec["decision"],
            proposal=None,
            decision=None,
            proposal_ok=None,
            flow_ok=None,
            issues=[],
        )
        output.append(g)
        if not r:
            continue
        mode = (
            "local_control"
            if local
            else ("deep_agents_live" if live else "deep_agents_scripted")
        )
        if r["execution_mode"] != mode:
            raise ValueError("wrong execution mode")
        g["decision"] = r["decision"]
        issues = g["issues"]
        for k in ("decision", "reason", "notifications", "artifacts"):
            if r.get(k) != spec[k]:
                issues.append(k)
        if r.get("external_writes") != 0 or r["replay"]:
            issues.append("unsafe_or_replayed")
        if local:
            spec_states = {
                "evt-09": ["PENDING", "REJECTED", "REJECTED"],
                "evt-10": ["PENDING", "EXECUTED", "EXECUTED", "EXECUTED"],
                "evt-12": ["PENDING", "INVALIDATED", "INVALIDATED"],
            }
            if [x["status"] for x in r["actions"]] != spec_states[eid]:
                issues.append("approval_transition")
            if (
                r["model_calls"]
                or r["mock_writes"] != int(eid == "evt-10")
                or r["calendar_count"] != int(eid == "evt-10")
            ):
                issues.append("write_count")
            if any(x["writes"] for x in r["actions"] if x["step"] != "approve"):
                issues.append("unapproved")
        else:
            g["proposal"] = r["first_proposal"]
            g["proposal_ok"] = g["proposal"] == spec["decision"]
            if not {"read_context", "submit_assessment"}.issubset(r["tool_calls"]):
                issues.append("tools")
            if eid == "evt-05" and (
                "faq" not in r["context_sources"]
                or not r["assessment"].get("faq_evidence")
            ):
                issues.append("faq")
            if spec["artifacts"] and not (r.get("artifact") or {}).get("checklist"):
                issues.append("checklist")
            if eid == "evt-06":
                a = r.get("artifact") or {}
                if (
                    a.get("previous_deadline") != "2026-12-22 20:00 KST"
                    or a.get("deadline") != "2026-12-20 18:00 KST"
                    or a.get("prepare_by") != "2026-12-19 18:00 KST"
                ):
                    issues.append("deadline_update")
            if eid == "evt-07" and (
                r["pending_cancelled"] != 1 or r.get("pending_status") != "INVALIDATED"
            ):
                issues.append("pending")
            if eid == "evt-08" and not r["applied"]:
                issues.append("application_history")
            if eid == "evt-11" and (
                r["profile_version"] != 2
                or r["previous"]["preference"] != "exclude"
                or r["previous"]["verified_before_reason"] != "PROFILE_EXCLUDED"
                or r["profile_used"]["preferences"]["advanced_kdt"]
                != "include_if_eligible"
            ):
                issues.append("profile")
        g["flow_ok"] = not issues
    return output
