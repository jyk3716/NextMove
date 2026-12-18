"""E16 comparison against verified E14 measurements. All durations in ms."""

from statistics import median

ACTIONS = ("hybrid", "hybrid_common", "hybrid_confirmed", "model")


def outcome(row):
    return {
        "deadline": row["date"]["value"],
        **row["fields_ok"],
        **{key: row[key] for key in ACTIONS if row["end"]},
    }


def durations(rows):
    def group(samples):
        result = {}
        for key in ("stage_ms", "request_ms", "load_ms", "prompt_eval_ms", "eval_ms"):
            values = [s.get(key) for s in samples]
            complete = values and None not in values
            result[key] = round(sum(values), 3) if complete else None
            if key == "load_ms":
                result["median_load_ms"] = (
                    round(median(values), 4) if complete else None
                )
        return result

    calls = [
        (stage, r["timing"][stage])
        for r in rows
        for stage in ("extract", "review")
        if stage in r["timing"]
    ]
    return {
        "all": group([s for _, s in calls]),
        "without_first": group([s for _, s in calls[1:]]),
        **{
            stage: group([s for name, s in calls if name == stage])
            for stage in ("extract", "review")
        },
    }


def comparison(rows, reference):
    timing = {}
    for group, measures in durations(rows).items():
        timing[group] = {}
        for key, current in measures.items():
            before = reference["timing"][group][key]
            timing[group][key] = {
                "before": before,
                "current": current,
                "delta": round(current - before, 3) if current is not None else None,
            }

    changes = []
    for row in rows:
        k = row["id"]
        for field, current in outcome(row).items():
            before = reference["outcomes"][k][field]
            if current == before:
                continue
            target = (
                (row["end"] or "")
                if field == "deadline"
                else (row["expected"] if field in ACTIONS else True)
            )
            changes.append(
                {
                    "id": k,
                    "field": field,
                    "before": before,
                    "current": current,
                    "was_correct": before == target,
                    "is_correct": current == target,
                }
            )
    return {"timing": timing, "changes": changes}
