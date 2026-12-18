"""E18. Manual evidence labels are specific to the two pinned runs, never service inputs."""

from pathlib import Path

from scripts import evaluate_047 as prior


def audit(rows, cases, label):
    # E14 R12's compound negation admits two readings. Do not count as clean.
    ambiguous = {"R12"} if label == "E14" else set()
    wrong_evidence = {"R08", "R09", "R10", "R11"}
    groups = {
        key: []
        for key in (
            "action_match",
            "blocked_match",
            "clean",
            "blocked_clean",
            "wrong_pass",
            "ambiguous",
            "with_checklist",
            "blocked_checklist",
        )
    }
    for row in rows:
        key, result = row["id"], row["result"]
        blocked = result["guard"]["blocked"]
        if result["correct"]:
            groups["action_match"].append(key)
            if blocked:
                groups["blocked_match"].append(key)
        if key in ambiguous:
            groups["ambiguous"].append(key)
        elif result["correct"] and key not in wrong_evidence:
            groups["clean"].append(key)
            if blocked:
                groups["blocked_clean"].append(key)
        elif not blocked:
            groups["wrong_pass"].append(key)
        if cases[key]["item"]["artifact"]:
            groups["with_checklist"].append(key)
            if blocked:
                groups["blocked_checklist"].append(key)
    return groups


def replay(folder):
    cases, ref = prior.inputs()
    found = prior.replay(folder, cases, ref)
    return {
        label: {"sha256": entry["sha256"], **audit(entry["rows"], cases, label)}
        for label, entry in found.items()
    }


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--reference-dir", type=Path, default=prior.RESULTS)
    reports = replay(parser.parse_args().reference_dir)
    for name in ("E16", "E14"):
        print(name, reports.get(name, "전체 실측 원본 없음 · 미평가"))
