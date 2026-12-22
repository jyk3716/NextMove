"""Evidence for unverified notices. Never decide approval or clear a policy hold."""
import re
from urllib.parse import urlsplit

from service import conditions

PREFIX = re.compile(r"^(?:(?:[가-하]|\d{1,2})[.)]\s*|[❍Ο●○◯◆◇•■□▶▷✔✓※*#·ㆍ①-⑳➊-➓-]\s*)+")
TARGET = re.compile(
    r"^(?:(?:참가|지원|모집|신청|교육|참여|선발)\s*(?:대상|자격|요건|조건)|자격\s*요건|대\s*상|"
    r"eligibility(?: requirements)?|who can (?:apply|participate)\??)(?:\s*[:：]\s*|\s+|$)(.*)", re.I)
BOUNDARY = re.compile(
    r"^(?:평가|시상|문의|주최|장소|지원 방법|참가 신청|모집 분야|일시|모집 기간|신청 기간|제출물|"
    r"심사 기준|접수 기간|본선|선택|유의사항|선발 방법|일정|다음글|이전글|프로그램 세부|총상금|첨부해|"
    r"우대|가점|(?:접수|신청|모집|지원)\s*(?:방법|기간|마감|기한)|choose a track|how to apply|prizes|timeline|apply now)", re.I)
NOT_TARGET = re.compile(r"^(?:상|수상|시상|\(|·|\d+\s*(?:만?원|팀))|(?:\d+층|라운지|강당|회의실|상금|시상금|최우수상|우대 사항)")
SENTENCE = re.compile(
    r"(?:학생|재학생|직장인|개발자)(?:이?라면|이면)\s*누구나|초대받은\s*사용자만|"
    r"성인은\s*참여할 수|(?:참가|신청|지원|참여)(?:할 수 있|이? 가능)한 (?:사람|분)은|"
    r"\b(?:open to (?:all|students)|must be (?:a |an )?(?:student|resident))\b", re.I)
TEAM = re.compile(r"팀 지원 시\s*[^()]{1,36}소속 학생이 최소 (?:한|\d+) 명 포함돼야 합니다\.?")
OPEN = re.compile(
    r"(?:(?:(?:참가|참여|지원|신청)\s*)?(?:자격|대상|조건|요건)\s*[:：]?\s*)?"
    r"(?:누구나(?:\s*(?:참여|지원|신청|참가)\s*가능(?:합니다)?)?|"
    r"(?:(?:참가|참여|지원|신청)\s*)?제한(?:이|사항)?\s*없(?:음|습니다)|"
    r"open to (?:everyone|all))[.!]?", re.I)
REFER = re.compile(r"첨부\s*(?:파일|문서|자료|참조|확인)|붙임|포스터|상세\s*(?:공고|안내)\s*(?:확인|참조)|"
                   r"(?:자격|조건|대상).{0,20}(?:별도|참조|참고|확인|추후)|\[포스터 OCR")
LIMIT = re.compile(
    r"자격|요건|(?:참가|신청|지원|모집|참여)\s*(?:대상|조건)|제한|대상자|(?:^|\s)단[,， ]|"
    r"제외|예외|한정|한함|불가|한해|한하|필수|보유자|해당자|초대|선발자|국적|거주|국내|소속|"
    r"학생|재학|휴학|졸업|학년|학위|성인|연령|나이|\d+\s*세|직장인|미취업|경력|"
    r"팀\s*(?:구성|대표|단위|참가|참여|지원)|\d+\s*인(?:\s*팀|\s*이[상하])|"
    r"만\s*(?:참여|신청|참가|지원|가능)|누구나|"
    r"\b(?:eligible|eligibility|only|must|required|invitation|students?|residents?|ages?|teams?|except)\b", re.I)


def table_label(text):
    return re.sub(r"^((?:참가|신청|지원|접수|모집)\s*(?:기간|기한|마감|대상|자격|방법))\s*[|｜]\s*",
                  r"\1: ", text)


def lines_of(source):
    body = source.partition("[포스터 OCR")[0]
    lines = []
    for text in body.splitlines():
        if re.match(r"^\s*(이전글|다음글)", text):
            break
        text = PREFIX.sub("", text.strip()).strip()
        text = re.sub(r"^(?:👥|📝)\s*", "", text)
        # Some public boards convert two-column tables to a line with a vertical bar.
        text = table_label(text)
        text = re.sub(r"^\[((?:참가|지원|접수|모집|신청|제출|필수|자격|대상|준비)[ 가-힣]{0,12})\]", r"\1 ", text).strip()
        if text:
            lines.append(text)
    return lines


