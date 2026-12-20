"""Live intake only. Preserve the E26 classifier and its pinned policy inputs."""

import re

from service import conditions, domains
from service.board import ensure, txt

MAJOR = re.compile(
    r"[가-힣A-Za-z0-9]{2,}(?:학과|학부|전공)\s*(?:소속\s*|전공\s*)?(?:재학생|재학\s*중|재학·휴학생)"
)
TRANSFER = re.compile(
    r"편입생(?:은|의\s*경우|에\s*한해|만)\s*[^.!?()\n,]{0,65}?"
    r"(?:이수|수료)(?:는|가|를)?\s*(?:필수|의무|해야|하여야)"
    r"(?!\s*(?:는|가|이|은)?\s*(?:아니|아닌|아님|없|면제))"
)


def requirements(source):
    major = transfer = ""
    for clause, optional in conditions.clauses(source):
        if optional:
            continue
        if MAJOR.search(clause) and not re.search(
            r"(전공|학과|학부)\s*(?:제한\s*없|무관|불문)|모든\s*(학과|학부|전공)|전\s*학과|비전공", clause
        ):
            major = clause
        if TRANSFER.search(clause):
            transfer = clause
    return major, transfer


def protect(fields, source):
    major, transfer = requirements(source)
    if major and not fields.get("department"):
        fields["department"] = "unknown"
    if transfer:
        rules = fields.get("rules", [])
        ensure(isinstance(rules, list), "지원 조건을 확인하세요.")
        if "other_unknown" not in rules:
            fields["rules"] = [*rules, "other_unknown"]
    return fields


def classify(source, draft=None):
    fields = domains.enrich(conditions.classify(source, draft), source)
    return protect(fields, source)


def for_save(data):
    source = txt(data.get("source", ""), 20000, multi=True)
    fields = dict(data)
    topics = fields.get("topics")
    if isinstance(topics, list) and any(t != "other" for t in topics):
        fields["topics"] = [t for t in topics if t != "other"]
    return protect(fields, source)


def questions(item):
    rows = conditions.questions(item)
    major, transfer = requirements(item["source"])
    for row in rows:
        if major and row["key"] == "department":
            row["quote"] = major[:300]
        if transfer and row["key"] == "remaining":
            row["label"] = (
                "편입생이라면 원문의 필수 이수 조건을 충족하나요? "
                "비편입생은 이 조건을 제외하고, 그 밖의 필수 요건도 모두 맞을 때만 ‘예’를 선택하세요."
            )
            row["quote"] = "\n".join(dict.fromkeys(filter(None, (transfer[:300], row["quote"]))))
    return rows
