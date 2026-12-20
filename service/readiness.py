"""Preparation actions do not establish eligibility or calendar permission."""
import re
from service import criteria

MENTOR = "지도교수 섭외"
TEAM = "팀원 모집과 역할 분담"
TRACK = "참가 부문 선택"
BUILD = "시제품 핵심 기능 구현"
TEST = "시제품 완성 및 시연 점검"
IDEA = "아이디어 기획안 정리"
GUIDES = {
    MENTOR: "주제와 팀 소개를 정리하고 관련 분야 교수님께 지도 가능 여부를 문의하세요.",
    TEAM: "팀 인원 기준을 원문과 대조하고 직접 맡을 역할과 추가로 모집할 역할을 정하세요.",
    TRACK: "아이디어와 개발 부문의 산출물, 남은 시간과 보유한 결과물을 비교해 지원 부문을 정하세요.",
    BUILD: "기존에 만든 기능 중 재사용할 수 있는 부분을 고르고 핵심 사용자 흐름부터 구현하세요.",
    TEST: "시제품을 완성한 뒤 처음부터 끝까지 직접 실행해 보고 시연이 막히는 부분을 고치세요.",
    IDEA: "해결할 문제와 대상 사용자, 필요한 데이터와 기대 효과를 한 장으로 정리하세요.",
}


def guide(label):
    return GUIDES.get(label.removeprefix("개발 부문 선택 시 ").removeprefix("기획 부문 선택 시 "), "")


def visible_docs(docs, track):
    """Keep the original document order and approval stamp when a track changes."""
    prefix = {"idea": "개발 부문 선택 시 ", "product": "기획 부문 선택 시 "}.get(track)
    return [d for d in docs if not prefix or not d.startswith(prefix)]

ADVISER = re.compile(r"지도\s*교수\s*(?:를\s*)?(?:포함|1\s*명|섭외|필수)")
PROTOTYPE = re.compile(r"(?:접수|신청)?\s*마감일?\s*까지\s*시제품(?:이|을)?\s*(?:개발[이을]?\s*)?(?:완료|완성)")
NEGATIVE = re.compile(r"불필요|필요\s*없|해당\s*없|포함하지|하지\s*않|면제|선택\s*사항|권장|예시|우대|무관|제외|없이|아님|필수가?\s*아니|완료하지|금지|포함\s*불가")
PRODUCT = re.compile(r"제품\s*(?:및|[·․‧/])\s*서비스\s*개발")
STUDENT = re.compile(r"(국내\s*)?대학(?:\(원\))?생(?:\s*\(\s*지도\s*교수\s*포함\s*팀당\s*\d+\s*[명인]\s*이내\s*\))?[.]?")
CITIZEN = re.compile(r"대한민국\s*국민\s*누구나[.]?")
LIMIT = re.compile(r"대학에서.{0,15}팀만|대학[별당].{0,10}팀|학교당|창업자|창업기업|기업|[가-힣]\s*시민|도민|지역\s*제한|"
                   r"소재지|소재\s*대학|거주|예선|입상|수상자|추천서|선발|소속|신분|보유자|기준일|이수|선착순|졸업|학과|"
                   r"요구|제외|한정|불가|제한(?!\s*없)|사전\s*승인|기존\s*팀|자격증|접수\s*시작\s*전")


def actions(lines, track=""):
    usable = [l for l in lines if not NEGATIVE.search(l)]
    tasks = []
    adviser = any(ADVISER.search(l) and re.search(r"팀|참가|대상|구성|섭외|필수", l) for l in usable)
    if adviser:
        tasks.append(MENTOR)
    if adviser or any(re.search(r"팀원\s*모집|팀\s*구성\s*(?:필수|후\s*신청)", l) for l in usable):
        tasks.append(TEAM)
    if any(PROTOTYPE.search(l) and not re.search(r"본선|추천\s*마감|결선|발표\s*마감|공모전\s*종료", l) for l in usable):
        if any(PRODUCT.search(l) for l in lines):
            tasks.append(TRACK)
            if track == "idea":
                return tasks + [IDEA]
            if not track:
                if any(re.search(r"아이디어\s*기획", line) for line in lines):
                    tasks.append("기획 부문 선택 시 " + IDEA)
                return tasks + ["개발 부문 선택 시 " + BUILD, "개발 부문 선택 시 " + TEST]
        tasks.extend([BUILD, TEST])
    return tasks


def restriction(lines):
    body = "\n".join(lines)
    if re.search(r"대학에서.{0,15}팀만|대학[별당].{0,10}팀|학교당", body):
        return "학교별 참가 한도", "교내 대표팀 선발과 신청 가능 여부 확인"
    if re.search(r"입상|수상자", body):
        return "기존 수상 이력", "동일·유사 아이템의 기존 수상 이력과 제외 규정 대조"
    if re.search(r"시민|도민|거주|소재지|창업자|창업기업", body):
        return "부문별 참가 자격", "지원 부문의 지역·창업 요건 확인"
    return None


INDIVIDUAL = re.compile(
    r"(?P<target>.+?)(?:\s*[,，]\s*|\s*\(\s*|\s+)개인(?:\s*참가)?"
    r"(?:\s*(?:또는|혹은|/)\s*최대\s*(?P<size>[2-9]|[1-9]\d)\s*(?:인|명)\s*팀)?\s*\)?[.]?")