def quotations(lines):
    """Keep exceptions with the target. Avoid venue, prize, navigation and example text."""
    found = []
    for i, line in enumerate(lines):
        match = TARGET.match(line)
        if not match:
            continue
        body = match[1].strip()
        rows = [body] if body else lines[i+1:i+3]
        for row in rows:
            if len(row) < 3 or BOUNDARY.match(row) or NOT_TARGET.search(row) or TARGET.match(row):
                break
            found.append(row)
    if not found:
        for line in lines:
            if re.search(r"예시|예를 들어|우대|가점|예제|https?://", line):
                continue
            for part in re.split(r"(?<=[.!?])\s+", line):
                if SENTENCE.search(part) or re.match(r"만\s*\d{1,2}세\s*이상\s*또는.{1,80}졸업.{0,32}지원\s*가능", part):
                    found.append(part)
    if any("참여학과" in q for q in found):
        found.extend(l for l in lines if re.match(r"모집\s*인원\s*[:：]\s*[가-힣]+대학교\s+학생", l))
    if not found:
        found.extend(l for l in lines if re.search(r"\bUniversity\s+only\b", l, re.I))
    return list(dict.fromkeys(q if len(q) <= 240 else q[:239] + "…" for q in found))[:3]


def campus_limit(lines):
    """A school must be named in the participant condition, never just the host or venue."""
    targets = [m[1] for line in lines if (m := TARGET.match(line))]
    if len(targets) != 1 or re.search(
            r"타\s*대학|다른\s*대학|전국|무관|우대|가점|누구나|제한\s*없|예외|또는|외부|지원\s*가능|참가\s*가능",
            "\n".join(lines)):
        return ""
    target = targets[0]
    school = r"(?!(?:참여|소속|주최|운영|협약|우리|해당)대학교)[가-힣]{2,14}대학교"
    group = re.fullmatch(rf"({school}(?:\s*[,·]\s*{school})+)\s+소속\s+재학생[.]?", target)
    if group and 2 <= target.count("대학교") <= 16:
        return ", ".join(re.split(r"\s*[,·]\s*", group[1]))
    # The university qualifies the entire named academic audience, even when
    # the final student status is phrased as a longer faculty/year condition.
    academic_audience = re.fullmatch(
        rf"({school})\s+(?:학부[·/ㆍ]대학원\s+재학생\s+및\s+(?:미취업|취업하지 않은)\s+졸업생|"
        r"[가-힣A-Za-z· ]+(?:학부|학과|전공)\s+\d\s*(?:[~∼～–-]\s*\d\s*)?학년"
        r"\s+중\s+(?:행사|교육|활동)\s*기간에\s+재학\s*중인\s*학생)[.]?", target)
    if academic_audience and target.count("대학교") == 1:
        return academic_audience[1]
    faculty = re.fullmatch(
        rf"({school})\s+[가-힣A-Za-z· /()]+(?:학부|학과|대학|전공)\)?\s+재학생"
        r"(?:\s*(?:※|\().{0,35}제외\)?)?", target)
    if faculty and target.count("대학교") == 1:
        return faculty[1]
    if re.fullmatch(r".{0,32}참여학과\s*소속\s*재학생", target):
        quotas = [m[1] for line in lines if (m := re.fullmatch(
            rf"모집\s*인원\s*[:：]\s*({school})\s+학생\s*\d+\s*명(?:\s*내외)?(?:\s*\([^()]+\))?", line))]
        if len(quotas) == 1 and "\n".join(lines).count("대학교") == 1:
            return quotas[0]
    return ""


def application_forms(lines):
    """Collect named documents only. Do not copy email addresses, links or optional examples."""
    forms = []
    for i, line in enumerate(lines):
        if re.search(r"선택|예시|면제|불필요|생략|택\s*1|또는|필요\s*없", line):
            continue
        method = re.match(r"^(?:접수|신청|지원)\s*방법\s*[:：]\s*(.+)", line)
        if method and re.search(r"제출|작성|접수", method[1]):
            form = re.search(r"접수양식\s*\(([^()]{1,20}서)\)|((?:참가\s*)?신청\s*(?:서식|서)|제안서|기획서)", method[1])
            if form and re.fullmatch(r"[가-힣 ]+", form[1] or form[2]):
                forms.append(form[1] or form[2])
        if re.fullmatch(r"(?:신청방법\s*&\s*)?제출\s*서류", line):
            if sum(bool(re.fullmatch(r"\d+부문", part)) for part in lines[i+1:]) > 1:
                continue
            for doc in lines[i+1:i+5]:
                if re.fullmatch(r"\d+부문", doc):
                    if doc != lines[i+1]:
                        break
                    continue
                if not re.fullmatch(r"[가-힣 ]{2,50}(?:서|서류|서식)", doc) or re.search(
                        r"선택|예시|면제|해당자|또는|생략|불필요", doc):
                    break
                forms.extend(re.split(" 및 ", doc))
    return list(dict.fromkeys(forms))


