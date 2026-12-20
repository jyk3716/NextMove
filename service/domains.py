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
    "software": "소프트웨어 개발", "quantum": "양자 컴퓨팅",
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
    "ml": r"머신\s*러닝|딥\s*러닝|컴퓨터\s*비전|기계\s*학습|인공지능(?!\s*에이전트)|machine learning|deep learning|computer vision|(?<![a-z])(?:AI|ML)(?![a-z]|\s*(?:에이전트|agent))",
    "security": r"보안(?!학과|·개인정보)|화이트\s*해커|해킹|(?<![a-z])(?:cyber[- ]?)?security(?![a-z])|\bCTF\b",
    "cloud": r"클라우드|쿠버네티스|데브옵스|\b(?:devops|cloud|kubernetes|docker|awskrug|aws|azure|gcp)\b",
    "embedded": r"임베디드|펌웨어|로봇|온디바이스|아두이노|(?<![a-z])(?:embedded|robotics|iot|firmware|microcontroller)(?![a-z])",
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
    return bool(ADMIN.search(title) and not OPENING.search(title)
                and not INVITATION.search(source.partition("이전글")[0].partition("다음글")[0]))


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
    if not topics and "해커톤" in text and re.search(r"직접 (?:서비스|프로그램)[을를]? ?(?:만들|만드|개발|구현)", text):
        topics.append("software")
    fields["topics"] = topics or ["other"]
    fields["topic_suggestions"] = [k for k in fields.get("topic_suggestions", []) if k not in topics]
    return fields
