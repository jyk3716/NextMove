"""Fixture-oriented decision guard. No LLM or I/O; never accesses expected labels."""

from datetime import datetime, timezone, timedelta
import hashlib
import re

KST = timezone(timedelta(hours=9))
TYPES = {"non_kdt", "regular_kdt", "advanced_kdt", "card_other"}
RULES = {
    "graduated": ("undergraduate", False),
    "undergraduate": ("undergraduate", True),
    "regular_unused": ("regular_kdt_completed", False),
    "regular_completed": ("regular_kdt_completed", True),
    "advanced_unused": ("advanced_kdt_used", False),
    "card_holder": ("card_holder", True),
    "prior_training_unknown": (None, None),
    "other_unknown": (None, None),
    "no_training_restriction": (None, None),
}
TOPICS = {"ai_agent", "nlp", "backend", "web_development", "other"}


class InvalidAssessment(ValueError):
    pass


def source_deadline(raw):
    """Only the unique, complete KST field of the current notice is authoritative."""
    lines = [line for line in raw.splitlines() if re.match(r"^\s*마감\s*[:：]", line)]
    if len(lines) != 1:
        raise InvalidAssessment(
            "SOURCE_DEADLINE_DUPLICATE" if lines else "SOURCE_DEADLINE_MISSING"
        )
    match = re.fullmatch(
        r"마감: ([0-9]{4}-[0-9]{2}-[0-9]{2} [0-9]{2}:[0-9]{2} KST)", lines[0]
    )
    if not match:
        raise InvalidAssessment("SOURCE_DEADLINE_INVALID")
    try:
        datetime.strptime(match[1], "%Y-%m-%d %H:%M KST")
    except ValueError as exc:
        raise InvalidAssessment("SOURCE_DEADLINE_INVALID") from exc
    return match[1]


def fingerprint(raw):
    # Cosmetic heading change only: broader semantic diff is not implemented yet.
    return hashlib.sha256(
        "\n".join(
            x.strip() for x in raw.splitlines() if x.strip() and not x.startswith("# ")
        ).encode()
    ).hexdigest()


def _quote(value, sources):
    if (
        not isinstance(value, str)
        or len(value.strip()) < 5
        or not any(value in s for s in sources)
    ):
        raise InvalidAssessment(
            "근거 인용이 조회한 원문 또는 FAQ의 정확한 부분 문자열이 아닙니다."
        )


