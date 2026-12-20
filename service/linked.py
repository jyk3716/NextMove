"""Read organizer pages for supported event directory links. No arbitrary URL fetches."""

from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta
from http.client import HTTPException
import re
from time import monotonic, sleep
from urllib.parse import urlsplit
from urllib.robotparser import RobotFileParser

from service import deadlines, domains, sources
from service.evaluation import signature

# Only these paths are eligible. A directory row cannot choose a redirect or a query.
PATHS = {
    "aifellowship.krafton.com": r"/",
    "silsokplus.com": r"/expo",
    "bdai.co.kr": r"/lectures/contest/[0-9]{1,6}/",
    "daker.ai": r"/public/hackathons/[a-z0-9-]{1,120}",
    "hackon.kr": r"/e/[a-zA-Z0-9]{4,30}",
    "luma.com": r"/[a-zA-Z0-9_-]{4,60}",
    "speeddemon.dev": r"/20[0-9]{2}/kr/",
    "aicommunitydays.ai": r"/hackathon/south-korea",
    "www.genrank.com": r"/ko-kr/contest",
    "selectstar.ai": r"/redteamchallenge/",
    "challenge.deepx.ai": r"/",
    "developeracademy.postech.ac.kr": r"/(?:apply|event/[a-z0-9-]{1,90})",
    "event-us.kr": r"/[a-zA-Z0-9_-]{1,64}/event/[0-9]{1,12}",
    "www.meetup.com": r"/[a-zA-Z0-9_-]{1,90}/events/[0-9]{1,12}/?",
    "openapi.kiwoom.com": r"/m/hackathon/hackathonIntro",
}
FAIL = (ValueError, OSError, HTTPException)
BLOCK = re.compile(r"접수\s*(?:조기\s*)?종료|모집\s*취소|등록\s*마감됨|Event Full|Registration Closed|Sold Out|Applications? Closed", re.I)
UNSAFE = re.compile(r"연장\s*(?:예정|검토)|일정\s*변경|접수\s*마감\s*변경|조기\s*마감|선착순|마감일\s*연장")


def devpost_host(host):
    return bool(re.fullmatch(r"[a-z0-9][a-z0-9-]{0,60}[a-z0-9]\.devpost\.com", host)
                and host.split(".")[0] not in {"www", "info", "secure", "help", "api", "admin", "blog"})


def routes(url):
    parsed = urlsplit(url)
    host, path = parsed.netloc, parsed.path or "/"
    if devpost_host(host) and parsed.scheme == "https" and path == "/" and not parsed.query and not parsed.fragment:
        return ["https://" + host + "/", "https://" + host + "/rules"]
    if (parsed.scheme != "https" or host not in PATHS or not re.fullmatch(PATHS[host], path)
            or parsed.fragment or (parsed.query and not (host == "silsokplus.com" and parsed.query == "ref=devevent"))):
        return []
    base = "https://" + host + path
    if host == "challenge.deepx.ai":
        return [base + "2027/en/"]
    if host == "openapi.kiwoom.com":
        return [base + "?dummyVal=0"]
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
    rotating = sorted((h for h in groups if devpost_host(h)), key=lambda h: last.get(groups[h][0][0]["url"], ""))
    for host in rotating[4:]:
        del groups[host]
    for host, jobs in groups.items():
        groups[host] = sorted(jobs, key=lambda j: last.get(j[0]["url"], ""))[:3]
    return groups


def event_matches(title, body):
    """Require the listed event near the top and some indication of actual event content."""
    def compact(s):
        return re.sub(r"[\W_]+", "", s.casefold())

    name = compact(title)
    return (len(name) >= 6 and name in compact(body[:1600])
            and bool(re.search(r"참가|접수|모집|신청|행사|세미나|일시|registration|attend|rsvp|details", body, re.I)))


