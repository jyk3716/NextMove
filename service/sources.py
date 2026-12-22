"""Read-only public sources. No credentials, form posts, arbitrary downloads or JS."""
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timezone
from email.utils import parsedate_to_datetime
from html.parser import HTMLParser
import http.client
import re
import socket
import ssl
from service import public_media
from threading import Lock
from time import monotonic, sleep
from urllib.parse import parse_qs, urljoin, urlsplit
from urllib.robotparser import RobotFileParser

SITES = {
    "af": ("AIFactory", "https://aifactory.space/ko/competition"),
    "dku": ("단국대 SW중심대학사업단", "https://cms.dankook.ac.kr/web/swcup/-2024-"),
    "dkuNotice": ("단국대 일반공지", "https://www.dankook.ac.kr/web/kor/-390"),
    "khu": ("경희대 SW중심대학사업단", "https://swedu.khu.ac.kr/bbs/board.php?bo_table=07_01"),
    "dev": ("Dev Event", "https://raw.githubusercontent.com/brave-people/Dev-Event/master/README.md"),
    "daegu": ("대구대 SW중심대학", "https://aisw.daegu.ac.kr/article/notice25/list?category_cd=&pageIndex=1&searchCondition=&searchKeyword="),
    "koreatech": ("한국기술교육대 컴퓨터공학부", "https://www.koreatech.ac.kr/board.es?bid=0105&mid=b10601000000"),
}
LEGACY_SITES = ("af", "dku", "khu", "dev")
FIRST_SIX = ("af", "dku", "khu", "dev", "daegu", "koreatech")
DANKOOK = ("dku", "dkuNotice")
# The university-wide board also carries maintenance and survey notices. Read only opportunity titles.
OPPORTUNITY = re.compile(r"모집|공모|(?<!학술)대회|해커톤|경진|캠프|인턴|현장실습|서포터즈|교육생|수강생|멘토링|특강|채용|챌린지|프로그램")
BOT = "NextMoveOpportunity/0.6"
LIMIT = 2_500_000
BLOCKS = set("br p div section article tr li h1 h2 h3 h4 h5 hr dt dd dl ul ol".split())
SKIP = set("script style noscript svg nav footer iframe template".split())


def clean(value):
    return re.sub(r"\s+", " ", value).strip()


class Page(HTMLParser):
    def __init__(self, html, *, separate_inline=False):
        super().__init__(convert_charrefs=True)
        self.separate_inline = separate_inline
        self.links, self.parts, self.headings = [], [], {}
        self.anchor_context, self.block_start = [], 0
        self.message_links = []
        self.pinned, self.in_notice = set(), False
        self.skipping = self.href = self.heading = None
        self.feed(html)
        self.close()
        self.lines = [clean(x) for x in "".join(self.parts).splitlines() if clean(x)]
        self.text = "\n".join(self.lines)

    def handle_starttag(self, tag, attrs):
        if self.skipping:
            return
        if tag in SKIP:
            self.skipping = tag
            return
        if tag == "tr":
            self.in_notice = "tr-notice" in (dict(attrs).get("class") or "").split()
        if tag == "a":
            attributes = dict(attrs)
            self.href, self.link_text = attributes.get("href") or "", []
            self.message_id = ""
            if self.href.startswith(("#", "javascript:")) or not self.href:
                # Only a numeric identifier is used. Never evaluate a page's event handlers.
                handler = attributes.get("onclick") or self.href
                match = re.search(r"""(?:bbsMessageId=|(?:viewMessage|view_message|viewBbsMessage)\(\s*['"]?)([0-9]{1,10})(?!\d)""",
                                  handler, re.I)
                self.message_id = (attributes.get("data-bbs-message-id") or attributes.get("data-message-id")
                                   or (match[1] if match else ""))
        if tag in ("h1", "h2", "title"):
            self.heading, self.heading_text = tag, []
        if tag in BLOCKS:
            self.parts.append("\n")
            self.block_start = len(self.parts)
        if tag in ("td", "th") or (self.separate_inline and tag in ("span", "time", "b")):
            self.parts.append(" ")

    def handle_data(self, data):
        if self.skipping:
            return
        if self.href is not None:
            self.link_text.append(data)
        if self.heading:
            self.heading_text.append(data)
        if self.heading != "title":
            self.parts.append(re.sub(r"[\r\n]+", " ", data))

    def handle_endtag(self, tag):
        if self.skipping:
            if self.skipping == tag:
                self.skipping = None
            return
        if tag == "tr":
            self.in_notice = False
        if tag == "a" and self.href is not None:
            label = clean(" ".join(self.link_text))
            if self.href:
                self.links.append((self.href, label))
                if self.href.startswith("https://"):
                    context = clean("".join(self.parts[max(self.block_start, len(self.parts)-24):]))[-160:]
                    self.anchor_context.append((self.href, label, context or label))
                if self.in_notice:
                    self.pinned.add(self.href)
            if re.fullmatch(r"[0-9]{1,10}", self.message_id):
                self.message_links.append(("?_dku_bbs_web_BbsPortlet_bbsMessageId=" + self.message_id, label))
            self.href = None
        if tag == self.heading:
            value = clean(" ".join(self.heading_text))
            if value:
                self.headings.setdefault(tag, value)
            self.heading = None
        if tag in BLOCKS:
            self.parts.append("\n")
            self.block_start = len(self.parts)


