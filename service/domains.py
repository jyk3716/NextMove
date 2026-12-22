"""Subject and audience classification for live discovery, independent of eligibility."""
import re
from collections.abc import Collection
from contextlib import contextmanager
from contextvars import ContextVar

LABELS = {
    "ai_agent": "AI 에이전트", "nlp": "자연어 처리", "backend": "백엔드",
    "web_development": "웹 개발", "frontend": "프론트엔드", "game": "게임 개발",
    "mobile": "모바일 앱", "data": "데이터 분석", "ml": "AI·머신러닝",
    "security": "정보보안", "cloud": "클라우드·DevOps", "embedded": "임베디드·로봇",
    "design": "UI·UX 디자인", "algorithm": "알고리즘", "blockchain": "블록체인",
    "software": "개발 일반", "quantum": "양자 컴퓨팅",
}

_live = ContextVar("live_board_topics", default=False)


@contextmanager
def live_topics():
    """Only a live board operation may extend the pinned model's request vocabulary."""
    token = _live.set(True)
    try:
        yield
    finally:
        _live.reset(token)


class Vocabulary(Collection):
    def __init__(self, original):
        self.original = frozenset(original)
        self.extended = self.original.union(LABELS)

    def current(self):
        return self.extended if _live.get() else self.original

    def __iter__(self):
        return iter(self.current())

    def __len__(self):
        return len(self.current())

    def __contains__(self, topic):
        return topic in self.current()


PATTERNS = {
    "frontend": r"프론트\s*엔드|front[- ]?end|(?<![a-z])(?:react(?!\s*native)|vue|angular|svelte|next\.js)(?![a-z])",
    "game": r"게임\s*(?:개발|제작|기획|디자인|잼|엔진|프로그래밍|을\s*만드)|game\s*(?:dev|design|jam|programming)|\bunity\b|언리얼|unreal engine",
    "mobile": r"모바일\s*(?:앱|어플|애플리케이션|개발)|(?:앱|어플)\s*(?:제작|개발)|안드로이드|(?<![a-z])(?:android|ios|flutter|react\s*native|swiftui|mobile app)(?![a-z])",
    "data": r"데이터\s*(?:분석|엔지니어링|시각화|과학|사이언스(?!학과))|빅데이터|data (?:analy|science|engineer|visuali)",
    "security": r"보안(?!학과|·개인정보)|화이트\s*해커|해킹|(?<![a-z])(?:cyber[- ]?)?security(?![a-z])|\bCTF\b",
    "cloud": r"클라우드|쿠버네티스|데브옵스|\b(?:devops|cloud|kubernetes|docker|awskrug|aws|azure|gcp)\b",
    "embedded": r"임베디드|펌웨어|로봇|온디바이스|아두이노|자율\s*주행\s*(?:챌린지|경진대회|로봇|차량|개발)|(?<![a-z])(?:embedded|robotics|iot|firmware|microcontroller)(?![a-z])",
    "design": r"사용자\s*경험\s*디자인|프로덕트\s*디자인|(?<![a-z])(?:ui/?ux|ux/?ui|ui\s*디자인|ux\s*디자인|figma)(?![a-z])",
    "algorithm": r"알고리즘\s*(?:대회|경진|공부|스터디|문제|강의|교육|캠프|특강|설계)|코딩\s*(?:테스트|경진대회)|코테\s*습관|competitive programming|algorithm contest",
    "blockchain": r"블록체인|스마트\s*컨트랙트|blockchain|web3|smart contract",
    "software": r"(?:소프트웨어|\bSW)[ \t]*(?:개발|제작|설계|엔지니어링)|\bsoftware (?:development|engineering)\b",
    "quantum": r"양자[ \t]*(?:컴퓨팅|컴퓨터|알고리즘|해커톤)|\bquantum (?:computing|computer|algorithm|(?:\w+ ){0,2}hackathon)\b",
}

# A heading that explicitly opens applications takes priority over administrative terms.
ADMIN = re.compile(
    r"졸업\s*(?:요건|학점|심사|사정|인증)|이수\s*(?:체계|학점|구분)|교과과정\s*(?:개편|변경)|대학요람|"
    r"학사\s*(?:관련|공지|안내|일정|FAQ)|수강\s*(?:신청|정정|변경)|휴복학|등록금\s*납부|"
    r"(?:공식|학부)\s*(?:YouTube|유튜브|페이스북|인스타그램)|"
    r"(?:심사|수상|선정|선발|합격)\s*결과|합격자\s*발표|상금\s*(?:서류|지급)|"
    r"플랫폼.*리뉴얼|학기\s*운영\s*일정|지원프로그램\s*신청\s*자격\s*안내", re.I)
OPENING = re.compile(r"모집|채용|공모|신규\s*접수|추가\s*(?:신청|접수)|참가\s*신청|지원자\s*접수|신청\s*기간")
INVITATION = re.compile(r"(?:참가자|지원자|신청자|교육생|수강생|인턴|참여자|멘토|팀원)(?:를|을)?\s*(?:추가\s*)?모집|참가\s*신청\s*(?:기간|방법|링크|바로가기)")


