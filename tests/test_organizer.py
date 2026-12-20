"""Campus articles, organizer confirmation and board-only event labels."""
from datetime import datetime
import socket
import unittest
from unittest.mock import patch

from service import board, briefing, organizer, scout, sources, timing

NOW = datetime(2026, 12, 20, 13, tzinfo=board.KST)
DKU = sources.SITES["dku"][1]
POSTER = "/documents/portlet_file_entry/100148/banner.jpg/11111111-1111-1111-1111-111111111111?imagePreview=1"
TITLE = "[홍보] 가상 AI 에이전트 해커톤 2026"
URL = "https://events.example.org/ai-2026"
ANCHOR = f'<a href="{URL}"><span>[안내 페이지 바로가기]</span></a>'
PAGE = """<title>가상 AI 에이전트 해커톤 2026 | 일정</title>
<h2>참가자 모집</h2><p>9월 21일(월) ~ 9월 28일(월) 17시까지</p>
<li>포트폴리오 제출</li><h2>본선</h2><p>2026년 11월 11일(수)</p>
<p>만 18세 이상 또는 다음 해 3월 이내 졸업 예정이라면 누구나 지원 가능합니다.</p>"""


def collect(title=TITLE, anchor=ANCHOR, page=PAGE, policy="", body=""):
    calls = []

    def fetch(url):
        calls.append(url)
        if url.endswith("/robots.txt"):
            return "" if "dankook.ac.kr" in url else policy
        if url == DKU:
            return f'<a href="?_dku_bbs_web_BbsPortlet_bbsMessageId=12">{title}</a>'
        if url.startswith(DKU + "?"):
            return f'<p>조회수 14</p><img src="{POSTER}"><p>{anchor}</p>{body}<p>댓글</p>'
        if url not in (URL, organizer.SUMMARY):
            raise AssertionError(url)
        if isinstance(page, Exception):
            raise page
        return page

    def extra(kind, url):
        calls.append(kind)
        return "포스터로만 확인한 신청 마감: 2027년 12월 11일 17시"

    rows, report = sources.collect_site("dku", NOW.date(), [], fetch, lambda _: None, extra=extra)
    return rows, report, calls


def ingest(rows, state=None):
    if state is None:
        state = board.starter("mine", NOW)
        state.update(radar=scout.initial(), now=NOW.isoformat())
    scout.ingest(state, rows, [], NOW)
    briefing.present(state)
    return state, next(iter(state["radar"]["cards"].values()))


