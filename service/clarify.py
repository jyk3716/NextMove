"""Per-notice questions. Neither source matches nor model suggestions are answers."""

import re

# A question asks about applicability too. A match is not evidence of eligibility.
TOPICS = {
    "schedule": (
        "일정",
        "필수 출석이나 근무 일정을 모두 소화할 수 있나요?",
        r"평일|전일제?|종일|근무|출석|참여 필수|참석 필수",
    ),
    "career": ("경력", "경력 기간이나 직무 제한에 맞나요?", r"경력|재직|미취업"),
    "course": (
        "수업 이수",
        "지정된 수업을 이수했나요?",
        r"(?:수업|교과|과목|강의).{0,12}(?:이수|수료)",
    ),
    "experience": (
        "실무·프로젝트 경험",
        "요구한 기술이나 프로젝트 경험이 있나요?",
        r"경험|포트폴리오",
    ),
    "proof": (
        "결과물 증빙",
        "요구한 제작물과 증빙을 제출할 수 있나요?",
        r"증빙|시제품|상용화",
    ),
    "school_scope": (
        "학교 범위",
        "본인 소속 학교의 학생도 지원할 수 있나요?",
        r"학생을 대상|학생 대상|타 대학|본교|소속 대학",
    ),
    "residence": (
        "거주지",
        "거주지나 활동 지역 요건을 충족하나요?",
        r"거주|지역 제한|소재지",
    ),
    "repeat": (
        "재참여",
        "기존 수강 이력을 고려해 이 과정에 다시 참여할 수 있나요?",
        r"재참여|재수강|기수강",
    ),
}
LOCAL = {
    "department": "학과·계열 제한을 충족하나요?",
    "nomination": "필수 학교 추천을 받았나요?",
    "age_range": "이 공고의 연령·청년 요건에 맞나요?",
    "unpublished": "작품이 미출품 요건에 맞나요?",
    "attendance": "공고의 필수 일정에 참여할 수 있나요?",
}
GENERIC = ("other_unknown", "prior_training_unknown")
STATES = {"yes": "충족", "no": "불충족", "unknown": "미확인"}


def matches(source):
    sentences = [
        s.strip() for s in re.split(r"[\r\n]+|(?<=[.!?])\s+", source) if s.strip()
    ]
    found = {}
    for key, (_, _, pattern) in TOPICS.items():
        for sentence in sentences:
            m = re.search(pattern, sentence)
            if key == "repeat" and re.search(
                r"기수강자도 (?:지원|참여)할 수 있", sentence
            ):
                continue
            if m:
                start = max(0, m.start() - 65)
                found[key] = sentence[start : start + 180]
                break
    return found


def questions(item):
    rules = item["rules"]
    answers = item.get("answers", {})
    rows = []
    evidence = matches(item["source"])

    def add(key, label, quote="", value=None):
        rows.append(
            {
                "key": key,
                "label": label,
                "quote": quote,
                "value": value or answers.get(key, "unknown"),
            }
        )

    for k, label in LOCAL.items():
        if item.get(k):
            add(k, label, value=item[k])
    if "prior_training_unknown" in rules:
        add("prior_training_unknown", TOPICS["repeat"][1], evidence.get("repeat", ""))
    if "other_unknown" in rules:
        for k, quote in evidence.items():
            if (
                k == "repeat"
                and "prior_training_unknown" in rules
                or k == "schedule"
                and item.get("attendance")
            ):
                continue
            add(k, TOPICS[k][1], quote)
        add(
            "remaining",
            "원문과 예외를 확인했을 때, 위에 없는 필수 요건도 모두 충족하나요?",
        )
    return rows


def statuses(item):
    """Only explicit notice answers may resolve the two placeholder rules."""
    answers = item.get("answers")
    if not answers:
        return {}
    result = {}
    if "prior_training_unknown" in item["rules"]:
        result["prior_training_unknown"] = STATES[
            answers.get("prior_training_unknown", "unknown")
        ]
    if "other_unknown" in item["rules"]:
        keys = [
            r["key"]
            for r in questions(item)
            if r["key"] not in LOCAL and r["key"] not in GENERIC
        ]
        values = [answers.get(k, "unknown") for k in keys]
        result["other_unknown"] = (
            "불충족"
            if "no" in values
            else "충족"
            if values and all(v == "yes" for v in values)
            else "미확인"
        )
    return result


def update(item, answers):
    from service.board import ensure

    fields = {r["key"] for r in questions(item)}
    ensure(
        fields
        and isinstance(answers, dict)
        and set(answers) == fields
        and all(isinstance(v, str) and v in STATES for v in answers.values()),
        "확인할 항목과 응답을 다시 확인하세요.",
    )
    for k in fields & LOCAL.keys():
        item[k] = answers[k]
    saved = {k: v for k, v in answers.items() if k not in LOCAL and v != "unknown"}
    if saved:
        item["answers"] = saved
    else:
        item.pop("answers", None)