def enrich(leads, previous, fetch=sources.download, pause=sleep, *, rendered=None, issues=None, extra=None):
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
            dynamic = False
            try:
                pages = []
                for url in urls:
                    if rendered is None:
                        if not robots.can_fetch(sources.BOT, url):
                            raise ValueError("수집 제한")
                        pause(delay)
                        page = sources.Page(fetch(url), separate_inline=host == "aifellowship.krafton.com").text
                        if not page and host == "daker.ai" and extra:
                            pause(delay)
                            dynamic = True
                            page = sources.Page(extra("dynamic", url)).text
                            words = re.findall(r"[가-힣A-Za-z0-9]{3,}", lead["title"].lower())
                            if (not any(w in page.lower() for w in words)
                                    or not re.search(r"참가|접수|신청", page) or len(page) < 200):
                                raise ValueError("정적 본문 없음")
                        if not page:
                            raise ValueError("정적 본문 없음")
                    else:
                        page = rendered.get(url, "")
                    if len(page) < 80 or re.search("Just a moment|Access Denied|페이지를 찾을 수 없|접근이 제한", page):
                        raise ValueError("본문 확인 실패")
                    pages.append(page)
                if devpost_host(host):
                    # Keep the official eligibility section without unrelated prize terms.
                    section = re.search(r"\b3\.\s*Eligibility\b(.{1,8500}?)\b4\.\s+[A-Z]", pages[1], re.S)
                    rules = section[1] if section else pages[1].partition("Join hackathon")[2]
                    pages[1] = "[Devpost eligibility]\n" + rules
                body = "\n".join(pages)
                if (host in ("www.meetup.com", "event-us.kr") or
                        (host == "developeracademy.postech.ac.kr" and urlsplit(urls[0]).path.startswith("/event/"))):
                    if not event_matches(lead["title"], body):
                        raise ValueError("목록과 일치하는 행사 본문 미확인")
                # Stop before the developer API, user gallery and unrelated collaboration form.
                if host == "silsokplus.com" and "오픈 접수 —" in body:
                    body = body.split("오픈 접수 —", 1)[0].strip()
                if host == "aifellowship.krafton.com":
                    years = set(re.findall(r"\b20\d\d\b", lead["title"]))
                    if not years or not all(re.search(y + r"\s+KRAFTON AI FELLOWSHIP", body, re.I) for y in years):
                        raise ValueError("다른 기수")
                out.append(dict(lead, links=urls, listing=lead["source"], source=body[:20000],
                                official=True, dynamic=dynamic, truncated=len(body) > 20000))
            except FAIL as exc:
                errors.append(sources.problem(exc, "dynamic" if dynamic else "detail", url))
        return out, errors

    rows = []
    with ThreadPoolExecutor(max_workers=4) as pool:
        for group, errors in pool.map(read_group, groups.items()):
            rows.extend(group)
            if issues is not None:
                issues.extend(errors)
    wanted = sum(len(jobs) for jobs in groups.values())
    complete = {r["url"] for r in rows}
    stats = {
        "attempted": wanted, "details": len(rows), "detail_errors": wanted - len(rows)
    }
    if extra:
        stats["dynamic"] = sum(bool(r.get("dynamic")) for r in rows)
    return rows + [l for l in leads if l["url"] not in complete], stats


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


def _solo_prototype(text, lines):
    """Cross-check the yearless registration window with the dated first deliverable."""
    if not all(mark in text for mark in ("모집중", "데이커라면 누구나", "1인 팀으로만", "오프라인 발표",
                                         "서비스 기획서 PDF", "UX/UI 설계서", "프로토타입", "AI")):
        return
    if re.search(r"비공개|초대 코드|지원 불가|참가 제한|학생만|접수 마감|모집 종료|유료|거주자", text):
        return
    windows = re.findall(r"참가 신청 기간\s*(\d+)/([0-9]+) (\d+:\d+) ~ (\d+)/(\d+) (\d+:\d+)", text)
    first = re.search(r"제출 기한:\s*(20\d\d)년 (\d+)월 (\d+)일 (\d+:\d+)\s*필수 제출물:[^\n]*서비스 기획서 PDF", text)
    if len(windows) != 1 or not first:
        return
    month, day, start_time, mm, dd, clock = windows[0]
    if (int(mm), int(dd), clock) != (int(first[2]), int(first[3]), first[4]):
        return
    end = datetime.strptime(f"{first[1]}-{mm}-{dd} {clock}", "%Y-%m-%d %H:%M")
    start = datetime.strptime(f"{end.year-(int(month)>end.month)}-{month}-{day} {start_time}", "%Y-%m-%d %H:%M")
    if not 0 < (end-start).days <= 180:
        return
    proof = next(l for l in lines if l.startswith("제출 기한:"))
    return dict(proof="참가 신청 기간 " + month + "/" + day + " " + start_time +
                " ~ " + mm + "/" + dd + " " + clock + " · 1차 " + proof,
                eligibility=[l for l in lines if "데이커라면 누구나" in l or "1인 팀으로만" in l or "결격사유" in l],
                opens=start.date().isoformat(), startsAt=start.strftime("%Y-%m-%dT%H:%M"), condition="solo_prototype",
                question="데이커 계정으로 개인 참가가 가능하고 최종 선발 시 오프라인 발표에 참석할 수 있나요?",
                activity=[l for l in lines if "발표 대상자로 선정" in l][:1],
                terms=dict(deadline=end.strftime("%Y-%m-%dT%H:%M"), attendance="unknown",
                           topics=["ai_agent", "web_development"], docs=["1인 참가 신청", "1차 서비스 기획서 PDF 제출"]))