ADULT_FLOOR = re.compile(
    r"만\s*18\s*세\s*이상(?:의)?\s*(?:대학(?:\(원\))?생\s*[,·]\s*취업\s*준비생\s*등\s*)?누구나")


def individual_route(card, lines, profile, checks):
    """Use an explicit solo route only. A team size cap does not bind a solo applicant."""
    from service.eligibility import STATUS
    fields = card["fields"]
    if (not card["official"] or fields["kind"] != "non_kdt" or fields.get("topic_suggestions")
            or any(card.get(k) for k in ("verified", "manual", "poster", "question", "truncated",
                                         "inviteOnly", "accessNote", "organizerStale"))
            or criteria.REFER.search(fields["source"])):
        return ""
    targets = [m[1] for line in lines if (m := criteria.TARGET.match(line))]
    if (len(targets) != 1 or len(targets[0]) > 180 or targets[0].count("(") != targets[0].count(")")
            or not (match := INDIVIDUAL.fullmatch(targets[0]))):
        return ""
    rest = "\n".join([card["title"], *(l for l in lines if not criteria.TARGET.match(l))])
    if (LIMIT.search(rest) or criteria.LIMIT.search(rest) or
            re.search(r"대표자|수상|개인|대학생|청년|팀원|스타트업|중복|추천\s*필요|단체|컨소시엄|"
                      r"등록자|미성년|수도권|사업자|전용|자에\s*한|(?:재직|미취업|구직)자|[0-9]\s*년생", rest)):
        return ""
    target = match["target"].strip()
    floor = ADULT_FLOOR.fullmatch(target)
    allowed = {"접수 마감 시각 미확인", "필수 자격 추가 확인 필요"}
    if floor:
        allowed.add("예외·제한 조건 확인 필요")
    if set(card.get("flags", [])) - allowed:
        return ""
    if CITIZEN.fullmatch(target):
        checks["citizen_only"] = STATUS[profile.get("citizen") or "unknown"]
        reason = "대한민국 국민 요건을 충족해요."
    elif floor:
        # Only a positive adult answer implies this lower bound. No upper bound or other age.
        answer = checks.pop("age_range", "미확인")
        confirmed = profile.get("adult") == "yes" and answer != "불충족"
        checks["만 18세 이상"] = "충족" if confirmed else answer
        reason = "성인이라고 답해 만 18세 이상 요건을 충족해요." if confirmed else "만 18세 이상 요건을 확인했어요."
    elif re.fullmatch(r"대학(?:\(원\))?생\s*[,·/]\s*일반인(?:\s*[,·/]\s*스타트업)?", target):
        if profile.get("education") != "student":
            return ""
        checks["대학생 자격"] = "충족"
        reason = "대학생으로 참가할 수 있어요."
    elif criteria.OPEN.fullmatch(target):
        reason = "누구나 참가할 수 있어요."
    else:
        return ""
    limit = match["size"]
    checks["개인 참가 가능"] = "충족"
    return reason + " 개인 지원이 가능해요." + (f" 팀으로 참가하면 최대 {limit}명이에요." if limit else "")


def audience(card, lines, profile, checks):
    """Recognize narrow, explicit audiences. An unexplained constraint keeps the hold."""
    fields = card["fields"]
    if (fields["kind"] != "non_kdt" or card.get("verified") or card.get("question")
            or card.get("truncated") or card.get("accessNote") or card.get("organizerStale")
            or fields.get("topic_suggestions") or criteria.REFER.search(fields["source"])
            or set(card.get("flags", [])) - {"접수 마감 시각 미확인", "필수 자격 추가 확인 필요"}
            or LIMIT.search(card["title"] + "\n" + "\n".join(lines))):
        return ""
    targets = [m[1] for line in lines if (m := criteria.TARGET.match(line))]
    if len(targets) != 1:
        return ""
    target = targets[0]
    rest = [l for l in lines if not criteria.TARGET.match(l) and not CITIZEN.fullmatch(l)]
    if any(criteria.LIMIT.search(l) and not re.fullmatch(r"(?:팀\s*구성|지도\s*교수\s*섭외)\s*필수[.]?", l)
           for l in rest):
        return ""
    student = STUDENT.fullmatch(target)
    if student:
        if student[1]:
            from service.scout import campus_site
            if not campus_site(profile.get("school")):
                return ""
        label = "국내 대학 재학" if student[1] else "대학 재학"
        education = profile.get("education")
        checks[label] = "충족" if education == "student" else "불충족" if education == "graduate" else "미확인"
        return label + " 조건을 충족해요."
    if criteria.OPEN.fullmatch(target) or CITIZEN.fullmatch(target):
        if any(CITIZEN.fullmatch(l) for l in [target, *lines]):
            from service.eligibility import STATUS
            checks["citizen_only"] = STATUS[profile.get("citizen") or "unknown"]
            return "대한민국 국민 요건을 충족해요."
        return "주최 측이 참가 자격에 제한이 없다고 밝혔어요."
    return ""