class OrganizerTests(unittest.TestCase):
    def test_official_text_precedes_poster(self):
        rows, report, calls = collect()
        self.assertNotIn("poster", calls)
        self.assertEqual(report["organizers"], 1)
        state, c = ingest(rows)
        self.assertTrue(c["url"].startswith(DKU))
        self.assertEqual(c["organizerUrl"], URL)
        self.assertTrue(c["originalPoster"].endswith(POSTER))
        self.assertEqual(c["fields"]["deadline"], "2026-09-28T17:00")
        self.assertIn("17시까지", c["proof"])
        b = c["brief"]
        self.assertTrue(b["ended"])
        self.assertIn("졸업", b["quotes"][0])
        self.assertIn(dict(kind="제출", label="포트폴리오"), b["tasks"])
        self.assertFalse(state["items"] or state["radar"]["alerts"])

    def test_relay_is_never_contacted_and_later_milestones_are_separate(self):
        title = "2026 AI·디지털 기반 사회문제 해결 챌린지"
        anchor = '공모전 홈페이지 바로가기 : [<a href="https://www.ozmailer.com/oele/ut.php?U=sample">여기</a>]'
        page = f"""<title>공모전 주요 내용 — {title}</title><h3>참가 대상</h3><p>개인 또는 팀</p>
        <p>팀 구성 시 4인 이하</p><h3>접수방법</h3><p>2026년 8월 21일 ~ 9월 30일 / 공모전 홈페이지 접수</p>
        <h3>제출서류</h3><p>9월 30일(수)까지 : 참가신청서</p><p>11월 3일 : 상세기획서</p>
        <p>참가신청</p><p>{title}</p>"""
        rows, report, calls = collect("[홍보] " + title, anchor, page)
        self.assertIn(organizer.SUMMARY, calls)
        self.assertFalse(any("ozmailer" in u for u in calls))
        _, c = ingest(rows)
        b = c["brief"]
        self.assertTrue(b["ended"])
        self.assertEqual(b["deadline"], "2026-09-30")
        self.assertEqual([t["label"] for t in b["tasks"] if t["kind"] == "제출"], ["참가신청서"])
        self.assertIn("4인", " ".join(b["quotes"]))
        self.assertFalse(collect(TITLE, anchor, page)[0][0].get("organizerUrl"))

    def test_failure_keeps_poster_and_prior_success(self):
        state, old = ingest(collect()[0])
        for page in (TimeoutError(), "<title>로그인</title>", PAGE.replace("2026", "2025")):
            rows, report, calls = collect(page=page)
            self.assertIn("poster", calls)
            self.assertEqual(report["issues"][0]["stage"], "organizer")
            _, fresh = ingest(rows)
            self.assertFalse(fresh["brief"]["deadline"])
            _, c = ingest(rows, state)
            self.assertTrue(c["organizerStale"] and c["brief"]["ended"])
        _, c = ingest(collect()[0], state)
        self.assertFalse(c.get("organizerStale"))
        self.assertFalse(state["radar"]["alerts"])

    def test_unrelated_or_unsafe_links_do_not_issue_requests(self):
        for url in ("http://example.org", "https://example.org:443/a", "https://127.0.0.1/",
                    "https://example.org/x?token=secret", "https://forms.gle/abc", "https://site.internal/",
                    "https://site.example.org/logout", "https://example.org/a.pdf"):
            rows, report, calls = collect(anchor=ANCHOR.replace(URL, url))
            self.assertFalse(rows[0].get("organizerUrl"))
            self.assertEqual(len(calls), 4)
        for anchor in (ANCHOR.replace("안내 페이지 바로가기", "신청하기"), ANCHOR + "<br>" + ANCHOR.replace("2026", "2027"),
                       "안내 본문</p><p>다음글</p>" + ANCHOR):
            self.assertFalse(collect(anchor=anchor)[0][0].get("organizerUrl"))
        _, report, calls = collect(policy="User-agent: *\nDisallow: /")
        self.assertNotIn(URL, calls)
        self.assertEqual(report["issues"][0]["kind"], "policy")
        with patch.object(socket, "getaddrinfo", return_value=[(None, None, None, None, ("127.0.0.1", 443))]), \
                patch.object(socket, "create_connection") as connect:
            with self.assertRaises(board.Bad):
                sources.download(URL)
            connect.assert_not_called()

    def test_wrong_weekday_and_conflicting_deadlines(self):
        for page, body in ((PAGE.replace("28일(월)", "28일(금)"), ""),
                           (PAGE, "<p>신청 마감: 2027.01.01 18:00</p>"),
                           (PAGE.replace("21일(월)", "21일"), "")):
            _, c = ingest(collect(page=page, body=body)[0])
            self.assertFalse(c["brief"]["deadline"] or c["brief"]["ended"])

    def test_event_date_does_not_become_deadline(self):
        src = "일시: 01. 29(금) 19:00 ~ 01. 31(일)"
        row = dict(site="dev", url=URL, title=TITLE, source=src, org="예시", official=False)
        for changes in ({}, dict(listingMonth="2027-01")):
            _, c = ingest([dict(row, **changes)])
            self.assertEqual(c["brief"]["eventLabel"], "1월 29일~31일")
            self.assertFalse(c["brief"]["deadline"] or c["brief"]["target"])
        _, c = ingest([dict(row, official=True, source="행사 일시: 2026년 12월 23일(수) 12:00 ~ 14:00")])
        self.assertEqual(c["brief"]["eventLabel"], "12월 23일")
        _, c = ingest([dict(row, official=True, source="접수 마감: 2026.12.22 18:00\n행사일: 2026.12.23")])
        self.assertFalse(c["brief"]["eventLabel"])
        self.assertEqual(c["brief"]["deadline"], "2026-12-22T18:00")
        self.assertFalse(timing.event_label(None, "02. 30(월)", ""))
