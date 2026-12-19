"""Check exact quotes against the original eligibility section before display."""

import json
import re

from service import clarify, conditions, evidence_search

DEFAULT = "qwen3:4b"
MODELS = (DEFAULT, "qwen3.5:4b", "qwen3.5:9b")
SCHEDULE = re.compile(
    r"근무|평일|전일|종일|출석|상주|참석\s*필수|참여\s*필수|필수\s*참여|교육일|활동\s*기간|참여\s*기간|참여\s*일정|참석\s*일정|풀타임|full[ -]?time",
    re.IGNORECASE,
)


def verify(source, sections, topic, quote):
    if (
        not isinstance(topic, str)
        or topic not in clarify.TOPICS
        or not isinstance(quote, str)
        or not 5 <= len(quote.strip()) <= 180
    ):
        return "invalid"
    if quote not in source:
        return "not_in_source"
    # A quote can end in a parenthetical preference. Only its mandatory
    # prefix can supply evidence. Do not join unrelated lines.
    spans = [
        (s, opt)
        for s, opt in sections
        if quote in s or (quote.startswith(s) and len(s) >= 5)
    ]
    if not spans or any(opt for _, opt in spans):
        return "optional" if spans and all(opt for _, opt in spans) else "ambiguous"
    q = min([quote] + [s for s, _ in spans if quote.startswith(s)], key=len)
    if topic == "schedule":
        return (
            "accepted"
            if SCHEDULE.search(q) or conditions.DURATION.search(q)
            else "unrelated"
        )
    if topic == "experience" and conditions.COURSE_ONLY.search(q):
        q = conditions.COURSE_ONLY.sub("", q)
    if topic == "repeat" and conditions.REPEAT.search(q):
        return "accepted"
    if topic == "course" and not re.search(clarify.TOPICS[topic][2], q):
        # Only a unique literal course title directly qualifying the class.
        title = (
            re.escape(quote)
            + r"""[”’'"」》]?\s*(?:수업|과목|교과|강의)(?:을|를)?\s*(?:이수|수료)"""
        )
        if source.count(quote) != 1 or not re.search(
            r"""(?:^|[“‘'"「《])""" + title, spans[0][0]
        ):
            return "unrelated"
        return "accepted"
    if not re.search(
        clarify.TOPICS[topic][2] + "|" + evidence_search.RELATED[topic], q
    ):
        return "unrelated"
    return "accepted"


def inspect(source, reply, *, model=DEFAULT):
    if (
        model not in MODELS
        or reply.get("model") != model
        or reply.get("done") is not True
        or reply.get("done_reason") == "length"
    ):
        raise ValueError("모델 불일치 또는 불완전한 응답")
    data = json.loads(reply["message"]["content"])
    if (
        not isinstance(data, dict)
        or set(data) != {"candidates"}
        or not isinstance(data["candidates"], list)
        or len(data["candidates"]) > len(clarify.TOPICS)
    ):
        raise ValueError("잘못된 응답 형식")
    sections = list(conditions.clauses(source))
    hits, audit = {}, []
    for candidate in data["candidates"]:
        reason = "invalid"
        k = q = None
        if isinstance(candidate, dict) and set(candidate) == {"topic", "quote"}:
            k, q = candidate["topic"], candidate["quote"]
            reason = verify(source, sections, k, q)
            if reason == "accepted":
                if k in hits:
                    reason = "duplicate"
                else:
                    hits[k] = q
        audit.append(
            {
                "topic": k if isinstance(k, str) else None,
                "quote": q if isinstance(q, str) else None,
                "status": reason,
            }
        )
    return {
        "hits": hits,
        "audit": audit,
        "rejected": [r["status"] for r in audit if r["status"] != "accepted"],
    }


def search(source):
    from nextmove.local_model import request

    return inspect(source, request("/api/chat", evidence_search.payload(source)))