def _campus_agent(text, lines):
    plain = re.sub(r"[\s|]+", "", text)
    dates = re.findall(r"참가신청(\d{2}\.\d{2}\.\d{2})~(\d{2}\.\d{2}\.\d{2})", plain)
    if len(dates) != 1 or not all(v in plain for v in (
            "국내대학(원)재학생·휴학생", "개인또는팀", "1차서류(기획서)", "모의투자", "에이전트설계서",
            "키움증권RESTAPI", "팀원전원대학(원)재학·휴학생", "본선진출시")):
        return
    if re.search("참가불가|참가제한|접수종료|신청마감|참가신청시계좌|유료|초대전용", plain):
        return
    start, end = [datetime.strptime(v, "%y.%m.%d").date() for v in dates[0]]
    if not 0 < (end-start).days <= 180:
        return
    return dict(proof="참가 신청 " + " ~ ".join(dates[0]), opens=start.isoformat(), until=end.isoformat(),
                condition="domestic_student", question="국내 대학 또는 대학원에 재학 중이거나 휴학 중인가요?",
                eligibility=[l for l in lines if "재학생" in l or "팀원 전원" in l][:3], activity=[],
                terms=dict(deadline="", topics=["ai_agent", "backend"],
                           docs=["개인 또는 팀 참가 신청", "1차 기획서 작성", "본선 진출 시 모의투자 계정 준비"]))


def _programming_race(text, lines):
    """Require the local registration time, solo team size and age, independently of race dates."""
    plain = " ".join(lines)
    times = re.findall(
        r"접수\s*마감\s*[:：]\s*(20\d\d)년\s*(\d{1,2})월\s*(\d{1,2})일"
        r"\s*(?:\([월화수목금토일]\))?\s*(\d{1,2}):(\d{2})\s*\(한국 시간\)", plain)
    if len(times) != 1 or plain.count("접수 마감") != 1:
        return
    if not all(re.search(pattern, plain, re.I) for pattern in (
            r"만\s*18세 이상", r"1\s*[~–-]\s*4명이 한 팀", r"AI 에이전트",
            "팀 등록", "GitHub", "저장소", "언어 선택", "Hackathon Raptors")):
        return
    if re.search(r"참가 불가|대학생만|거주자|국적|선발된|초대 전용|팀만|개인 불가|참가 제한|신청 종료|등록 마감|만\s*(?!18세)\d+세", plain):
        return
    end = datetime(*map(int, times[0]))
    return dict(proof=next(l for l in lines if "접수 마감" in l),
                eligibility=[l for l in lines if "18세 이상" in l or "명이 한 팀" in l],
                activity=[l for l in lines if l.startswith("개막 ")][:1],
                terms=dict(deadline=end.strftime("%Y-%m-%dT%H:%M"), adult_only="required",
                           topics=["ai_agent"], docs=["1~4인 팀 등록", "GitHub 저장소 연결", "트랙별 언어 선택"]))


