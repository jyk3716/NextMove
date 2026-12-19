"""Current intake rules. The v0.4.9 evaluation path stays byte-for-byte frozen."""

import re

from service import clarify, extraction

PREFERRED = re.compile(r"우대(?:\s*(?:사항|조건|요건|자격))?|가점(?:\s*사항)?")
REQUIRED = re.compile(
    r"(?:자격|지원|참가|참여|신청|필수)\s*(?:요건|조건|자격|대상|사항)|필수|모집\s*대상"
)
SCHOOL = re.compile(
    r"^(?:(?:참가|지원|신청|모집|참여)?\s*(?:대상|자격|요건)\s*[:：]?\s*)?"
    r"(?:학과\s*제한\s*없이\s+)?(?P<name>[가-힣]{1,14}대학교)(?:의)?\s+"
    r"(?:학부\s+)?(?:재학생|재학 중|재\(휴\)학생|휴학생)"
)
SCOPE = re.compile(
    r"(?:운영교|참여교|협약교|회원교|협약\s*대학|참여\s*대학)\s*(?:소속\s*)?(?:재학|학생|휴학)"
)
NATION = re.compile(r"전국\s*대학(?:\(원\))?생")
DURATION = re.compile(
    r"\d+\s*(?:개?월|주|일|시간)\s*(?:간|이상|이내)?\s*(?:연속\s*)?(?:참여|참석|출석)"
)
REPEAT = re.compile(
    r"중복\s*(?:참여|수강|참가|신청)(?:가|은|이)?\s*(?:불가|제한|금지|할 수 없)"
)
COURSE_ONLY = re.compile(r"(?:과목|교과|강의|수업)(?:을|를)?\s*(?:이수|수료)\s*경험")
BULLETS = " \t-–•·※▶◆○□"


def clauses(source):
    """Yield verbatim spans with their section's modality, including inline exceptions."""
    optional = False
    for line in source.splitlines():
        line = line.strip(BULLETS)
        if not line:
            continue
        head, _, body = re.match(r"^([^:：]*)([:：]?)(.*)$", line).groups()
        label = head.strip(" []【】<>")
        inline_preference = False
        if PREFERRED.fullmatch(label):
            inline_preference = bool(body.strip())
            optional = not inline_preference
        elif REQUIRED.fullmatch(label):
            optional = False
            body = line if body.strip() else ""
        else:
            if re.match(
                r"^(?:근무|지원|모집|교육|참여|활동|제출|신청)\s*(?:일정|기간|대상|조건|자격|방법|서류)",
                line,
            ):
                optional = False
            body = line
        for part in re.split(
            r"(?<=[.!?])\s+|(?=\([^()]*우대[^()]*\))|(?<=\))\s+", body
        ):
            part = part.strip()
            if not part:
                continue
            # A mixed sentence is not safe to discard as a preference.
            prefer = bool(re.search(r"우대|가점", part))
            hard = bool(re.search(r"필수|의무|불가|제한|해야|한함|제외", part))
            yield part, (optional or prefer or inline_preference) and not hard


def school_name(line):
    m = SCHOOL.match(line.strip(BULLETS))
    if (
        not m
        or m["name"].startswith(("전국", "소속", "참여", "주최"))
        or re.search(
            r"외에도|외에|^\s*외|전국|주최|주관|제외|졸업자|타\s*대|우대|예시|포함|또는|무관|불가|아닌|등\s|다른\s*대학|대학교",
            line[m.end() :],
        )
    ):
        return ""
    return m["name"]


def matches(source):
    found = {}
    for line, optional in clauses(source):
        if optional:
            continue
        hits = clarify.matches(line)
        if not re.search("경험|포트폴리오", COURSE_ONLY.sub("", line)):
            hits.pop("experience", None)
        if school_name(line) or SCOPE.search(line):
            hits["school_scope"] = line[:180]
        if DURATION.search(line):
            hits["schedule"] = line[:180]
        if REPEAT.search(line):
            hits["repeat"] = line[:180]
        for key, quote in hits.items():
            found.setdefault(key, quote)
    return found