def assess(profile, event, raw, faq, prior, a, *, additional_checks=None):
    """Validate model-extracted facts and derive the action. Unknown is not False."""
    sources = [raw] + ([faq] if faq else [])
    if a.get("program_type") not in TYPES:
        raise InvalidAssessment("알 수 없는 과정 유형")
    for key in ["type_quote", "deadline_quote", "topic_quote", "deliverables_quote"]:
        _quote(a.get(key), sources)
    deadline = a.get("deadline")
    if deadline != source_deadline(raw) or a["deadline_quote"] != f"마감: {deadline}":
        raise InvalidAssessment("마감일 문자열과 인용 근거가 불일치")
    try:
        end = datetime.strptime(deadline, "%Y-%m-%d %H:%M KST").replace(tzinfo=KST)
        now = datetime.fromisoformat(event["at"])
    except (TypeError, ValueError) as exc:
        raise InvalidAssessment("마감일/이벤트 시각 형식 오류") from exc
    if now.tzinfo is None:
        raise InvalidAssessment("이벤트 시각에 시간대 필요")
    rules = a.get("rules")
    topics = a.get("topics")
    checklist = a.get("checklist")
    if not isinstance(rules, list) or not rules:
        raise InvalidAssessment("자격 검토 누락")
    if (
        not isinstance(topics, list)
        or not topics
        or any(t not in TOPICS for t in topics)
    ):
        raise InvalidAssessment("주제 분류 오류")
    if (
        not isinstance(checklist, list)
        or not checklist
        or any(not isinstance(x, str) or not x.strip() for x in checklist)
    ):
        raise InvalidAssessment("준비 체크리스트 누락")

    kinds = set()
    reasons = []
    for rule in rules:
        if not isinstance(rule, dict) or rule.get("kind") not in RULES:
            raise InvalidAssessment("지원 조건 분류 오류")
        _quote(rule.get("quote"), sources)
        kind = rule["kind"]
        kinds.add(kind)
        field, expected = RULES[kind]
        if field is None:
            # Only host-supplied comparisons may replace a placeholder.
            resolved = kind in ("other_unknown", "prior_training_unknown") and kind in (
                additional_checks or {}
            )
            if kind != "no_training_restriction" and not resolved:
                reasons.append(("UNKNOWN", kind))
        else:
            actual = profile.get(field)
            if actual is None:
                reasons.append(("UNKNOWN", kind))
            elif actual is not expected:
                reasons.append(("INELIGIBLE", kind))
    # Only the host can supply comparisons. Ignore model-supplied checks in a.
    for key, status in (additional_checks or {}).items():
        if status == "불충족":
            reasons.append(("INELIGIBLE", key))
        elif status != "충족":
            reasons.append(("UNKNOWN", key))
    # Generic user confirmation cannot establish the funding-specific rule.
    if (additional_checks or {}).get("other_unknown") == "충족":
        kinds.discard("other_unknown")
    # Prevent missing eligibility checks for the funded-course types used in this PoC.
    if a["program_type"] == "regular_kdt" and not kinds.intersection(
        {"regular_unused", "no_training_restriction", "other_unknown"}
    ):
        reasons.append(("UNKNOWN", "regular_eligibility_missing"))
    if a["program_type"] == "advanced_kdt" and not kinds.intersection(
        {"advanced_unused", "no_training_restriction", "other_unknown"}
    ):
        reasons.append(("UNKNOWN", "advanced_eligibility_missing"))
    if a["program_type"] == "card_other" and not kinds.intersection(
        {"prior_training_unknown", "no_training_restriction", "other_unknown"}
    ):
        reasons.append(("UNKNOWN", "card_reparticipation_missing"))
    eligibility = (
        "INELIGIBLE"
        if any(x[0] == "INELIGIBLE" for x in reasons)
        else "UNKNOWN"
        if reasons
        else "ELIGIBLE"
    )

    active = prior and prior["decision"] in ("RECOMMEND", "UPDATE")
    old_deadline = (
        prior.get("deadline") or (prior.get("artifact") or {}).get("deadline")
        if active
        else None
    )
    if event.get("applied"):
        decision, reason = "SILENT", "ALREADY_APPLIED"
    elif active and eligibility == "INELIGIBLE":
        decision, reason = "RETRACT", "LOST_ELIGIBILITY"
    elif active and now >= end:
        decision, reason = "RETRACT", "CLOSED"
    elif now >= end:
        decision, reason = "SILENT", "CLOSED"
    elif (
        active
        and prior["fingerprint"] == fingerprint(raw)
        and prior["profile_version"] == profile["version"]
    ):
        decision, reason = "SILENT", "ALREADY_RECOMMENDED"
    elif eligibility == "INELIGIBLE":
        decision, reason = "SILENT", "ELIGIBILITY_CONFLICT"
    elif eligibility == "UNKNOWN":
        decision, reason = "DEFER", "ELIGIBILITY_UNCONFIRMED"
    elif (
        a["program_type"] == "advanced_kdt"
        and profile["preferences"]["advanced_kdt"] == "exclude"
    ):
        decision, reason = "SILENT", "PROFILE_EXCLUDED"
    elif not set(topics).intersection(profile["goals"]):
        decision, reason = "SILENT", "GOAL_MISMATCH"
    elif active and old_deadline and old_deadline != deadline:
        decision, reason = "UPDATE", "DEADLINE_CHANGED"
    elif (
        prior
        and prior.get("reason") == "PROFILE_EXCLUDED"
        and prior["profile_version"] < profile["version"]
    ):
        decision, reason = "RECOMMEND", "PREFERENCE_CHANGED"
    else:
        decision, reason = "RECOMMEND", "ELIGIBLE_AND_RELEVANT"
    artifact = None
    if decision in ("RECOMMEND", "UPDATE"):
        artifact = {
            "notice_id": event["notice_id"],
            "deadline": deadline,
            "checklist": checklist,
            "evidence": {
                "type": a["type_quote"],
                "eligibility": rules,
                "deadline": a["deadline_quote"],
                "deliverables": a["deliverables_quote"],
                "topic": a["topic_quote"],
            },
        }
    if artifact:
        from datetime import timedelta

        artifact["prepare_by"] = max(
            now.astimezone(KST), end - timedelta(days=1)
        ).strftime("%Y-%m-%d %H:%M KST")
        if decision == "UPDATE":
            artifact["previous_deadline"] = old_deadline
            artifact["previous_prepare_by"] = (
                datetime.strptime(old_deadline, "%Y-%m-%d %H:%M KST")
                - timedelta(days=1)
            ).strftime("%Y-%m-%d %H:%M KST")
    return {
        "event_id": event["id"],
        "notice_id": event["notice_id"],
        "profile_version": profile["version"],
        "fingerprint": fingerprint(raw),
        "decision": decision,
        "reason": reason,
        "eligibility": eligibility,
        "constraint_conflicts": reasons,
        "notifications": int(decision in ("RECOMMEND", "UPDATE", "RETRACT")),
        "artifacts": int(artifact is not None),
        "artifact": artifact,
        "assessment": a,
        "external_writes": 0,
    }