def _development_track(text, lines):
    compact = re.sub(r"\s+", "", text)
    years = set(re.findall(r"GenRank\.com개발·영상공모전(20\d\d)", compact))
    terms = re.search(r"참가자격(.+?)제출물", compact)
    if len(years) != 1 or not terms or not all(fragment in terms[1] for fragment in (
            "만14세이상국내거주자", "개인또는2~4인팀", "트랙마다1작품", "운영사임직원과가족제외")):
        return
    if not all(fragment in compact for fragment in (
            "개발트랙", "배포한주소", "GitHub공개저장소의커밋주소", "작품이름과설명", "GenRank.comAPI")):
        return
    year = int(years.pop())

    def endpoint(label, year):
        matches = set(re.findall(label + r"(\d\d)\.(\d\d)\(([월화수목금토일])\)(\d\d):(\d\d)", compact))
        if len(matches) != 1:
            raise ValueError("접수 시각 미확인")
        mm, dd, weekday, hour, minute = matches.pop()
        stamp = datetime(year, int(mm), int(dd), int(hour), int(minute))
        if "월화수목금토일"[stamp.weekday()] != weekday:
            raise ValueError("요일 불일치")
        return stamp

    end = endpoint("접수마감", year)
    first = re.search(r"접수시작(\d\d)\.", compact)
    if not first:
        return
    start = endpoint("접수시작", year - (int(first[1]) > end.month))
    if not 0 < (end-start).days <= 120:
        return
    return dict(proof=f"접수 시작 {start:%Y.%m.%d %H:%M} · 접수 마감 {end:%Y.%m.%d %H:%M}",
                opens=start.date().isoformat(), startsAt=start.isoformat(timespec="minutes"),
                condition="domestic_developer", question="만 14세 이상 국내 거주자이며 운영사 임직원이나 그 가족이 아닌가요?",
                eligibility=["만 14세 이상 국내 거주자 · 개인 또는 2~4인", "운영사 임직원과 가족 제외"],
                restrictions=signature(terms[1]), activity=[],
                terms=dict(deadline=end.isoformat(timespec="minutes"), attendance="unknown",
                           topics=["web_development", "backend"],
                           docs=["참가 등록", "GenRank API를 활용한 서비스 배포", "공개 GitHub 커밋 주소와 작품 설명 제출"]))


READERS = {"speeddemon.dev": _programming_race, "daker.ai": _solo_prototype,
           "www.genrank.com": _development_track,
           "openapi.kiwoom.com": _campus_agent,
           "aifellowship.krafton.com": _fellowship, "silsokplus.com": _exhibition,
           "bdai.co.kr": _student_event}


def devpost_deadline(text):
    matches = re.findall(
        r"Deadline:\s*([A-Z][a-z]{2})\s+(\d{1,2}),\s*(20\d\d)\s*@\s*"
        r"(1[0-2]|0?[1-9]):([0-5]\d)\s*([ap]m)\s+(PST|PDT|EST|EDT|UTC|GMT)\b", text)
    if len(set(matches)) != 1 or len(matches) != len(re.findall(r"deadline:", text, re.I)):
        return
    month, day, year, hour, minute, period, zone = matches[0]
    mm = "Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split().index(month) + 1
    local = datetime(int(year), mm, int(day), int(hour) % 12 + 12 * (period == "pm"), int(minute))
    shift = dict(PST=17, PDT=16, EST=14, EDT=13, UTC=9, GMT=9)[zone]
    return (local + timedelta(hours=shift)).strftime("%Y-%m-%dT%H:%M")


def _central_offset(rules):
    for ha, ma, a, hb, mb, b in re.findall(
            r"(\d{1,2}):(\d\d) (AM|PM) CST / (\d{1,2}):(\d\d) (AM|PM) UTC", rules):
        start = int(ha) % 12 + 12 * (a == "PM")
        end = int(hb) % 12 + 12 * (b == "PM")
        if ma == mb and (end - start) % 24 == 6:
            return True
    return False


def _student_deadline(main, rules):
    """A build window only counts when a submission clause confirms the same time."""
    end = re.search(r"submitted through Devpost by (\d{1,2}):(\d{2}) (AM|PM) CST on ([A-Z][a-z]+) (\d{1,2}), (20\d\d)", rules)
    if not end:
        return
    hour, minute, period, month, day, year = end.groups()
    proof = f"{month} {day}, {year} at {hour}:{minute} {period} CST"
    if (not 1 <= int(hour) <= 12 or proof not in main or proof not in rules or not _central_offset(rules)
            or re.search(r"registration (?:ends|closes|deadline)|early deadline", main + rules, re.I)):
        return
    mm = "January February March April May June July August September October November December".split().index(month) + 1
    local = datetime(int(year), mm, int(day), int(hour) % 12 + 12 * (period == "PM"), int(minute))
    return (local + timedelta(hours=15)).strftime("%Y-%m-%dT%H:%M"), proof