def detail_url(site, href):
    """Build fixed routes from public identifiers. Never fetch a scraped URL directly."""
    base = SITES[site][1]
    parsed = urlsplit(urljoin(base, href))
    if parsed.scheme != "https" or parsed.netloc != urlsplit(base).netloc:
        return None
    q = parse_qs(parsed.query)
    if site == "af":
        m = re.fullmatch(r"/(?:ko/)?competitions/([0-9]{1,9})/?", parsed.path)
        if m:
            return "https://aifactory.space/ko/competitions/" + m[1]
    if site in DANKOOK and parsed.path == urlsplit(base).path:
        msg = q.get("_dku_bbs_web_BbsPortlet_bbsMessageId", [""])[0]
        if re.fullmatch("[0-9]{1,10}", msg):
            return (base + "?_dku_bbs_web_BbsPortlet_action=view_message"
                    "&_dku_bbs_web_BbsPortlet_bbsMessageId=" + msg
                    + "&p_p_id=dku_bbs_web_BbsPortlet&p_p_lifecycle=0")
    if site == "khu" and parsed.path == "/bbs/board.php" and q.get("bo_table") == ["07_01"]:
        msg = q.get("wr_id", [""])[0]
        if re.fullmatch("[0-9]{1,10}", msg):
            return base + "&wr_id=" + msg
    if site == "daegu" and re.fullmatch(r"/article/notice25/detail/[0-9]{1,10}", parsed.path):
        return "https://aisw.daegu.ac.kr" + parsed.path
    if (site == "koreatech" and parsed.path == "/board.es" and q.get("act") == ["view"]
            and q.get("bid") == ["0105"] and q.get("mid") == ["b10601000000"]
            and len(q.get("list_no", [])) == 1 and re.fullmatch("[0-9]{1,10}", q["list_no"][0])):
        return "https://www.koreatech.ac.kr/board.es?act=view&bid=0105&list_no=" + q["list_no"][0] + "&mid=b10601000000"
    return None


