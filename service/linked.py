"""Read organizer pages for supported event directory links. No arbitrary URL fetches."""

from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime
from http.client import HTTPException
import re
from time import monotonic, sleep
from urllib.parse import urlsplit
from urllib.robotparser import RobotFileParser

from service import deadlines, sources
from service.evaluation import signature

# Only these paths are eligible. A directory row cannot choose a redirect or a query.
PATHS = {
    "aifellowship.krafton.com": r"/",
    "silsokplus.com": r"/expo",
    "bdai.co.kr": r"/lectures/contest/[0-9]{1,6}/",
    "daker.ai": r"/public/hackathons/[a-z0-9-]{1,120}",
    "hackon.kr": r"/e/[a-zA-Z0-9]{4,30}",
    "luma.com": r"/[a-zA-Z0-9_-]{4,60}",
}
FAIL = (ValueError, OSError, HTTPException)
BLOCK = re.compile(r"접수\s*(?:조기\s*)?종료|모집\s*취소|등록\s*마감됨|Event Full|Registration Closed|Sold Out|Applications? Closed", re.I)
UNSAFE = re.compile(r"연장\s*(?:예정|검토)|일정\s*변경|접수\s*마감\s*변경|조기\s*마감|선착순|마감일\s*연장")


def routes(url):
    parsed = urlsplit(url)
    host, path = parsed.netloc, parsed.path or "/"
    if (parsed.scheme != "https" or host not in PATHS or not re.fullmatch(PATHS[host], path)
            or parsed.fragment or (parsed.query and not (host == "silsokplus.com" and parsed.query == "ref=devevent"))):
        return []
    base = "https://" + host + path
    return [base, base + "?section=faq&tab=overview"] if host == "bdai.co.kr" else [base]


def plan(leads, previous):
    """Rotate hosts independently, including notices that left the monthly directory."""
    groups, queued = {}, set()
    rows = list(leads)
    for c in previous:
        if c["site"] == "dev" and c.get("links") and not c.get("archived"):
            rows.append(dict(site="dev", url=c["url"], title=c["title"], org=c["fields"]["org"],
                             official=False, source=c.get("listing", "")))
    for lead in rows:
        urls = routes(lead["url"])
        if not urls or urls[0] in queued:
            continue
        queued.add(urls[0])
        groups.setdefault(urlsplit(urls[0]).netloc, []).append((lead, urls))
    last = {c["url"]: c.get("checked", "") for c in previous if c.get("links")}
    for host, jobs in groups.items():
        groups[host] = sorted(jobs, key=lambda j: last.get(j[0]["url"], ""))[:3]
    return groups


def enrich(leads, previous, fetch=sources.download, pause=sleep, *, rendered=None, issues=None):
    """A supplied mapping replays text from a separate public reader without issuing HTTP."""
    groups = plan(leads, previous)

    def read_group(pair):
        host, jobs = pair
        errors = []
        try:
            if rendered is None:
                robots = RobotFileParser()
                robots.parse(fetch("https://" + host + "/robots.txt").splitlines())
                delay = max(1, robots.crawl_delay(sources.BOT) or 0)
                if delay > 15:
                    raise ValueError("수집 간격 초과")
        except FAIL as exc:
            return [], [sources.problem(exc, "robots", "https://" + host)]
        out = []
        start = monotonic()
        for lead, urls in jobs:
            if monotonic() - start > 45:
                errors.append(sources.problem(TimeoutError(), "detail", urls[0]))
                break
            try:
                pages = []
                for url in urls:
                    if rendered is None:
                        if not robots.can_fetch(sources.BOT, url):
                            raise ValueError("수집 제한")
                        pause(delay)
                        page = sources.Page(fetch(url), separate_inline=host == "aifellowship.krafton.com").text
                        if not page:
                            raise ValueError("정적 본문 없음")
                    else:
                        page = rendered.get(url, "")
                    if len(page) < 80 or re.search("Just a moment|Access Denied|페이지를 찾을 수 없|접근이 제한", page):
                        raise ValueError("본문 확인 실패")
                    pages.append(page)
                body = "\n".join(pages)
                # Stop before the developer API, user gallery and unrelated collaboration form.
                if host == "silsokplus.com" and "오픈 접수 —" in body:
                    body = body.split("오픈 접수 —", 1)[0].strip()
                if host == "aifellowship.krafton.com":
                    years = set(re.findall(r"\b20\d\d\b", lead["title"]))
                    if not years or not all(re.search(y + r"\s+KRAFTON AI FELLOWSHIP", body, re.I) for y in years):
                        raise ValueError("다른 기수")
                out.append(dict(lead, links=urls, listing=lead["source"], source=body[:20000],
                                official=True, truncated=len(body) > 20000))
            except FAIL as exc:
                errors.append(sources.problem(exc, "detail", url))
        return out, errors

    rows = []
    with ThreadPoolExecutor(max_workers=4) as pool:
        for group, errors in pool.map(read_group, groups.items()):
            rows.extend(group)
            if issues is not None:
                issues.extend(errors)
    wanted = sum(len(jobs) for jobs in groups.values())
    complete = {r["url"] for r in rows}
    return rows + [l for l in leads if l["url"] not in complete], {
        "attempted": wanted, "details": len(rows), "detail_errors": wanted - len(rows)
    }