def _pacific_submission(main, rules):
    """Cross-check one explicit submission clause. A build window alone is insufficient."""
    if (not re.search(r"open to students aged 13 and up, anywhere in the world", rules, re.I)
            or not re.search(r"Teams of 1 to \d+\b", rules)
            or re.search(r"\bregistration\b|deadline:|early deadline|by invitation|residency|only open to|"
                         r"high school students only|must attend|solo (?:entries )?not", main + rules, re.I)):
        return
    day = r"([A-Z][a-z]{2} \d{1,2}, 20\d\d)"
    time = r"((?:1[0-2]|0?[1-9]):[0-5]\d [AP]M PT)"
    deadlines = re.findall(day + r" \(" + time + r"\): Submissions due\b", main)
    periods = re.findall(r"Submissions are accepted " + day + " to " + day + " at " + time, rules)
    if (len(deadlines) != 1 or len(periods) != 1 or deadlines[0] != periods[0][1:]
            or main.lower().count("submissions due") != 1 or rules.lower().count("submissions are accepted") != 1):
        return

    def parse(value):
        month, number, year = value.replace(",", "").split()
        return date(int(year), "Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split().index(month)+1,
                    int(number))

    start, end, stamp = periods[0]
    if parse(start) <= parse(end):
        return parse(end), f"작품 제출 {end} {stamp} · 참가 등록 마감 별도 확인"


def _registration_day(main, rules, adult_students):
    """Keep the organizer's local calendar date. Do not infer midnight or a UTC offset."""
    if adult_students:
        matches = set(re.findall(r"Deadline:\s*([A-Z][a-z]{2}) (\d{1,2}), (20\d\d) @ "
                                 r"(?:1[0-2]|0?[1-9]):[0-5]\d[ap]m IST\b", main))
        if len(matches) != 1 or re.search(r"registration (?:period|open|ends|closes|deadline)", main, re.I):
            return
        month, day, year = matches.pop()
        long = "January February March April May June July August September October November December".split()
        mm = [name[:3] for name in long].index(month) + 1
        closing = f"{long[mm-1]} {int(day)}, {year}"
        if (f"submission window ending {closing}" not in rules or closing not in main
                or "Participants may enter individually" not in rules):
            return
        return date(int(year), mm, int(day)), "제출 마감 " + closing + " · IST 시간대 확인 필요"
    registrations = re.findall(r"Now to ([A-Z][a-z]{2}) (\d{1,2}): Registration open\b", main)
    kickoff = re.findall(r"Kickoff: ([A-Z][a-z]+) (\d{1,2}), (20\d\d), [0-9:]+ [AP]M ET\b", rules)
    if (len(registrations) != 1 or main.count(": Registration open") != 1 or len(kickoff) != 1
            or "Schedule (all times ET)" not in main
            or "Open to current students" not in rules or "undergraduate" not in rules
            or "worldwide" not in rules or not re.search(r"Teams of 1 to \d+ participants", rules)
            or "Submission deadline:" not in rules):
        return
    name, dd, yyyy = kickoff[0]
    if registrations[0] != (name[:3], dd):
        return
    mm = "January February March April May June July August September October November December".split().index(name)+1
    return date(int(yyyy), mm, int(dd)), f"참가 등록 {name} {dd}, {yyyy} ET · 작품 제출일과 별도"


