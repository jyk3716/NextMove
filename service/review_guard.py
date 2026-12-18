"""Compare a proposal with local facts. Never infer eligibility from model prose."""

import re

# Only parse bounded, explicit assertions. Absence of a finding is not verification.
COUNT = re.compile(
    r"(불충족|미확인)\s*(?:항목|수)?\s*[이가은는도:]?\s*"
    r"(없|\d+)(?:\s*[개건])?(?:\s*\(([^()]{1,80})\))?"
)
TOPIC = re.compile(
    r"관심\s*(?:분야|주제)\s*[가와는도]?\s*(?:모두\s*)?"
    r"(?:충족|일치)(?:되|하)?(지\s*않|하지\s*않|하지\s*못|되지\s*않)?"
)
TOPIC_COUNT = re.compile(r"겹치는\s*주제[가는:]?\s*(없|\d+)")
ALIASES = {
    "학과": "department",
    "계열": "department",
    "소속대학": "school_only",
    "대상대학": "school_only",
    "졸업월": "graduation_range",
    "학교추천": "nomination",
    "내일배움카드": "card_holder",
}


RULE_STATE = re.compile(
    r"(학과|계열|소속 대학|대상 대학|졸업월|학교 추천|내일배움카드|[a-z]+_[a-z_]+)"
    r"(?:\s*(?:제한|조건|요건))?\s*[이가은는:]?\s*(불충족|미확인|충족)(?!하지|되지|하진)"
)


def rule_key(label, checks):
    compact = "".join(label.split())
    if compact in checks or re.fullmatch("[a-z]+_[a-z_]+", compact):
        return compact
    for name, key in ALIASES.items():
        if compact.startswith(name):
            return key
    return None


def inspect_review(item, profile, proposal):
    checks = item["checks"]
    overlap = sorted(set(item["topics"]) & set(profile["goals"]))
    text = proposal["rationale"][:500].strip()
    flags = []
    tested = 0
    for match in COUNT.finditer(text):
        state, number, labels = match.groups()
        actual = sum(value == state for value in checks.values())
        claimed = 0 if number == "없" else int(number)
        # A threshold is not a claim that the count equals the lower bound.
        if not re.match(r"\s*(이상|이하|미만|초과)", text[match.end() :]):
            tested += 1
            if actual != claimed:
                flags.append(
                    "ineligible_count" if state == "불충족" else "unknown_count"
                )
        if labels:
            for label in re.split("[,·/]", labels):
                key = rule_key(label, checks)
                if key:
                    tested += 1
                    if checks.get(key) != state:
                        flags.append("rule_state")
    for label, state in RULE_STATE.findall(text):
        tested += 1
        if checks.get(rule_key(label, checks)) != state:
            flags.append("rule_state")
    for match in TOPIC.finditer(text):
        tested += 1
        if bool(overlap) != (match[1] is None):
            flags.append("topic_match")
    for number in TOPIC_COUNT.findall(text):
        tested += 1
        if len(overlap) != (0 if number == "없" else int(number)):
            flags.append("topic_count")
    conflict = proposal["action"] != item["decision"]
    return {
        "action_conflict": conflict,
        "evidence": "conflict" if flags else "partial" if tested else "unparsed",
        "flags": sorted(set(flags)),
        "blocked": conflict or bool(flags) or not tested,
        "policy": item["decision"],
        "reason": item["reason"],
        "failed": [k for k, v in checks.items() if v == "불충족"],
        "unknown": [k for k, v in checks.items() if v == "미확인"],
        "overlap": overlap,
    }


def for_service(item, profile, proposal):
    """Preserve the independent action for audit, never publish the draft rationale."""
    audit = inspect_review(item, profile, proposal)
    result = {k: proposal[k] for k in ("action", "model", "digest", "at")}
    result.update(guard=audit, verified_message=item["message"], source=None, tasks=[])
    if item["artifact"]:
        if audit["blocked"]:
            result.update(source="retained", tasks=list(item["artifact"]["checklist"]))
        else:
            # agent.review already restricts each draft to the ordered, known documents.
            result.update(source=proposal["source"], tasks=proposal["tasks"])
    return result
