"""Monotonic client measurements. Ollama duration fields are in nanoseconds."""

from time import perf_counter_ns


def elapsed_ms(start):
    return round((perf_counter_ns() - start) / 1_000_000, 3)


def timed_request(send, endpoint, body, metrics):
    started = perf_counter_ns()
    try:
        result = send(endpoint, body)
    finally:
        metrics["request_ms"] = elapsed_ms(started)
    for name in ("total", "load", "prompt_eval", "eval"):
        ns = result.get(name + "_duration")
        metrics[name + "_ms"] = (
            round(ns / 1_000_000, 3) if type(ns) is int and ns >= 0 else None
        )
    for name in ("prompt_eval_count", "eval_count"):
        n = result.get(name)
        metrics[name] = n if type(n) is int and n >= 0 else None
    seconds = result.get("eval_duration")
    if metrics["eval_count"] is not None and type(seconds) is int and seconds > 0:
        metrics["tokens_per_second"] = round(metrics["eval_count"] * 1e9 / seconds, 2)
    return result


def stage_summary(rows):
    from statistics import median

    stats = {}
    for stage in ("extract", "review"):
        samples = [r["timing"][stage] for r in rows if stage in r.get("timing", {})]
        if not samples:
            continue
        stats[stage] = {"calls": len(samples)}
        for key in (
            "stage_ms",
            "request_ms",
            "total_ms",
            "load_ms",
            "prompt_eval_ms",
            "eval_ms",
            "tokens_per_second",
        ):
            values = [s[key] for s in samples if s.get(key) is not None]
            if values:
                stats[stage][key] = {
                    "count": len(values),
                    "mean": round(sum(values) / len(values), 3),
                    "median": round(median(values), 3),
                }
    return stats