def administrative(title, source):
    if (re.search(r"관련\s*안내$", title) and re.search(r"공지기간\s*\d{4}-\d\d-\d\d\s*~\s*9999-12-31", source)
            and not OPENING.search(title) and not INVITATION.search(source)
            and not re.search(r"상시|접수\s*(?:기간|기한)|신청\s*기간", source)):
        return True
    return bool(ADMIN.search(title) and not OPENING.search(title)
                and not INVITATION.search(source.partition("이전글")[0].partition("다음글")[0]))


DEVELOPMENT = {"backend", "web_development", "frontend", "game", "mobile", "software"}
BUILD = re.compile(
    r"(?:앱|서비스|챗봇|소프트웨어|솔루션|MVP|프로토타입|웹|게임|프로그램|프로젝트)(?:(?!연구·개발).){0,26}"
    r"(?:구현|개발|제작|만들|만드|구축|배포|빌드)|(?:build|develop|ship|create).{0,30}\b(?:apps?|products?|services?|MVP|prototypes?|software)\b|"
    r"바이브\s*코딩|vibe coding|(?:활용한?|활용해|도구로|기반)\s*(?:코딩|개발|프로그래밍)|"
    r"(?:만든|만드는)\s*(?:앱|서비스|게임|웹)|코딩\s*(?:실습|대회|경진|교육)|프로그래밍\s*(?:실습|대회|교육)|"
    r"개발(?:자)?\s*(?:실습|프로젝트|양성|부트캠프|아카데미|공모전|경진대회|대회|해커톤)|개발·영상 공모전", re.I)
MODEL = re.compile(r"딥\s*러닝|머신\s*러닝|기계\s*학습|컴퓨터\s*비전|(?:모델|신경망)\s*(?:을\s*)?(?:학습|훈련|최적화|성능|정확도|평가|연구)|"
                   r"파인\s*튜닝|machine learning|deep learning|computer vision|fine[- ]?tuning|train (?:a |your )?model|model evaluation", re.I)


def activity_topics(topics, text):
    """Classify the work itself. A product can involve both training and implementation."""
    body = "\n".join(line for line in text.splitlines() if not re.match(
        r"^(?:주최|주관|후원|분류|장소|문의|언론 보도|관련 기사|예시)\s*[:：·]", line))
    model = any(MODEL.search(line) and not re.search(
        r"모델 학습 (?:없이|불필요|금지)|학습하지 않|전공|우대 사항|선수 지식", line) for line in body.splitlines())
    if model and "ml" not in topics:
        topics.append("ml")
    if re.search(r"(?:웹|web)\s*(?:서비스|앱|app|service)", body, re.I) and "web_development" not in topics:
        topics.append("web_development")
    if DEVELOPMENT.intersection(topics):
        return
    if re.search(r"아이디어만(?!\s*(?:있|갖고|가지고))|개발 없이|코딩 없이|개발 불필요|아이디어 해커톤", body):
        return
    # An invitation to beginners ("아이디어만 있다면") is compatible with hands-on work.
    build_session = (re.search(r"해커톤|hackathon", body, re.I) and
                     re.search(r"(?m)^(?:\d{1,2}:\d\d\s+)?개발\s*(?:시작|및\s*발표\s*준비)\s*$", body))
    if BUILD.search(body) or build_session or (not model and re.search(r"AI\s*해커톤|AI hackathon", body, re.I)):
        topics.append("software")


def related(topics, goals):
    """Adjacent development opportunities stay visible without inventing an exact match."""
    return ("software" in topics and set(goals).isdisjoint(topics)
            and bool((DEVELOPMENT | {"ai_agent"}).intersection(goals))
            and not (DEVELOPMENT - {"software"}).intersection(topics))


def enrich(fields, source):
    text = re.split(r"(?m)^\s*(?:이전글|다음글|\[포스터 OCR)", source, maxsplit=1)[0]
    text = re.sub(r"(?i)https?://\S+|\S+@\S+|AI융합대학|(?:사이버)?보안학과", "", text)
    topics = [k for k in fields["topics"] if k != "other"]
    if "web_development" in topics and not re.search(r"웹(?!\s*백엔드|3|사이트|페이지|주소)", text, re.I):
        topics.remove("web_development")
    for key, pat in PATTERNS.items():
        if key not in topics and re.search(pat, text, re.I):
            topics.append(key)
    if "web_development" not in topics and re.search(r"풀\s*스택|full[- ]?stack|웹\s*개발|next\.js|web development", text, re.I):
        topics.append("web_development")
    activity_topics(topics, text)
    fields["topics"] = topics or ["other"]
    fields["topic_suggestions"] = [k for k in fields.get("topic_suggestions", []) if k not in topics]
    return fields