def listing(site, html, *, balance=True):
    found, pinned = {}, set()
    page = Page(html)
    for href, title in page.links + (page.message_links if site in DANKOOK else []):
        try:
            link = detail_url(site, href)
        except ValueError:
            continue
        if site == "dkuNotice" and not OPPORTUNITY.search(title):
            continue
        if link and title and (link not in found or len(found[link]) < len(title)):
            found[link] = title
        if link and href in page.pinned:
            pinned.add(link)
    if balance and site == "koreatech" and pinned:
        # Four regular posts and one pinned notice per batch of five new URLs.
        regular = [url for url in found if url not in pinned]
        notices = [url for url in found if url in pinned]
        order = []
        for i in range(max((len(regular)+3)//4, len(notices))):
            order.extend(regular[4*i:4*i+4])
            order.extend(notices[i:i+1])
        return {url: found[url] for url in order}
    return found


def campus_title(lines, fallback):
    for index, line in enumerate(lines[:-1]):
        if line == "게시판 상세 내용을 볼 수 있는 페이지":
            return lines[index+1][:100]
    return fallback


def detail(site, link, title, html):
    page = Page(html)
    if site == "af":
        title = page.headings.get("h1") or page.headings.get("title", "").split(" | ")[0] or title
    if site == "khu":
        title = page.headings.get("title", title).split(" > ")[0]
    lines = page.lines
    idx = -1
    if site in ("daegu", "koreatech"):
        idx = next((i for i, s in enumerate(lines) if re.search(r"조회수\s*[:：]?\s*[\d,]+", s)), -1)
        if idx < 0:
            raise ValueError("본문 확인 실패")
        if site == "koreatech":
            title = page.headings.get("title", title).split(" | ")[0]
        else:
            title = re.sub(r"\s*\d{4}-\d\d-\d\d$", "", title)
        lines = lines[idx+1:]
        # The Daegu template lists downloads before the article, unlike the footer.
        # Skip filenames only. A sentence about attachment requirements is evidence.
        attachment = re.compile(r"첨부파일.{1,240}\.(?:hwpx?|pdf|docx?|xlsx?|zip|pptx?)", re.I)
        if site == "daegu":
            while lines and attachment.fullmatch(lines[0]):
                lines = lines[1:]
        stop = next((i for i, s in enumerate(lines) if re.match(r"^(?:이전글|다음글|첨부파일$|목록$)", s)
                     or attachment.fullmatch(s) or (site == "koreatech" and s.startswith("첨부파일"))), len(lines))
        lines = lines[:stop]
    if site in DANKOOK:
        title = campus_title(lines, title)
        idx = next((i for i, s in enumerate(lines) if "조회수" in s), -1)
        if site == "dkuNotice" and idx < 0:
            raise ValueError("본문 확인 실패")
        lines = lines[idx+1:]
        if site == "dkuNotice":
            while lines and (lines[0].endswith("파일첨부") or re.fullmatch(
                    r".{1,240}\.(?:hwpx?|pdf|docx?|xlsx?|zip|pptx?|jpe?g|png)", lines[0], re.I)):
                lines = lines[1:]
            stop = next((i for i, s in enumerate(lines)
                         if re.match(r"(?:arrow_\w+ )?(?:이전글|다음글)", s) or s in ("콘텐츠 실명제", "공통 퀵링크")), len(lines))
            lines = lines[:stop - 1] if stop and lines[stop - 1] == "목록" else lines[:stop]
    if site == "khu":
        idx = next((i for i, s in enumerate(lines) if s in ("본문", "페이지 정보")), -1)
        lines = lines[idx+1:]
    end = next((i for i, s in enumerate(lines)
                if s in ("댓글", "댓글목록", "이전글", "다음글", "단위 사이트 푸터")), len(lines))
    text = "\n".join(lines[:end])
    organizer_url = ""
    if idx >= 0 and title:
        from service import organizer
        organizer_url = organizer.candidate(page, text, title, link)
    if not organizer_url and site == "dku" and len(text) < 35 and "[안내 페이지 바로가기]" in text:
        raise ValueError("별도 안내")
    if not title or (len(text) < 35 and not organizer_url) or re.search(
            r"접근 권한이 없|존재하지 않는 게시|잘못된 접근|Just a moment|페이지를 찾을 수 없", text):
        raise ValueError("본문 확인 실패")
    if site == "af" and "참가 접수" not in text and "참가 자격" not in text:
        if not ("접수 마감" in lines and "조기 마감되었습니다" in text):
            raise ValueError("대회 정보 없음")
    row = dict(site=site, url=link, title=title[:100], org=SITES[site][0],
               source=text[:20000], truncated=len(text) > 20000, official=True)
    if organizer_url:
        row.update(organizerUrl=organizer_url, official=len(text) >= 35)
    if site in ("daegu", "khu", "koreatech") + DANKOOK:
        forms = {url for url, label in page.links
                 if re.search("신청|접수|등록|구글폼", label) and FORM.fullmatch(url)}
        if len(forms) == 1:
            row["applicationUrl"] = forms.pop()
    return row


FORM = re.compile(r"https://docs\.google\.com/forms/d/e/[A-Za-z0-9_-]{28,100}/viewform")


def application_proofs(rows, fetch, pause):
    """Read only public application instructions, never answers, sign-in or submission URLs."""
    candidates = [r for r in rows if FORM.fullmatch(r.get("applicationUrl", "")) and
                  not re.search(r"(?:접수|신청|사전등록|모집)\s*(?:기간|마감|기한)?\s*[:：(]?\s*[~∼～\d]", r["source"])]
    if not candidates:
        return
    robots = RobotFileParser()
    try:
        robots.parse(fetch("https://docs.google.com/robots.txt").splitlines())
    except (OSError, ValueError, http.client.HTTPException):
        return
    delay = max(1, robots.crawl_delay(BOT) or 0)
    if delay > 15:
        return
    for row in candidates[:3]:
        url = row["applicationUrl"]
        if not robots.can_fetch(BOT, url):
            continue
        try:
            pause(delay)
            page = Page(fetch(url))
        except (OSError, ValueError, http.client.HTTPException):
            continue
        title = re.sub(r"^\s*\[[^\]]+\]\s*|\s*개최\s*$", "", row["title"])
        compact = lambda v: re.sub(r"[\W_]", "", v.casefold())
        header = page.headings.get("title", "") + "\n" + page.text[:600]
        if len(compact(title)) < 6 or compact(title) not in compact(header):
            continue
        lines = [l for l in page.lines[:25] if len(l) < 160 and
                 re.match(r"^[•※\s-]*(?:참가\s*)?(?:신청|접수|모집|지원)\s*(?:기간|마감|기한)", l)
                 and re.search(r"\d+[월./-]\s*\d+", l) and not re.search(r"@|https?://|연락처|전화번호", l)]
        if len(lines) == 1:
            row["applicationProof"] = lines[0]


def developer_events(markdown, today, *, include_past=False):
    """Only the monthly event section. A listed event never confirms eligibility."""
    year = None
    for section in re.split(r"(?m)^## ", markdown):
        m = re.match(r"\x60(\d{2})년\s*(\d{1,2})월\x60", section)
        if not m:
            continue
        year, month = 2000 + int(m[1]), int(m[2])
        if not 1 <= month <= 12 or (not include_past and (year, month) < (today.year, today.month)):
            continue
        for chunk in re.split(r"(?m)^- __\[", section)[1:]:
            head, _, body = chunk.partition("\n")
            title, sep, link = head.rpartition("](")
            link = link.split(")__")[0]
            if not sep or not title or not re.fullmatch(r"https://[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}(?:/[^\s\\]*)?", link):
                continue
            fields = dict(re.findall(r"(?m)^\s*-\s*(분류|주최|접수|일시):\s*([^\n]+)", body))
            if not fields.get("주최"):
                continue
            when = fields.get("접수", fields.get("일시", ""))
            parts = re.findall(r"(\d{1,2})\.\s*(\d{1,2})\s*\([월화수목금토일]\)", when)
            if parts:
                try:
                    mm, day = map(int, parts[-1])
                    if not include_past and mm == month and date(year, mm, day) < today:
                        continue
                except ValueError:
                    continue
            text = "\n".join(k + ": " + v.replace("\x60", "") for k, v in fields.items())
            yield dict(site="dev", title=title[:100], url=link[:1500], listingMonth=f"{year}-{month:02d}",
                       org=fields["주최"][:72], source=text[:1600], official=False)


def previous_months(content, today, previous):
    """Recover headers for already stored entries without adding past leads to the fetch queue."""
    wanted = {c["url"]: c for c in previous if c["site"] == "dev" and not c.get("listingMonth")
              and not c.get("manual") and not c.get("archived") and c.get("fields")}
    if not wanted:
        return {}
    matches = {}
    for row in developer_events(content, today, include_past=True):
        card = wanted.get(row["url"])
        if not card or row["title"] != card["title"]:
            continue
        listing = card.get("listing") if card["official"] else card["fields"]["source"]
        if listing == row["source"] and "접수:" in listing:
            months = matches.setdefault(row["url"], [])
            if row["listingMonth"] not in months:
                months.append(row["listingMonth"])
    return matches


_cooldowns = {}
_guard = Lock()


class Limited(ValueError):
    def __init__(self, seconds):
        super().__init__("HTTP 429")
        self.seconds = seconds


class PolicyRedirect(ValueError):
    def __init__(self, status, category):
        super().__init__("수집 제한")
        self.status, self.category = status, category


def retry_delay(value):
    value = (value or "").strip()
    if re.fullmatch("[0-9]{1,10}", value):
        return max(60, int(value))
    try:
        seconds = (parsedate_to_datetime(value) - datetime.now(timezone.utc)).total_seconds()
        return max(60, int(seconds) + 1)
    except (TypeError, ValueError, OverflowError):
        return 3600


def HTTPSConnection(host, timeout):
    """Use the same checked IP for DNS validation and TLS, including capture runs."""
    from service.url_input import PublicHTTPS
    return PublicHTTPS(host, timeout=timeout)


def download(url, *, redirects=2):
    addr = urlsplit(url)
    with _guard:
        remaining = _cooldowns.get(addr.hostname, 0) - monotonic()
        if remaining > 0:
            raise Limited(int(remaining) + 1)
        _cooldowns.pop(addr.hostname, None)
    conn = HTTPSConnection(addr.hostname, timeout=7)
    try:
        path = addr.path + ("?" + addr.query if addr.query else "")
        conn.request("GET", path, headers={"User-Agent": BOT, "Accept-Encoding": "identity"})
        res = conn.getresponse()
        if res.status == 429:
            delay = retry_delay(res.getheader("Retry-After"))
            with _guard:
                _cooldowns[addr.hostname] = max(_cooldowns.get(addr.hostname, 0), monotonic() + delay)
            raise Limited(delay)
        if addr.path == "/robots.txt" and res.status in (301, 302, 303, 307, 308):
            target = urljoin(url, res.getheader("Location") or "")
            dest = urlsplit(target)
            if target == url or not redirects:
                raise PolicyRedirect(res.status, "loop")
            if dest.scheme != "https" or dest.netloc != addr.netloc:
                raise PolicyRedirect(res.status, "origin")
            if dest.path != "/robots.txt":
                raise PolicyRedirect(res.status, "other_path")
            if dest.fragment or not re.fullmatch(r"[A-Za-z0-9_=&.-]{0,100}", dest.query):
                raise PolicyRedirect(res.status, "parameters")
            conn.close()
            return download(target, redirects=redirects-1)
        if res.status == 404 and addr.path == "/robots.txt":
            return ""
        if res.status != 200:
            raise ValueError(f"HTTP {res.status}")
        if res.headers.get_content_type() not in ("text/html", "text/plain", "application/xhtml+xml"):
            raise ValueError("지원하지 않는 형식")
        raw = res.read(LIMIT + 1)
        if len(raw) > LIMIT:
            raise ValueError("크기 초과")
        if addr.path == "/robots.txt" and re.search(br"<(?:html|!doctype|body)\b", raw[:2048], re.I):
            raise ValueError("수집 제한")
        try:
            return raw.decode("utf-8-sig")
        except UnicodeDecodeError:
            return raw.decode("cp949")
    finally:
        conn.close()


def problem(exc, stage, url):
    """Keep enough context to diagnose failures without logging URLs or response bodies."""
    info = dict(stage=stage, host=urlsplit(url).hostname, kind="content")
    if isinstance(exc, PolicyRedirect):
        info.update(kind="policy", code=exc.status, redirect=exc.category)
    elif isinstance(exc, Limited):
        info.update(kind="http", code=429, retrySeconds=exc.seconds)
    elif isinstance(exc, socket.gaierror):
        info.update(kind="dns", code=exc.errno)
    elif isinstance(exc, ssl.SSLError):
        info.update(kind="tls")
    elif isinstance(exc, TimeoutError):
        info.update(kind="timeout")
    elif isinstance(exc, OSError):
        info.update(kind="network", code=exc.errno)
    elif re.fullmatch(r"HTTP [1-5]\d\d", str(exc)):
        info.update(kind="http", code=int(str(exc)[5:]))
    elif isinstance(exc, http.client.HTTPException):
        info.update(kind="http")
    elif str(exc) in ("수집 제한", "수집 간격 초과"):
        info.update(kind="policy")
    elif str(exc) == "별도 안내":
        info.update(kind="external")
    elif str(exc) == "정적 본문 없음":
        info.update(kind="no_text")
    elif str(exc) in ("ocr unavailable", "poster budget", "browser unavailable"):
        info.update(kind={"ocr unavailable":"ocr", "poster budget":"limit", "browser unavailable":"renderer"}[str(exc)])
    return info


class UnreadablePoster(ValueError):
    """An approved image is available for local review, but OCR has failed."""


def collect_site(site, today, previous, fetch=download, pause=sleep, *, extra=None, balance=True):
    label, base = SITES[site]
    report = dict(site=site, label=label, found=0, read=0, failures=0, status="ok")
    records = []
    stage = "robots"
    issues = []
    try:
        robots = RobotFileParser()
        robots.parse(fetch(urljoin(base, "/robots.txt")).splitlines())
        delay = max(1, robots.crawl_delay(BOT) or 0)
        if delay > 15 or not robots.can_fetch(BOT, base):
            raise ValueError("수집 제한")
        stage = "listing"
        content = fetch(base)
        if site == "dev":
            from service import linked
            records = list(developer_events(content, today))[:100]
            repairs = previous_months(content, today, previous)
            if repairs:
                report["monthRepairs"] = repairs
                for row in records:
                    if len(repairs.get(row["url"], [])) > 1:
                        row.pop("listingMonth", None)
                        row["ambiguousMonth"] = True
            report.update(found=len(records), read=len(records))
            if records or previous:
                records, stats = linked.enrich(records, previous, fetch, pause, issues=issues, extra=extra)
                report.update(stats, failures=stats["detail_errors"])
        else:
            indexed = listing(site, content, balance=balance)
            report["found"] = len(indexed)
            watched = sorted((x for x in previous if x["site"] == site and not x.get("archived")),
                             key=lambda x: x.get("checked", ""))
            visited = {x["url"] for x in watched}
            links = [link for link in indexed if link not in visited][:5]
            for row in watched:
                link = row["url"]
                if detail_url(site, link) == link and link not in links:
                    links.append(link)
                    indexed.setdefault(link, row["title"])
            links.extend(link for link in indexed if link not in links)
            start = monotonic()
            posters = 0
            organizers = 0
            for link in links[:10]:
                if monotonic() - start > 55:
                    issues.append(problem(TimeoutError(), "detail", link))
                    report["failures"] += 1
                    break
                if not robots.can_fetch(BOT, link):
                    issues.append(problem(ValueError("수집 제한"), "detail", link))
                    report["failures"] += 1
                    continue
                pause(delay)
                try:
                    html = fetch(link)
                    images = public_media.Posters(link, html).urls if extra and site in ("dku", "khu", "daegu") else []
                    try:
                        row = detail(site, link, indexed[link], html)
                    except ValueError as exc:
                        if not images or str(exc) not in ("본문 확인 실패", "별도 안내"):
                            raise
                        row = dict(site=site, title=indexed[link][:100], url=link, source="",
                                   official=False, org=label)
                    if row.get("organizerUrl") and organizers < 3:
                        from service import organizer
                        organizers += 1
                        try:
                            organizer.read(row, fetch, pause)
                            report["organizers"] = report.get("organizers", 0) + 1
                            if images:
                                row["originalPoster"] = images[0]
                        except (OSError, ValueError, http.client.HTTPException) as exc:
                            issues.append(problem(exc, "organizer", row["organizerUrl"]))
                            report["failures"] += 1
                    if not row.get("organizerRead") and images and (len(row["source"]) < 400 or not re.search(
                            r"(?:접수|모집|신청|지원)\s*(?:기한|마감|기간)", row["source"])):
                        image = images[0]
                        try:
                            if not robots.can_fetch(BOT, image):
                                raise ValueError("수집 제한")
                            if posters >= 4:
                                raise ValueError("poster budget")
                            posters += 1
                            pause(delay)
                            text = extra("poster", image).replace("\r\n", "\n").strip()
                            if len(text) < 24:
                                raise ValueError("ocr unavailable")
                            row.update(poster=image, ocr=text)
                            report["posters"] = report.get("posters", 0) + 1
                        except (OSError, ValueError, http.client.HTTPException) as exc:
                            issues.append(problem(exc, "poster", image))
                            report["failures"] += 1
                            if isinstance(exc, UnreadablePoster):
                                row.update(poster=image, ocr="")
                                records.append(row)
                                continue
                            if any(c["url"] == link and c.get("poster") for c in watched):
                                continue
                            if not row["source"]:
                                continue
                    records.append(row)
                except (OSError, ValueError, http.client.HTTPException) as exc:
                    issues.append(problem(exc, "detail", link))
                    report["failures"] += 1
            report["read"] = len(records)
        if not records:
            report["status"] = "error" if report["failures"] else "empty"
        elif report["failures"]:
            report["status"] = "partial"
    except (OSError, ValueError, http.client.HTTPException) as exc:
        report["status"] = "error"
        report["error"] = type(exc).__name__
        issues.append(problem(exc, stage, base))
    if issues:
        report["issues"] = issues
    return records, report


def collect(sites, now, previous, *, fetch=download, pause=sleep, extra=None, balance=True):
    if fetch is download and extra is None:
        extra = public_media.extra
    with ThreadPoolExecutor(max_workers=4) as pool:
        results = list(pool.map(lambda key: collect_site(key, now.date(), previous, fetch, pause, extra=extra, balance=balance), sites))
    rows = [x for batch, _ in results for x in batch]
    application_proofs(rows, fetch, pause)
    return rows, [info for _, info in results]
