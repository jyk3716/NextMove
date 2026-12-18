"""Conservative form suggestions shared by keyword and local model drafts."""

import re
from itertools import pairwise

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


STUDY_TOKEN = re.compile(r"졸업\s*예정자?|기?졸업자|재학생|휴학생")
STUDY_SEP = re.compile(r"\s*(?:또는|혹은|및|과|와|[·,/ㆍ])\s*")


def study_options(text):
    """Only parse a single allow-list. Preserve separate restrictions for review."""
    text = re.sub(r"재\s*(?:\(휴\)|[·/ㆍ]휴)학생", "재학생·휴학생", text)
    text = re.sub(r"졸업\s*\(예정\)자", "졸업자 또는 졸업예정자", text)
    text = re.sub(r"재학생\s*\(?휴학생\s*포함\)?", "재학생·휴학생", text)
    if "재학생" in text:
        # An explicit exclusion of students on leave cannot expand the list.
        # The independent exception flag in evidence_rules remains in force.
        text = re.sub(r"휴학생(?:은|을)?\s*제외", "", text)
    matches = list(STUDY_TOKEN.finditer(text))
    if not matches:
        return "", False
    if re.search(
        r"(?:재학생|휴학생|졸업자|졸업\s*예정자?).{0,10}(?:제외|우대|불가|무관|아닌|불허|가점|금지)",
        text,
    ):
        return "", True
    if any(
        not STUDY_SEP.fullmatch(text[a.end() : b.start()]) for a, b in pairwise(matches)
    ):
        return "", True
    if re.search(r"(?:또는|혹은)\s*$", text[: matches[0].start()]) or re.match(
        r"\s*(?:또는|혹은)", text[matches[-1].end() :]
    ):
        return "", True
    names = {
        "재학생": "student",
        "휴학생": "leave",
        "졸업자": "graduate",
        "기졸업자": "graduate",
    }
    choices = {names.get(m[0], "expected") for m in matches}
    if choices == {"student"} or (choices == {"graduate"} and "졸업자만" in text):
        return "", False  # retain legacy single-rule checks
    return ",".join(sorted(choices)), False


def academic(source):
    out = {
        "schools": "",
        "grad_from": "",
        "grad_to": "",
        "department": "",
        "nomination": "",
    }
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


# A detected requirement does not imply the person meets it.
PERSONAL = {
    "adult_only": r"(?<![가-힣])성인(?!식|증)|(?<!미)성년자",
    "citizen_only": r"(?<![가-힣])(?:대한민국\s*|한국\s*)?국민(?!내일|은행|연금|건강|카드|대|총)|대한민국\s*국적",
    "age_range": r"(?<!\d)\d{1,2}\s*세?\s*(?:[~∼–-]|이상\s*)\s*\d{1,2}\s*세|(?<!\d)\d{1,2}\s*세\s*(?:이상|이하|미만)",
    "unpublished": r"미출품|출품한 적이 없",
    "attendance": r"(?:행사|교육|일정|세션).{0,24}?(?:참여|참가|출석)(?:가|이)?\s*(?:가능해야|필수|해야)",
}


def personal(source):
    out = {}
    for key, pattern in PERSONAL.items():
        value = "required" if key in ("adult_only", "citizen_only") else "unknown"
        out[key] = value if re.search(pattern, source) else ""
    # Alternatives and exceptions cannot safely be treated as mandatory.
    if re.search(r"국적\s*무관|외국인|국민.{0,8}(?:우대|제외|무관)", source):
        out["citizen_only"] = ""
    if re.search(r"미성년|성인.{0,8}(?:우대|제외|무관)", source):
        out["adult_only"] = ""
    if re.search(r"연령\s*무관|나이\s*무관|연령\s*제한\s*없", source):
        out["age_range"] = ""
    return out


def evidence_rules(text):
    found = {
        k
        for k, pattern in REQUIREMENTS.items()
        if re.search(pattern, text, re.IGNORECASE)
    }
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
        r"전일|평일|경력|근무|증빙|참여학과|선착순|이상|미만|졸업예정|[0-9]세|거주|소재지|지역 제한|재직|미취업|수상 이력|자격증|우대|무관|제외|불가|외국인|미성년|연령 제한 없|지원 제한|장애인|선발 조건|자격 제한|수료 필수|전공자|대학생|고등학생|휴학생|경험 필수|필수 자격|소득|등록 필수|재학 중인 자|출신자",
        re.sub(PERSONAL["age_range"], "", text),
    ):
        found.add("other_unknown")
    return found