def _fellowship(text, lines):
    """Recognize the published academic and internship clauses, fail closed on additional terms."""
    section = re.search(r"지원\s*요건\s*(.+?)\s*지원\s*방법", text, re.S)
    deadline = [l for l in lines if re.match(r"APPLICATION DEADLINE\b", l, re.I)]
    if (not section or len(deadline) != 1 or text.count("지원 요건") > 1
            or re.search(r"지원\s*(?:불가|제한)|지원할 수 없|국내 대학만|해당자만|제외 대상|지원 대상에서 제외",
                         text.replace(section[0], ""))):
        return
    terms = [l.strip(" *•-") for l in section[1].splitlines() if l.strip(" *•-")]
    if len(terms) != 3:
        return
    degree = re.fullmatch(r"(20\d\d)년\s*([12])학기 기준 학사 재학·수료 또는 졸업예정자", terms[0])
    months = re.fullmatch(r"(20\d\d)년 (\d{1,2})월부터 (\d{1,2})월까지 진행되는 인턴십에 참여할 수 있는 분", terms[1])
    if not degree or not months or terms[2] != "인턴십 기간 기준 석사 재학생 이상은 지원 불가":
        return
    start = date(int(months[1]), int(months[2]), 1)
    end = date(int(months[1]), int(months[3]), 1)
    limit = deadlines.parse_line(deadline[0][len("APPLICATION DEADLINE"):])
    if end < start or limit.date() >= start or "KST" not in deadline[0]:
        return
    # Both the landing banner and the detailed application section can publish a time.
    spans = [l for l in lines if re.match(r"^20\d\d[.]\s*\d+[.]\s*\d+\s*[~—–]", l)
             and re.search(r"\d+:\d+\s*KST", l)]
    if any(deadlines.parse_line(span) != limit for span in spans):
        return
    doc_block = re.search(r"제출\s*서류\s*필수\s*(.+?)\s*선택", text, re.S)
    if not doc_block or not re.search(r"AI Agent|LLM", text, re.I):
        return
    docs = [re.sub(r"^\s*(?:[0-9]+[.)]|[-*])\s*", "", l).strip()
            for l in doc_block[1].splitlines() if l.strip()]
    if not 1 <= len(docs) <= 12 or any(not 0 < len(d) <= 90 for d in docs):
        return
    periods = [f"{start.year}-{m:02}" for m in range(start.month, end.month+1)]
    return dict(proof=deadline[0], eligibility=terms, activity=[terms[1]], months=periods,
                question=(f"{degree[1]}년 {degree[2]}학기 학사 요건을 충족하며 {start.month}~{end.month}월 "
                          "인턴십에 참여할 수 있나요? 인턴십 당시 석사 재학생 이상은 제외돼요."),
                terms=dict(deadline=limit.strftime("%Y-%m-%dT%H:%M"), study_options="student,expected",
                           grad_from=degree[1] + ("-03" if degree[2] == "1" else "-09"), attendance="unknown",
                           topics=["ai_agent", "nlp"], docs=docs))


def _exhibition(text, lines):
    """A dated application window is useful even if it cannot safely produce an ICS time."""
    periods = re.findall(r"(20\d\d\.\d\d\.\d\d)\s*~\s*(20\d\d\.\d\d\.\d\d)\s*출품·투표 동시 진행", text)
    if len(periods) != 1:
        return
    start, end = [datetime.strptime(v, "%Y.%m.%d").date() for v in periods[0]]
    if start >= end or not re.search("AI 서비스·도구·챗봇", text):
        return
    target = next((l for l in lines if "참가 대상" in l and "대학생" in l and "1인 메이커" in l), "")
    age = next((l for l in lines if "만 14세 미만" in l and "접수를 받지 않" in l), "")
    if not target or not age or not all(word in text for word in ("출품 접수", "작품 소개", "사용한 AI", "링크")):
        return
    if re.search(r"대학생.{0,12}(?:참가 불가|제외)|참가자격 제한|거주자만|경력 필수|출품 불가|신청 불가", text):
        return
    proof = next(l for l in lines if "출품·투표 동시 진행" in l)
    return dict(proof=proof, eligibility=[target, age], activity=[], until=end.isoformat(),
                opens=start.isoformat(), condition="adult_student",
                question="출품일에 만 14세 이상인가요?",
                terms=dict(deadline="", topics=["ai_agent", "web_development"],
                           docs=["본인 작품의 공개 링크", "작품 소개와 직접 기여한 부분", "사용한 AI 도구"]))