def classify(source, draft=None):
    sections = list(clauses(source))
    mandatory = "\n".join(s for s, optional in sections if not optional)
    # Keep original field and KDT detection. Parse academic lists in the
    # eligibility text only. Never let an optional clause grant eligibility.
    normalized = NATION.sub("재학생", mandatory)
    fields = extraction.classify(normalized, draft)
    original = extraction.classify(source, draft)
    for key in ("topics", "topic_suggestions"):
        fields[key] = original[key]
    if re.search(r"KDT|K-Digital|내일배움|국비|수강 제한", source, re.I):
        fields = original
    names = {name for line in mandatory.splitlines() if (name := school_name(line))}
    rules = set(fields["rules"])
    if (
        len(names) == 1
        and not re.search(r"전국|타\s*대학|다른\s*대학|학교\s*무관", mandatory)
        and len(re.findall("대학교", mandatory)) == 1
    ):
        fields["schools"] = names.pop()
    elif names or (
        re.search(r"대학교.{0,16}(?:재학생|휴학생)", mandatory)
        and (
            not fields["schools"]
            or re.search(r"재학생\s*외|타\s*대학|다른\s*대학", mandatory)
        )
    ):
        fields["schools"] = ""
        rules.add("other_unknown")
    if SCOPE.search(mandatory):
        rules.add("other_unknown")
    if DURATION.search(mandatory):
        fields["attendance"] = "unknown"
    if REPEAT.search(mandatory):
        rules.discard("no_training_restriction")
        rules.add("prior_training_unknown")
    # Only an explicitly delimited preference section after a single
    # interest statement. Never clear unknowns on arbitrary job descriptions.
    if (
        not draft
        and fields["kind"] == "non_kdt"
        and any(optional for _, optional in sections)
        and any(
            PREFERRED.fullmatch(line.strip(BULLETS + "[]:："))
            for line in source.splitlines()
        )
        and re.fullmatch(
            r"[가-힣A-Za-z· /]{1,60}에\s*관심(?:이)?\s*있(?:으신|는)\s*분[.!]?",
            mandatory,
        )
        and not extraction.evidence_rules(mandatory)
        and not any(extraction.personal(mandatory).values())
        and not re.search(
            r"필수|경력|재학|이상|제한|거주|전공|자격|수강|졸업|학교|근무|경험|소속|대상|학생|가능|출신|수료|이수|보유|이며|이면서|이고|하고|으로서",
            mandatory,
        )
        and not re.search(r"KDT|K-Digital|내일배움|국비", source, re.I)
    ):
        rules = {"no_training_restriction"}
    fields["rules"] = sorted(rules)
    return fields


def questions(item):
    """Keep the persisted answer keys. Group redundant topics only if answers agree."""
    rows = clarify.questions(item)
    hits = matches(item["source"])
    remaining = next((q for q in rows if q["key"] == "remaining"), None)
    shown = []
    for row in rows:
        key = row["key"]
        topic = {"attendance": "schedule", "prior_training_unknown": "repeat"}.get(
            key, key
        )
        if topic in hits:
            row["quote"] = hits[topic]
        elif key in clarify.TOPICS and remaining and row["value"] == remaining["value"]:
            remaining.setdefault("covers", []).append(key)
            continue
        shown.append(row)
    if remaining:
        represented = {r["key"] for r in shown}
        if item.get("schools"):
            represented.add("school_scope")
        if item.get("attendance"):
            represented.add("schedule")
        if "prior_training_unknown" in represented:
            represented.add("repeat")
        extra = [k for k in hits if k not in represented]
        if extra or remaining.get("covers"):
            labels = [clarify.TOPICS[k][0] for k in extra + remaining.get("covers", [])]
            remaining["label"] = (
                "·".join(labels)
                + " 및 나머지 필수 요건을 모두 충족하나요? 우대만 있는 경우는 제외하세요."
            )
            remaining["quote"] = "\n".join(hits[k] for k in extra)
    return shown