def supplement(fields, lines):
    """Only single, explicit target sections. Leave alternatives and exceptions unresolved."""
    targets = [m[1] for line in lines if (m := TARGET.match(line))]
    body = "\n".join(lines)
    # A separate 'leave students allowed' statement is not an exclusive
    # allow-list when the primary audience explicitly includes undergraduates.
    if (fields["study_options"] in ("", "leave") and any(re.search(r"대학생(?:[,·ㆍ /]|$)", t) for t in targets)
            and re.search(r"휴학생\s*(?:도\s*)?가능", body)
            and not re.search(r"(?:재학생|대학생).{0,12}(?:제외|불가|금지)|휴학생\s*(?:만|전용)|또는|혹은", body)):
        fields["study_options"] = "leave,student"
        fields["rules"] = sorted(set(fields["rules"]) - {"undergraduate", "graduated"} | {"other_unknown"})
    # An explicit previous-course prohibition applies even when the provider
    # omits the word 'general' and only the card-based course type is known.
    if (fields["kind"] != "non_kdt" and any(re.search(
            r"(?:KDT|K-디지털\s*트레이닝|K-Digital Training)\s*수강\s*(?:경험|이력)이\s*없(?:는|어야)",
            t, re.I) for t in targets)
            and not re.search(r"심화|예외|또는|혹은|우대|제한\s*없|무관", body)):
        rules = set(fields["rules"])
        if "regular_completed" not in rules:
            rules.discard("no_training_restriction")
            rules.discard("prior_training_unknown")
            rules.add("regular_unused")
            fields["rules"] = sorted(rules)
    if fields["kind"] != "non_kdt" or sum(bool(TARGET.match(l)) for l in lines) != 1:
        return
    if not fields.get("schools") and (school := campus_limit(lines)):
        fields["schools"] = school
        if re.search(r"학부|학과|전공|대학 재학생", "\n".join(lines)):
            fields["department"] = "unknown"
        if re.search(r"학부[·/ㆍ]대학원\s+재학생\s+및\s+(?:미취업|취업하지 않은)\s+졸업생", targets[0]):
            fields["study_options"] = "student,graduate"
            fields["rules"] = sorted(set(fields["rules"]) - {"undergraduate", "graduated"} | {"other_unknown"})
    if re.search(r"타\s*대학|다른\s*대학|전국|무관|제외|예외|외부|가점|예시|대학원생|누구든|"
                 r"이외|제한 없|(?:^|\n)(?:또는|혹은|단,)|(?:참여|신청|참가|지원)\s*가능", body):
        return
    quotes = quotations(lines)
    if not quotes:
        return
    first = quotes[0]
    school, _, team = first.partition("(")
    if (TEAM.fullmatch(team.removesuffix(")")) and first.endswith(")") and
            re.fullmatch(r"[가-힣]+대학교 재학생 및 휴학생 누구나", school) and
            body.count("대학교") == 1 and not fields.get("schools")):
        fields["schools"] = conditions.school_name(school)
    if re.fullmatch(r"[가-힣A-Za-z]+(?:융합|공과|사범|예술|과학)대학 재학생 및 휴학생", first) and not fields.get("department"):
        fields["department"] = "unknown"
    if (re.fullmatch(r"[\w· ,()]{1,70}관련 학과 졸업예정자\s*\(또는 기졸업자\)", first)
            and body.count("졸업예정자") == 1 and not fields.get("study_options")
            and not re.search(r"재학생|휴학생|비전공|(?:지원|참가) 가능|중 하나", body)):
        fields["study_options"] = "expected,graduate"
        fields["department"] = "unknown"


def disclosure(card, quotes, lines, checks, value, source):
    """Describe what an official text says. This is not a grant of eligibility."""
    f = card["fields"]
    if (not card["official"] or checks or f["kind"] != "non_kdt"
            or any(card.get(k) for k in ("inviteOnly", "poster", "truncated", "question", "accessNote", "manual"))
            or REFER.search(f["source"]) or "예외·제한 조건 확인 필요" in card.get("flags", [])):
        return ""
    public = [line for line in lines if OPEN.fullmatch(line)]
    rest = []
    for i, line in enumerate(lines):
        heading = TARGET.fullmatch(line)
        if heading and not heading[1] and i+1 < len(lines) and lines[i+1] in public:
            continue
        if line not in public:
            rest.append(line)
    if (any(not OPEN.fullmatch(q) for q in quotes)
            or any(TARGET.match(line) or LIMIT.search(line) for line in [card["title"], *rest])):
        return ""
    if public:
        return "제한 없음"
    # A title, button or date by itself says nothing about eligibility.
    body = "\n".join(lines)
    instructions = re.search(r"(?:접수|신청|참가|지원)\s*방법|제출\s*(?:서류|물|자료)|준비물|진행\s*순서|심사\s*기준", body)
    if instructions and ((value and source == "원문") or (len(body) >= 250 and len(lines) >= 5)):
        return "기재 없음"
    return ""


