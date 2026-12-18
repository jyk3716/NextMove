"""Final user copy is built from verified state. Model prose stays in the audit record."""

import re


def documents_from(text):
    return [x.strip() for x in re.split(r"(?:와 |과 |, | 및 )", text) if x.strip()]


def checklist_for(text, drafts):
    docs = documents_from(text)
    if not docs:
        raise ValueError("SOURCE_DELIVERABLES_EMPTY")
    tasks = drafts or []

    # Exact document name and a narrow list of preparation verbs. No embedded instructions.
    def matches(doc, task):
        return isinstance(task, str) and bool(
            re.fullmatch(
                re.escape(doc)
                + r"(?: (?:작성|준비|정리|검토|작성하기|준비하기|정리하기|검토하기))?",
                task.strip(),
            )
        )

    if (
        len(tasks) == len(docs)
        and len(tasks) <= 3
        and all(sum(matches(doc, t) for t in tasks) == 1 for doc in docs)
        and all(any(matches(doc, t) for doc in docs) for t in tasks)
    ):
        return [t.strip() for t in tasks], "model_draft"
    return [doc + " 준비" for doc in docs], "notice"


def verified_message(r):
    # Also used to preview the previous version's actual decisions. Never consult expected.json.
    reason = r["reason"]
    checks = r.get("condition_checks", {})
    a = r.get("artifact") or {}
    if reason == "DEADLINE_CHANGED":
        return f"지원 마감이 {a['previous_deadline']}에서 {a['deadline']}로 변경됐어요. {a['prepare_by']}까지 제출물을 준비하세요."
    if reason in ("ELIGIBILITY_CONFLICT", "LOST_ELIGIBILITY"):
        conflicts = {
            "study_options": "공고에서 허용한 학적에 해당하지 않아요.",
            "adult_only": "성인 조건을 충족하지 않아요.",
            "citizen_only": "대한민국 국민 조건을 충족하지 않아요.",
            "age_range": "연령·청년 요건을 충족하지 않아요.",
            "unpublished": "미출품 요건을 충족하지 않아요.",
            "attendance": "필수 일정에 참여할 수 없어요.",
            "school_only": "소속 대학이 공고의 대상 대학에 포함되지 않아요.",
            "graduation_range": "졸업(예정)월이 공고의 허용 기간에 포함되지 않아요.",
            "department": "학과·계열 요건을 충족하지 않아요.",
            "nomination": "필수 학교 추천을 받지 못했어요.",
            "regular_unused": "일반 KDT 미수강자만 지원할 수 있고, 이미 수료한 이력이 있어요.",
            "graduated": "기졸업자만 지원할 수 있고, 현재 재학생이에요.",
            "undergraduate": "재학생만 지원할 수 있고, 현재 재학 조건을 충족하지 않아요.",
            "advanced_unused": "심화 과정 미수강자만 지원할 수 있고, 이미 참여한 이력이 있어요.",
            "regular_completed": "일반 KDT 수료가 필수인데 수료 이력이 없어요.",
            "card_holder": "카드 보유가 필수인데 현재 보유하지 않았어요.",
        }
        detail = " ".join(
            conflicts[k] for k, v in checks.items() if v == "불충족" and k in conflicts
        )
        return ("이전 추천을 철회했어요. " if reason == "LOST_ELIGIBILITY" else "") + (
            detail or "공고의 지원 자격을 충족하지 않아요."
        )
    if reason == "ELIGIBILITY_UNCONFIRMED":
        labels = {
            "study_options": "학적 또는 졸업예정 여부",
            "adult_only": "성인 여부",
            "citizen_only": "대한민국 국민 여부",
            "age_range": "공고의 연령·청년 요건",
            "unpublished": "미출품 여부",
            "attendance": "필수 일정 참여 가능 여부",
            "school_only": "소속 대학",
            "graduation_range": "졸업(예정)월",
            "department": "학과·계열 제한",
            "nomination": "학교 추천 여부",
        }
        unknown = [
            label for key, label in labels.items() if checks.get(key) == "미확인"
        ]
        if checks.get("card_holder") == "미확인":
            unknown.append("국민내일배움카드 보유 여부")
        if checks.get("prior_training_unknown") == "미확인":
            unknown.append("기존 KDT 수강자의 재참여 가능 여부")
        return (
            " 및 ".join(unknown) + " 항목을 확인할 때까지 추천을 보류해요."
            if unknown
            else "지원 자격을 확인할 자료가 부족해 추천을 보류해요."
        )
    if reason in ("ELIGIBLE_AND_RELEVANT", "PREFERENCE_CHANGED"):
        prefix = (
            "참여 가능한 심화 과정도 받도록 선호를 변경했어요. "
            if reason == "PREFERENCE_CHANGED"
            else ""
        )
        if checks.get("regular_completed") == checks.get("advanced_unused") == "충족":
            return (
                prefix
                + "일반 KDT를 수료했고 심화 과정은 아직 수강하지 않아 두 요건을 모두 충족해요."
            )
        if checks.get("undergraduate") == "충족":
            return prefix + "재학생 지원 요건을 충족하고 관심 분야와 맞는 프로젝트예요."
        return prefix + "지원 요건을 충족하고 관심 분야와 맞아요."
    return {
        "ALREADY_RECOMMENDED": "이미 추천했고 공고 본문과 사용자 조건이 그대로여서 다시 알리지 않아요.",
        "ALREADY_APPLIED": "이미 지원한 공고여서 다시 알리지 않아요.",
        "CLOSED": "지원 마감 시각이 지났어요.",
        "PROFILE_EXCLUDED": "현재 선호 설정에서 심화 과정을 제외했어요.",
        "GOAL_MISMATCH": "현재 관심 분야와 일치하는 주제가 없어요.",
        "USER_REJECTED": "거절한 요청은 다시 실행하지 않았어요.",
        "APPROVED_ONCE": "중복 승인에도 모의 일정 한 건만 저장했어요.",
        "VERSION_CHANGED": "공고가 바뀌어 이전 승인 요청을 무효화했어요.",
    }.get(reason, "처리 상태를 확인해 주세요.")