def _devpost(text, lines):
    if text.count("[Devpost eligibility]") != 1:
        return
    main, _, rules = text.partition("[Devpost eligibility]")
    deadline = devpost_deadline(main)
    if not re.search(r"Online\s*\|?\s*Public", main) or "Join hackathon" not in main:
        return
    who = re.search(r"Who can participate\s*(.*?)\s*View full rules", main, re.S)
    if not who:
        return
    scope = " ".join(re.sub(r"[•*]", "", who[1]).split())
    normalized = " ".join(rules.split())
    adult = "Above legal age of majority in country of residence "
    worldwide = "All countries/territories, excluding standard exceptions"
    student_scope = "Students only Companies/professional organizations excluded from participation " + worldwide
    adult_students = scope == adult + student_scope
    student = adult_students or scope == "Ages 13+ only " + student_scope
    constraints = re.sub(r"(?:assuming|assumes) a team of \d+", "", text, flags=re.I)
    # A prize total for a full team does not establish a minimum team size.
    constraints = re.sub(r"\bup to \$[\d,]+ for a team of \d+\b", "", constraints, flags=re.I)
    if (re.search(r"Korea|대한민국|\bROK\b", (scope + " " + normalized).replace("North Korea", "")
                  .replace("Korea Democratic People's Republic of", ""), re.I)
            or (not student and re.search(r"students only", text, re.I))
            or re.search(r"invite.only|in.person attendance|teams? must (?:have|include|consist|be made)|"
                         r"(?<!one )teams? only|teams? of [2-9]|mandatory (?:team|training)|"
                         r"registration (?:ends|deadline|closes)|applications? (?:end|close)|"
                         r"residents? (?:of [^.]{1,40} )?only|must (?:reside|be a resident|be enrolled)", constraints, re.I)):
        return
    day = None
    if student and not deadline:
        day = _registration_day(main, normalized, adult_students)
    pacific = None
    if student and not adult_students and not deadline and not day:
        pacific = _pacific_submission(main, normalized)
        day = pacific
    if student and not day:
        if (not re.search(r"undergraduate|college students", rules, re.I)
                or not re.search(r"may compete individually|compete solo|teams of 1 to", rules, re.I)):
            return
    elif not student and ((scope != adult + worldwide and not scope.startswith(adult + "Specific countries/territories excluded"))
          or not re.search(r"Hackathon IS open to: [*• ]*Individuals who are at least the age of majority where they reside as of the time of entry [(\"“]", normalized)
          or "on an individual basis" not in normalized or "Hackathon IS NOT open to:" not in normalized):
        return
    if day:
        deadline, proof = "", day[1]
    elif deadline:
        proof = next(l[:140] for l in lines if "Deadline:" in l)
    elif student and "Deadline:" not in main and (window := _student_deadline(main, rules)):
        deadline, proof = window
    else:
        return
    main = main[:who.start()].rsplit("Sign up", 1)[-1] + main[who.end():]
    topics = []
    if re.search(r"\bAI\b(?! hackathons)|\bLLMs?\b|agentic|machine learning", main, re.I):
        topics.append("ai_agent")
    if re.search(r"\bweb (?:apps?|applications?|development)\b|full.stack", main, re.I):
        topics.append("web_development")
    from service.domains import enrich
    topics = enrich(dict(topics=topics), main)["topics"]
    if topics == ["other"]:
        return
    eligibility = dict(study_options="student,expected") if student else dict(adult_only="required")
    if adult_students:
        eligibility["adult_only"] = "required"
    scope_label = "성인 학생" if adult_students else "13세 이상 학생" if student else "성인"
    window = dict(condition="international_student", until=day[0].isoformat()) if day else {}
    if day and not adult_students:
        window["zone"] = "PT" if pacific else "ET"
    return dict(**window, proof=proof if day else proof + " → " + deadline + " KST",
                eligibility=["온라인 공개 · " + scope_label + " 개인 참가 가능",
                             "거주지 및 주최 기관 관계자 제외 규정 확인 필요"],
                restrictions=signature(normalized), activity=[],
                terms=dict(deadline=deadline, **eligibility, topics=topics,
                           docs=["Devpost 참가 등록", "공식 규정의 예외 조건 확인", "프로젝트 제출"]))


