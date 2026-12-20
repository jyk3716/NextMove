"""Read one explicitly linked organizer notice, without following site navigation."""
import re
from urllib.parse import urlsplit
from urllib.robotparser import RobotFileParser

from service import sources

ROLE = re.compile(r"(?:공식|안내|소개|상세|모집|공고|대회|행사|공모전|해커톤|주최측?)"
                  r"(?:안내|공식|상세)?(?:홈페이지|페이지|사이트|누리집|웹사이트)|"
                  r"홈페이지바로가기|모집요강|공고원문|official(?:site|website|page)", re.I)
# A public university bulletin uses a recipient-tracking relay for all three buttons.
# Resolve only its homepage role for the reviewed edition. Never request the relay.
SUMMARY = "https://devcontest-digitalsolveup.kr/index.php/summary?c=1"
RELAY = "2026ai디지털기반사회문제해결챌린지"
EXCLUDED = re.compile(r"(?:^|\.)(?:ozmailer\.com|forms\.gle|google\.com|bit\.ly|naver\.me|"
                      r"me2\.do|tinyurl\.com|t\.co|kakao\.com|youtube\.com|instagram\.com)$")


def compact(value):
    return re.sub(r"[\W_]", "", value.casefold())


def subject(title):
    name = re.sub(r"^(?:\[(?:홍보|모집|참여안내|공지|안내|외부|공모전|대회)\]\s*)+", "", title)
    return compact(re.sub(r"\s*참가자\s*모집(?:\s*[🎉!])?(?:\s*\|.*)?$", "", name))


def candidate(page, text, title, origin):
    """Require an article-local label, not a bare URL, footer or application button."""
    choices = set()
    for href, label, context in page.anchor_context:
        if not label or context not in text or not ROLE.search(compact(context)):
            continue
        if re.search(r"신청하기|접수하기|신청폼|로그인|다운로드|신청바로가기", compact(label)):
            continue
        if (subject(title) == RELAY and "공모전홈페이지" in compact(context)
                and re.fullmatch(r"https://www\.ozmailer\.com/oele/ut\.php\?U=[A-Za-z0-9_]+", href)):
            choices.add(SUMMARY)
            continue
        if href == SUMMARY:
            choices.add(href)
            continue
        # Only plain public HTTPS article paths. Never forward tracking or sign-in parameters.
        if len(href) > 1500 or not re.fullmatch(
                r"https://(?:[a-zA-Z0-9-]{1,63}\.)+[a-zA-Z]{2,63}(?:/[-a-zA-Z0-9._~/]*)?", href):
            continue
        p = urlsplit(href)
        if (p.hostname == urlsplit(origin).hostname or EXCLUDED.search(p.hostname)
                or p.hostname.endswith((".internal", ".local", ".localhost", ".home.arpa"))
                or re.search(r"(?:^|/)(?:\.{1,2}|login|logout|register|apply|redirect|unsubscribe|download|admin)(?:/|$)"
                             r"|\.(?:zip|pdf|hwp|exe|docx?|xlsx?)$", p.path, re.I)):
            continue
        choices.add(href)
    return choices.pop() if len(choices) == 1 else ""


def read(row, fetch, pause):
    """Check the publisher's policy and match the exact event and edition before use."""
    url = row["organizerUrl"]
    robots = RobotFileParser()
    robots.parse(fetch("https://" + urlsplit(url).netloc + "/robots.txt").splitlines())
    delay = max(1, robots.crawl_delay(sources.BOT) or 0)
    if not robots.can_fetch(sources.BOT, url) or delay > 15:
        raise ValueError("수집 제한")
    pause(delay)
    page = sources.Page(fetch(url))
    key = subject(row["title"])
    header = [page.headings.get(k, "") for k in ("title", "h1")] + [page.text[:280]]
    if len(key) < 6 or not any(key in compact(h) for h in header):
        raise ValueError("다른 공고")
    body = page.text
    if (len(body) < 35 or not re.search(r"신청|접수|참가|모집|자격|참여|registration|apply", body, re.I)
            or re.search(r"coming soon|오픈을 준비|사이트 준비 중", body[:300], re.I)
            or re.search(r"Access Denied|Just a moment|로그인이 필요합니다|접근 권한이 없|페이지를 찾을 수 없", body, re.I)):
        raise ValueError("정적 본문 없음")
    school = row["source"]
    combined = (school + "\n[주최 측 공식 안내]\n" + body).strip()
    if len(combined) > 20000:
        raise ValueError("크기 초과")
    row.update(official=True, organizerRead=True, source=combined)