def campus_mismatch(card, lines, school):
    """Require a named university, a matching student-only clause and institutional host."""
    from service.scout import campus_site
    if not campus_site(school) or not card["official"] or any(card.get(k) for k in (
            "manual", "poster", "accessNote", "truncated", "organizerStale", "verified")):
        return ""
    if re.search(r"\b(?:or|also|not|except|other|external|partner|outside|invited|open|guests?|unless|"
                 r"non|example|alumni|including|visitors?|worldwide|anyone|everyone)\b|"
                 r"타\s*대학|외부|예외|무관|누구나", "\n".join(lines), re.I):
        return ""
    names = [m[1] for line in lines if (m := re.search(
        r"(?:^|[·|:]\s*)([A-Z][a-z]+(?: [A-Z][a-z]+){0,3} University) only[.]?$", line))]
    if len(names) != 1 or sum("university" in l.lower() for l in lines) != 1:
        return ""
    initials = "".join(word[0] for word in names[0].split())
    try:
        host = urlsplit(card.get("url") or "").hostname or ""
    except ValueError:
        return ""
    if not ("." + host).endswith("." + initials.lower() + ".edu"):
        return ""
    rule = re.compile(rf"(?:who can (?:join|apply|participate)\??|eligibility)\s*[|:]\s*{initials} students only[.]?", re.I)
    if sum(bool(rule.fullmatch(l)) for l in lines) != 1 or sum("student" in l.lower() for l in lines) != 1:
        return ""
    return names[0]


def gap(card, quotes, lines):
    """A concrete check and its next action, separate from any deadline issue."""
    if card.get("inviteOnly"):
        return "초대 여부", "주최 측에서 받은 초대 링크나 코드 확인"
    if not card["official"] and not card.get("poster"):
        return "목록만 수집", "주최 측 원문에서 참가 대상과 제한 사항 확인"
    text = " ".join(quotes)
    if re.search(r"\b(?:University|students)\s+only\b", "\n".join(lines), re.I):
        return "지정 학교 소속", "주최 측이 지정한 학교와 재학 중인 학교의 영문명 대조"
    if "대표 요건" in "\n".join(lines) and "참가제한" in text and any("한국 국적자" in l for l in lines):
        return "트랙·대표 자격", "트랙별 참가 제한과 개인·팀 대표의 국적 및 소속 요건 확인"
    if TEAM.search(text):
        return "팀 지원 시 소속 요건", "팀으로 지원한다면 지정 단과대 소속 팀원이 있는지 확인"
    if re.search(r"팀\s*구성.{0,15}\d+\s*인\s*이하", text):
        return "팀 인원 제한", "팀으로 지원한다면 팀 인원이 공고의 상한 이내인지 확인"
    if re.search(r"만\s*\d+세\s*이상\s*또는.{1,80}졸업", text):
        return "연령 또는 졸업 시기", "나이와 졸업 시기 중 한 가지 조건을 충족하는지 확인"
    if "수강생 중" in text and "결선 통과" in text:
        return "수강·예선 이력", "해당 과목 수강 및 결선 진출 여부 확인"
    if "구성원" in text:
        return "기관 소속", "공고에서 지정한 기관의 구성원에 해당하는지 확인"
    if "보유자" in text and "역량" in text:
        return "직무 역량", "자격 요건에 적힌 기술을 활용할 수 있는지 확인"
    if "미성년자" in text:
        return "연령별 참여 조건", "연령에 따른 운영진 확인 절차와 참여 범위 대조"
    if "students worldwide" in text.lower() and "teams of up to" in text.lower():
        return "학생 신분·팀 구성", "허용 학적과 팀 인원 한도를 원문과 대조"
    if card.get("poster"):
        return "포스터 대조 필요", "포스터 원본에서 참가 대상과 예외 조건 확인"
    if not quotes:
        if any((m := TARGET.fullmatch(l)) and not m[1] for l in lines):
            return "자격란에 제목만 표시", "신청 페이지에서 지원 대상과 예외 조건 확인"
        if card.get("truncated"):
            return "본문 일부만 수집", "원문 전체에서 지원 대상과 제한 사항 확인"
        if REFER.search(card["fields"]["source"]):
            return "별도 안내 참조", "첨부 자료나 별도 안내에서 참가 조건 확인"
        if any(LIMIT.search(l) for l in lines):
            return "참가 조건 대조", "본문의 대상·제한 사항을 신청 조건과 대조"
        return "상세 모집 요강 부족", "상세 모집 요강에서 참가 조건 확인"
    return "지원 범위·예외", "인용된 지원 대상과 추가 제한 사항 대조"