def inspect(row, original):
    text = row["source"]
    lines = [s.strip() for s in text.splitlines() if s.strip()]
    host = urlsplit(row["url"]).netloc
    closed = bool(BLOCK.search(text) or original["closed"])
    result = None
    reader = _devpost if devpost_host(host) else READERS.get(host)
    if devpost_host(host) and re.search(r"(?im)^\s*(?:submissions? (?:are )?closed|this hackathon has ended|winners announced)[.!]?\s*$", text):
        closed = True
    if (reader and not row.get("truncated") and not UNSAFE.search(text)
            and row["links"] == routes(row["url"])):
        try:
            result = reader(text, lines)
            if result and host == "daker.ai" and row.get("listing"):
                listed = re.search(r"접수:.*?~\s*(\d+)\.\s*(\d+)\s*\(.\)\s*(\d+:\d+)", row["listing"])
                end = datetime.fromisoformat(result["terms"]["deadline"])
                if not listed or (int(listed[1]), int(listed[2]), listed[3]) != (end.month, end.day, end.strftime("%H:%M")):
                    result = None
            if result and host == "speeddemon.dev":
                end = datetime.fromisoformat(result["terms"]["deadline"])
                if not urlsplit(row["url"]).path.startswith(f"/{end.year}/"):
                    result = None
                elif row.get("listing"):
                    match = re.search(r"접수:\s*(\d+)\.\s*(\d+)\s*\(.\).*?~\s*(\d+)\.\s*(\d+)\s*\(.\)\s*(\d+:\d+)", row["listing"])
                    if not match or (int(match[3]), int(match[4]), match[5]) != (end.month, end.day, end.strftime("%H:%M")):
                        result = None
                    else:
                        start = date(end.year - (int(match[1]) > end.month), int(match[1]), int(match[2]))
                        result["opens"] = start.isoformat()
        except (ValueError, StopIteration):
            result = None
    original.update(links=row["links"], listing=row["listing"], closed=closed)
    if host == "daker.ai" and re.search(r"초대받은 사용자만|초대 코드|비공개 해커톤", text):
        result = None
        original["inviteOnly"] = True
    if not result:
        fields = original["fields"]
        fields["rules"] = sorted(set(fields["rules"]) | {"other_unknown"})
        original["flags"] = ["공식 페이지의 자격·접수 조건 추가 확인 필요", *original["flags"]]
        if original.get("inviteOnly"):
            original["flags"] = ["초대 전용 · 초대 링크나 코드가 있어야 신청할 수 있어요."]
        original["version"] = signature([original["version"], closed, row["links"]])
        return original
    terms = result.pop("terms")
    domains.activity_topics(terms["topics"], row["title"] + "\n" + text)
    fields = dict(title=row["title"], org=row["org"], source=text, url=row["url"],
                  kind="non_kdt", rules=["no_training_restriction"], topic_suggestions=[], notices=[], **terms)
    original.update(result, fields=fields, flags=[], verified=True,
                    version=signature([result, terms, closed, row["links"]]))
    return original


def registration_date(card, now):
    """Read a calendar day from the KST board clock, including at scan rollover."""
    if card.get("zone") in ("ET", "PT"):
        # The Windows runtime has no tzdata. Use the earlier day boundary in
        # transition months to stop recommending before a possible closing day.
        hours = 14 if now.month in (12, 1, 2) else 13
        now = now - timedelta(hours=hours + (3 if card["zone"] == "PT" else 0))
    return now.date().isoformat()


def day_decision(card, profile, now, *, domestic_campus=False):
    """Recommend preparation during a dated window. Never manufacture a timed deadline."""
    day = registration_date(card, now)
    if day > card["until"]:
        return "SILENT", "접수 기간이 끝났어요."
    if day == card["until"]:
        return "DEFER", "오늘이 마감일이에요. 정확한 마감 시각은 원문에서 확인하세요."
    if day < card.get("opens", ""):
        return "SILENT", "접수 시작 전이에요."
    if not set(profile["goals"]).intersection(card["fields"]["topics"]):
        return "SILENT", "관심 분야가 달라요."
    if card["condition"] == "international_student":
        if profile.get("education") != "student" or profile.get("adult") != "yes":
            return "DEFER", "학적과 나이 조건을 원문에서 확인하세요."
        return "RECOMMEND", "재학생 개인 참가가 가능해요. " + card["proof"] + ". 정확한 마감 시각은 원문을 확인하세요."
    if card["condition"] == "domestic_student":
        if card.get("answer") == "no":
            return "SILENT", "국내 대학 재학·휴학 조건이 맞지 않아요."
        if (card.get("answer") != "yes" and not domestic_campus) or profile["education"] not in ("student", "leave"):
            return "DEFER", card["question"]
        return "RECOMMEND", "국내 대학 재학·휴학 조건을 확인했어요. 개인 신청 가능하며 마감 시각은 원문에서 확인하세요."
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