def _student_event(text, lines):
    match = re.search(r"참가 신청 마감일\((20\d\d\.\d\d\.\d\d)\)", text)
    final = re.search(r"최종 발표 및 시상식\((20\d\d\.\d\d\.\d\d)\).{0,40}오프라인 참석이 필요", text)
    if not match or not final or not all(v in text for v in (
        "참가신청중", "대학(원)생 및 취업 준비생", "현직자 등 일반인은 참가 대상",
        "개인 신청도 가능합니다", "서비스 데모", "웹앱", "API")):
        return
    until = datetime.strptime(match[1], "%Y.%m.%d").date()
    return dict(proof=match[0], until=until.isoformat(), condition="student_final",
                question=f"현직자가 아닌 대학생이며 본선 진출 시 {final[1]} 현장 참석이 가능한가요?",
                eligibility=[l for l in lines if "대학(원)생 및" in l or "현직자 등 일반인" in l][:3],
                activity=[final[0]], terms=dict(deadline="", topics=["web_development","backend"],
                                               docs=["참가 신청과 팀 구성", "서비스 데모 준비"]))


READERS = {"aifellowship.krafton.com": _fellowship, "silsokplus.com": _exhibition,
           "bdai.co.kr": _student_event}


def inspect(row, original):
    text = row["source"]
    lines = [s.strip() for s in text.splitlines() if s.strip()]
    host = urlsplit(row["url"]).netloc
    closed = bool(BLOCK.search(text) or original["closed"])
    result = None
    if (host in READERS and not row.get("truncated") and not UNSAFE.search(text)
            and row["links"] == routes(row["url"])):
        try:
            result = READERS[host](text, lines)
        except (ValueError, StopIteration):
            pass
    original.update(links=row["links"], listing=row["listing"], closed=closed)
    if not result:
        fields = original["fields"]
        fields["rules"] = sorted(set(fields["rules"]) | {"other_unknown"})
        original["flags"] = ["공식 페이지의 자격·접수 조건 추가 확인 필요", *original["flags"]]
        original["version"] = signature([original["version"], closed, row["links"]])
        return original
    terms = result.pop("terms")
    fields = dict(title=row["title"], org=row["org"], source=text, url=row["url"],
                  kind="non_kdt", rules=["no_training_restriction"], topic_suggestions=[], notices=[], **terms)
    original.update(result, fields=fields, flags=[], verified=True,
                    version=signature([result, terms, closed, row["links"]]))
    return original


def day_decision(card, profile, now):
    """Recommend preparation during a dated window. Never manufacture a timed deadline."""
    day = now.date().isoformat()
    if day > card["until"]:
        return "SILENT", "접수 기간이 끝났어요."
    if day == card["until"]:
        return "DEFER", "오늘이 마감일이에요. 정확한 마감 시각은 원문에서 확인하세요."
    if day < card.get("opens", ""):
        return "SILENT", "접수 시작 전이에요."
    if not set(profile["goals"]).intersection(card["fields"]["topics"]):
        return "SILENT", "관심 분야가 달라요."
    if profile["education"] != "student":
        return "DEFER", "재학생 외 지원 경로는 별도 확인이 필요해요."
    if card["condition"] == "adult_student":
        if card.get("answer") == "no":
            return "SILENT", "최소 출품 연령을 충족하지 않아요."
        if profile.get("adult") != "yes" and card.get("answer") != "yes":
            return "DEFER", "참가 자격을 확인하려면 최소 출품 연령을 확인하세요."
        match = "대학생 개인 출품이 가능하고 연령 요건도 충족해요. 직접 만든 AI 서비스의 공개 링크와 제작 과정을 준비하세요."
    else:
        if card.get("answer") == "no":
            return "SILENT", "현직 여부 또는 본선 현장 참여 조건이 맞지 않아요."
        if card.get("answer") != "yes":
            return "DEFER", card["question"]
        match = "개인 지원 가능한 대학생 대상 대회예요. 웹앱·API 시연과 팀 구성을 준비하세요."
    return "RECOMMEND", match + " 마감 시각이 없어 일정은 만들지 않았어요."
