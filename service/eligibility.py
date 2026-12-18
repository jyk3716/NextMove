"""Optional, user-confirmed requirements. No inference or access to stored profiles."""

import re

# Name the checks rather than storing a birth date, passport or work sample.
PROFILE_CHECKS = {"adult_only": "adult", "citizen_only": "citizen"}
ANSWERS = ("age_range", "unpublished", "attendance")
STUDY = {
    "student": "재학생",
    "leave": "휴학생",
    "expected": "졸업예정자",
    "graduate": "기졸업자",
}
LABELS = {
    "study_options": "허용 학적",
    "adult_only": "성인 요건",
    "citizen_only": "대한민국 국민 요건",
    "age_range": "공고의 연령·청년 요건",
    "unpublished": "미출품 요건",
    "attendance": "필수 일정 참여",
    "school_only": "소속 대학",
    "graduation_range": "졸업(예정)월",
    "department": "학과·계열 제한",
    "nomination": "학교 추천",
}
STATUS = {"yes": "충족", "no": "불충족", "unknown": "미확인"}
PROFILE = (
    "expected_graduation",
    "school",
    "graduation_month",
    *PROFILE_CHECKS.values(),
)
OFFER = (
    "study_options",
    "schools",
    "grad_from",
    "grad_to",
    "department",
    "nomination",
    *ANSWERS,
    *PROFILE_CHECKS,
)


def normalize(data, keys, txt, ensure):
    out = {k: txt(data.get(k, ""), 400 if k == "schools" else 60) for k in keys}
    for key, v in out.items():
        if not v:
            continue
        if key in ("graduation_month", "grad_from", "grad_to"):
            ensure(
                re.fullmatch(r"(?:19|20|21)[0-9]{2}-(?:0[1-9]|1[0-2])", v),
                "졸업월을 YYYY-MM 형식으로 입력하세요.",
            )
        elif key == "study_options":
            choices = set(v.split(","))
            ensure(choices <= STUDY.keys(), "허용 학적을 확인하세요.")
            out[key] = ",".join(k for k in STUDY if k in choices)
        elif key == "expected_graduation":
            ensure(v in STATUS, "졸업예정 여부를 확인하세요.")
        elif key in PROFILE_CHECKS:
            ensure(v == "required", "공고의 필수 요건을 확인하세요.")
        elif key in ("department", "nomination", *ANSWERS, *PROFILE_CHECKS.values()):
            ensure(v in STATUS, "추가 지원 조건을 확인하세요.")
        else:
            names = re.split(r"[,·，]", v)
            ensure(
                key == "schools" or len(names) == 1, "소속 대학은 한 곳만 입력하세요."
            )
            ensure(
                all(0 < len(n.strip()) <= 60 for n in names), "대학 이름을 확인하세요."
            )
            out[key] = ", ".join(dict.fromkeys(n.strip() for n in names))
            ensure(len(out[key]) <= 400, "대학 목록이 너무 길어요.")
    if out.get("grad_from") and out.get("grad_to"):
        ensure(
            out["grad_from"] <= out["grad_to"], "졸업월 범위의 시작과 끝을 확인하세요."
        )
    return out


def school_key(s):
    return re.sub("대학교$", "대", "".join(s.split()))


def study_match(p, options):
    # An upcoming graduation is compatible with enrolment. A target month
    # alone cannot establish that the person qualifies as a graduating student.
    education = p.get("education", "unknown")
    if education in options:
        return "충족"
    if "expected" in options and education != "graduate":
        answer = p.get("expected_graduation")
        if answer == "yes":
            return "충족"
        if answer not in ("no",):
            return "미확인"
    if education == "unknown" and options - {"expected"}:
        return "미확인"
    if education == "other" and "leave" in options:
        return "미확인"  # older profiles combined leave with other
    return "불충족"


def compare(p, item):
    checks = {}
    if item.get("study_options"):
        checks["study_options"] = study_match(p, set(item["study_options"].split(",")))
    if item.get("schools"):
        allowed = {school_key(s) for s in item["schools"].split(",")}
        checks["school_only"] = (
            "미확인"
            if not p.get("school")
            else ("충족" if school_key(p["school"]) in allowed else "불충족")
        )
    lo, hi = item.get("grad_from"), item.get("grad_to")
    if lo or hi:
        m = p.get("graduation_month")
        checks["graduation_range"] = (
            "미확인"
            if not m
            else ("불충족" if (lo and m < lo) or (hi and m > hi) else "충족")
        )
    for key, field in PROFILE_CHECKS.items():
        if item.get(key):
            checks[key] = STATUS[p.get(field) or "unknown"]
    for key in ("department", "nomination", *ANSWERS):
        if item.get(key):
            checks[key] = STATUS[item[key]]
    return checks


def describe(item):
    parts = []
    if item.get("study_options"):
        parts.append(
            "허용 학적 "
            + " 또는 ".join(STUDY[k] for k in item["study_options"].split(","))
        )
    if item.get("schools"):
        parts.append("대상 대학 " + item["schools"])
    if item.get("grad_from") or item.get("grad_to"):
        parts.append(
            "졸업월 "
            + (item.get("grad_from") or "제한 없음")
            + " ~ "
            + (item.get("grad_to") or "제한 없음")
        )
    for k in PROFILE_CHECKS:
        if item.get(k):
            parts.append(LABELS[k] + " 필수")
    for k in ("department", "nomination", *ANSWERS):
        if item.get(k):
            parts.append(LABELS[k] + " " + STATUS[item[k]])
    return parts