def classify(source, draft=None):
    """Credentials need independent support. A copied quote alone proves no rule."""
    academic_fields = academic(source)
    explicit = personal(source)
    options, ambiguous = study_options(source)
    academic_fields["study_options"] = options
    if options:
        # Keep a school restriction in front of an alternative list, e.g.
        # "한빛대 재학생 또는 휴학생". Never infer a second school from the list.
        label = (
            r"(?:재(?:\(휴\)|[·/ㆍ]휴)학생|졸업\(예정\)자|" + STUDY_TOKEN.pattern + ")"
        )
        school_text = re.sub(
            label
            + "(?:"
            + STUDY_SEP.pattern
            + label
            + ")*"
            + r"(?:\s*\(휴학생\s*포함\))?",
            "재학생",
            source,
        )
        normalized = academic(school_text)
        for key in ("schools", "department"):
            academic_fields[key] = academic_fields[key] or normalized[key]
        if not academic_fields["grad_from"]:
            months = set(re.findall(MONTH + r"\s*졸업", source))
            if len(months) == 1 and len(re.findall(MONTH, source)) == 1:
                year, month = months.pop()
                academic_fields.update(
                    grad_from=f"{year}-{int(month):02}",
                    grad_to=f"{year}-{int(month):02}",
                )
            elif months:
                ambiguous = True
    free = bool(re.search(CARD_FREE, source))
    kind = "non_kdt"
    if re.search(
        r"(?:KDT|K-Digital Training)[^\n]{0,14}심화\s*과정", source, re.IGNORECASE
    ):
        kind = "advanced_kdt"
    elif re.search(r"일반\s*(?:KDT|K-Digital)|KDT\s*일반", source, re.IGNORECASE):
        kind = "regular_kdt"
    elif not free and "내일배움카드" in source:
        kind = "card_other"
    topics = [k for k, pat in TOPICS.items() if re.search(pat, source, re.IGNORECASE)]
    rules = evidence_rules(source)
    if ambiguous:
        options = academic_fields["study_options"] = ""
        rules.difference_update({"undergraduate", "graduated"})
        rules.add("other_unknown")
    if options:
        rules = evidence_rules(STUDY_TOKEN.sub("", source))
        rules.difference_update({"undergraduate", "graduated"})
    # A normal notice with identified personal conditions has no implied KDT
    # restriction. Preserve independent unknowns and every training safeguard.
    if re.search(r"한국\s*청년", source) and not explicit["age_range"]:
        rules.add("other_unknown")
    covered = (
        (any(explicit.values()) or bool(options))
        and kind == "non_kdt"
        and not re.search(
            r"KDT|K-Digital|내일배움|국비|수강 제한", source, re.IGNORECASE
        )
        and not rules
    )
    if covered:
        rules.add("no_training_restriction")
    flags = []
    if re.search(r"한국\s*청년", source):
        flags.append(
            "한국 청년의 세부 범위를 연령·청년 요건에서 확인하세요. 국적 제한은 원문에 명시된 경우만 선택하세요."
        )
    if ambiguous:
        flags.append("학적의 예외나 복합 조건은 원문에서 직접 확인하세요.")
    suggestions = []
    if draft:
        proposed = set(draft["rules"]) - {"other_unknown"}
        if conflicts(proposed):
            flags.append("AI가 서로 모순되는 자격을 선택했어요.")
        elif proposed - evidence_rules(draft["eligibility_quote"]) or proposed - rules:
            flags.append("자격 인용으로 뒷받침되지 않는 조건을 제외했어요.")
        if draft["kind"] != kind:
            flags.append("과정 유형을 원문과 다시 대조하세요.")
        if not covered and (flags or "other_unknown" in draft["rules"]):
            rules.add("other_unknown")
        suggestions = sorted(set(draft["topics"]) - set(topics) - {"other"})
        if suggestions:
            flags.append("AI만 제안한 분야는 원문 확인 후 직접 선택하세요.")
    if conflicts(rules):
        flags.append("원문의 지원 조건이 서로 모순돼요. 직접 선택하세요.")
        rules = {"other_unknown"}
    if not rules or (
        kind == "non_kdt" and re.search(r"\bKDT\b", source, re.IGNORECASE) and not free
    ):
        rules.add("other_unknown")
    return dict(
        kind=kind,
        topic_suggestions=suggestions,
        topics=topics or ["other"],
        rules=sorted(rules),
        **academic_fields,
        **explicit,
        notices=flags,
    )


def selection_reason(source, fields):
    """Decide before inference. Never send a profile, answer or label."""
    if len(source) > 2400:
        return ""
    if fields["topics"] == ["other"]:
        return "활동 분야 후보 확인"
    if fields["kind"] != "non_kdt" and "other_unknown" in fields["rules"]:
        return "수강 제한 근거 확인"
    return ""
