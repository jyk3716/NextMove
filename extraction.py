"""Conservative form suggestions shared by keyword and local model drafts."""

import re

TOPICS = {
    "ai_agent": r"에이전트|(?<![a-z])agents?(?![a-z])|langchain",
    "nlp": r"자연어|(?<![a-z])(?:NLP|LLMs?)(?![a-z])|챗봇",
    "backend": r"백엔드|backend|spring",
    "web_development": r"웹(?!\s*백엔드)|프론트엔드|react",
}
REQUIREMENTS = {
    "undergraduate": r"재학생|재학 중",
    "graduated": r"기?졸업자만",
    "regular_completed": r"일반\s*KDT\s*수료자",
    "regular_unused": r"일반\s*KDT\s*(?:수강 이력이 없|미수강)",
    "advanced_unused": r"심화(?: 과정)?\s*(?:수강 이력이 없|미수강)",
    "card_holder": r"카드\s*(?:보유자|보유 필수|필수|가 있는)",
    "prior_training_unknown": r"참여 가능 여부는 명시하지 않음",
    "no_training_restriction": r"수강 제한 없음|참가 자격 제한 없음|누구나 (?:지원|참가) 가능",
}
CONFLICTS = (
    {"regular_completed", "regular_unused"},
    {"undergraduate", "graduated"},
    {"prior_training_unknown", "no_training_restriction"},
    {"regular_unused", "no_training_restriction"},
    {"advanced_unused", "no_training_restriction"},
)
CARD_FREE = r"내일배움카드(?:는|가|를)?\s*(?:미사용|불필요|필요\s*없|없이)"
ALTERNATIVES = r"(?:재학생?|졸업자)\s*(?:또는|혹은|및|[/·])\s*(?:기?졸업자|재학생)"
MONTH = r"(20[0-9]{2})\s*년\s*(1[0-2]|0?[1-9])\s*월"
GRAD = re.compile(MONTH + r"\s*(?:부터|[~∼–-])\s*" + MONTH + r"\s*졸업")
SCHOOL = r"[가-힣]{1,14}대(?:학교)?"
SCHOOL_LIST = re.compile(
    r"^\s*("
    + SCHOOL
    + r"(?:\s*[·,]\s*"
    + SCHOOL
    + r")*)(?:의|\s)+([^.!?\n]{0,32}?)재학생"
)


def conflicts(values):
    return any(pair <= set(values) for pair in CONFLICTS)


def academic(source):
    out = dict(schools="", grad_from="", grad_to="", department="", nomination="")
    periods = set(GRAD.findall(source))
    if len(periods) == 1:
        y, m, z, n = periods.pop()
        out.update(grad_from=f"{y}-{int(m):02}", grad_to=f"{z}-{int(n):02}")
        if out["grad_from"] > out["grad_to"]:
            out.update(grad_from="", grad_to="")
    schools = set()
    for line in re.split(r"[\n.!?]", source):
        m = SCHOOL_LIST.match(line)
        if not m or re.search(
            r"전국|무관|주최|주관|제외|졸업자|누구나|타\s*대|우대|예시|포함|등\s|또는|[가-힣]대(?:학교)?\s",
            m[2] + line[m.end() :],
        ):
            continue
        if (
            m[1] not in ("대학", "전국대", "본교대", "소속대", "각대", "참여대")
            and len(m[1]) <= 250
        ):
            schools.add(m[1])
    if len(schools) == 1:
        out["schools"] = schools.pop()
    if re.search(r"참여학과|(?:학과|계열)\s*(?:소속\s*)?재학생", source):
        out["department"] = "unknown"
    if re.search(
        r"(?:학교|대학|학과|학장|총장)\s*추천(?:서|이)?\s*(?:필수|필요|대상|인원|받)",
        source,
    ):
        out["nomination"] = "unknown"
    return out


def evidence_rules(text):
    found = {k for k, pattern in REQUIREMENTS.items() if re.search(pattern, text, re.I)}
    if re.search(ALTERNATIVES, text) or re.search(
        r"재학생(?:도)?\s*(?:제외|불가|우대)", text
    ):
        found.difference_update({"undergraduate", "graduated"})
        found.add("other_unknown")
    if re.search(CARD_FREE, text):
        found.discard("card_holder")
        if re.search(r"기수강자도 지원|수강 제한 없음", text):
            found.add("no_training_restriction")
        else:
            found.add("other_unknown")
    if re.search(
        r"전일|평일|경력|근무|증빙|참여학과|참가가 가능|미출품|국민(?!내일)|선착순|이상|미만|졸업예정|[0-9]세",
        text,
    ):
        found.add("other_unknown")
    return found


def classify(source, draft=None):
    """Credentials need independent support. A copied quote alone proves no rule."""
    academic_fields = academic(source)
    free = bool(re.search(CARD_FREE, source))
    kind = "non_kdt"
    if re.search(r"(?:KDT|K-Digital Training)[^\n]{0,14}심화\s*과정", source, re.I):
        kind = "advanced_kdt"
    elif re.search(r"일반\s*(?:KDT|K-Digital)|KDT\s*일반", source, re.I):
        kind = "regular_kdt"
    elif not free and "내일배움카드" in source:
        kind = "card_other"
    topics = [k for k, pat in TOPICS.items() if re.search(pat, source, re.I)]
    rules = evidence_rules(source)
    flags = []
    if draft:
        proposed = set(draft["rules"]) - {"other_unknown"}
        if conflicts(proposed):
            flags.append("AI가 서로 모순되는 자격을 선택했어요.")
        elif proposed - evidence_rules(draft["eligibility_quote"]) or proposed - rules:
            flags.append("자격 인용으로 뒷받침되지 않는 조건을 제외했어요.")
        if draft["kind"] != kind:
            flags.append("과정 유형을 원문과 다시 대조하세요.")
        if not topics and set(draft["topics"]) != {"other"}:
            topics = draft["topics"]
            flags.append("AI만 제안한 활동 분야를 확인하세요.")
        if flags or "other_unknown" in draft["rules"]:
            rules.add("other_unknown")
    if conflicts(rules):
        flags.append("원문의 지원 조건이 서로 모순돼요. 직접 선택하세요.")
        rules = {"other_unknown"}
    if not rules or (
        kind == "non_kdt" and re.search(r"\bKDT\b", source, re.I) and not free
    ):
        rules.add("other_unknown")
    return dict(
        kind=kind,
        topics=topics or ["other"],
        rules=sorted(rules),
        **academic_fields,
        notices=flags,
    )
