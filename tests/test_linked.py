"""Synthetic organizer pages. Never fetch real URLs or modify the user's board."""
import tempfile
import unittest
from datetime import datetime, timedelta
from pathlib import Path

from service import board, linked, scout, sources, url_input

NOW = datetime(2026, 12, 19, 11, tzinfo=board.KST)
HOST = "https://aifellowship.krafton.com/"
EXPO = "https://silsokplus.com/expo"
DEGREE = "2027년 1학기 기준 학사 재학·수료 또는 졸업예정자"
DETAIL = f"""2027 KRAFTON AI FELLOWSHIP
LLM 및 AI Agent 프로젝트
지원 요건
{DEGREE}
2027년 6월부터 8월까지 진행되는 인턴십에 참여할 수 있는 분
인턴십 기간 기준 석사 재학생 이상은 지원 불가
지원 방법
제출 서류
필수
1. 연구 계획서
2. 성적표
선택
링크
APPLICATION DEADLINE 2026.12.27 오전 11:59 KST"""
WINDOW = """테스트 출품 접수
2026.12.12 ~ 2027.01.31 출품·투표 동시 진행
AI 서비스·도구·챗봇
참가 대상 대학생과 1인 메이커
만 14세 미만은 접수를 받지 않아요.
작품 소개 및 사용한 AI, 링크 제출"""
MD = """## `26년 12월`
- __[2027 KRAFTON AI FELLOWSHIP](https://aifellowship.krafton.com/)__
  - 주최: 연구팀
  - 접수: 12. 15(화) ~ 12. 27(일)
- __[교육](https://untrusted.example/page)__
  - 주최: 기타
"""


def lead(url):
    return dict(title="2027 KRAFTON AI FELLOWSHIP" if url == HOST else "AI 프로젝트",
                org="연구팀", url=url, site="dev", source="분류: AI", official=False)


class Linked(unittest.TestCase):
    def test_directory_event_requires_matching_public_detail(self):
        urls = ["https://event-us.kr/team/event/12345", "https://www.meetup.com/team/events/67890/",
                "https://developeracademy.postech.ac.kr/event/program-intro"]
        text = "AI 프로젝트\n참가 대상: 재학생 및 휴학생\n" + "행사 신청 안내입니다. " * 6
        for u in urls:
            self.assertEqual(linked.routes(u), [u])
            for invalid in (u + "?ref=home", u + "#other", u + "/../profile", u.replace("https:", "http:")):
                self.assertFalse(linked.routes(invalid))
            for body, expected in ((text, True), (text.replace("AI 프로젝트", "다른 행사"), False), ("", False)):
                rows, _ = linked.enrich([lead(u)], [], rendered={u:body})
                self.assertEqual(rows[0]["official"], expected)
                if expected:
                    card = linked.inspect(rows[0], scout.notice.extract(rows[0]))
                    self.assertIn("other_unknown", card["fields"]["rules"])
                    self.assertFalse(card.get("verified"))
            def blocked(url):
                self.assertTrue(url.endswith("robots.txt"))
                return "User-agent: *\nDisallow: /"
            self.assertFalse(linked.enrich([lead(u)], [], blocked)[0][0]["official"])

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.pages = {HOST: DETAIL}
        self.db = scout.WatchBoard(Path(tmp.name)/"temp.db", self.collect)
        self.profile = dict(self.db.action("mine", now=NOW)["profile"], graduation_month="2027-08", adult="yes")
        self.act("profile", **self.profile)

    def collect(self, sites, now, previous):
        rows, _ = linked.enrich([lead(u) for u in self.pages], previous, rendered=self.pages)
        return rows, []

    def act(self, op, **data):
        return self.db.action("mine", op, data, self.db.action("mine", now=NOW)["rev"], NOW)

    def confirm(self, c, value):
        return self.act("confirm_condition", key=c["key"], version=c["version"], answer=value)

    def first(self):
        return next(iter(self.db.scan(NOW)["radar"]["cards"].values()))

    def test_transport_and_allowlist(self):
        calls = []
        def fetch(url):
            calls.append(url)
            if url.endswith("/robots.txt"):
                return ""
            if url == sources.SITES["dev"][1]:
                return MD
            self.assertEqual(url, HOST)
            return "<body>" + "".join("<p>"+s+"</p>" for s in DETAIL.splitlines()) + "</body>"
        records, r = sources.collect_site("dev", NOW.date(), [], fetch, lambda _: None)
        self.assertEqual((r["found"], r["details"]), (2, 1))
        self.assertEqual(len(calls), 4)
        self.assertTrue(linked.inspect(records[0], scout.notice.extract(records[0]))["verified"])
        for url in (HOST+"?u=a", HOST+"wrong", HOST.replace("https","http"),
                    "https://bdai.co.kr.evil.org/lectures/contest/18/", "https://127.0.0.1",
                    "https://anything@aifellowship.krafton.com/", "https://luma.com/../aa"):
            self.assertEqual(linked.routes(url), [])

    def test_robots_and_fallback(self):
        def denied(url):
            self.assertTrue(url.endswith("robots.txt"))
            return "User-agent: *\nDisallow: /"
        rows, r = linked.enrich([lead(HOST)], [], denied)
        self.assertFalse(rows[0]["official"])
        self.assertEqual(r["detail_errors"], 1)
        self.assertFalse(self.db.scanning.locked())

    def test_split_hero_and_deadline_in_both_paths(self):
        html = ("<h1><span>2027 KRAFTON</span><span>AI FELLOWSHIP</span><span>PROGRAM</span></h1>"
                "<p>2026.12.02—12.27 오전 11:59 KST</p>" +
                "".join("<p>" + line + "</p>" for line in DETAIL.splitlines()[1:-1]) +
                "<div><span>APPLICATION DEADLINE</span><time><span>2026.12.27</span>"
                "<span>오전 11:59</span><b>KST</b></time></div>")

        def parse(raw):
            rows, _ = linked.enrich([lead(HOST)], [], lambda url: raw if url == HOST else "", lambda _: None)
            if rows[0]["official"]:
                return linked.inspect(rows[0], scout.notice.extract(rows[0]))
            return {}

        c = parse(html)
        self.assertTrue(c["verified"])
        self.assertEqual(c["fields"]["deadline"], "2026-12-27T11:59")
        self.assertEqual(c["fields"]["attendance"], "unknown")
        self.assertEqual(url_input.draft(HOST, html)["fields"]["deadline"], c["fields"]["deadline"])
        self.assertFalse(parse(html.replace("2027 KRAFTON", "2025 KRAFTON")).get("verified"))
        self.assertFalse(parse(html.replace("12.27 오전", "12.28 오전")).get("verified"))

    def test_profile_and_confirmation(self):
        c = self.first()
        self.assertEqual(c["decision"], "DEFER")
        self.assertEqual(c["fields"]["deadline"], "2026-12-27T11:59")
        s = self.confirm(c, "yes")
        self.assertEqual(s["items"][0]["approval"], "pending")
        self.assertEqual(s["items"][0]["docs"], ["연구 계획서","성적표"])
        a = s["items"][0]
        self.act("approve", id=a["id"], stamp=a["stamp"])
        self.act("settings", enabled=False, interval=12, sites=["dev"])
        s = self.db.scan(NOW)
        self.assertEqual(s["items"][0]["approval"], "approved")
        self.assertEqual(s["radar"]["alerts"], 0)
        self.assertIsNone(self.confirm(c, "no")["items"][0]["artifact"])

    def test_unknown_graduation_and_wrong_semester(self):
        for month in ("", "2027-02"):
            self.act("profile", **dict(self.profile, graduation_month=month))
            s = self.confirm(self.first(), "yes")
            self.assertFalse(s["items"])
        self.act("profile", **dict(self.profile, education="graduate"))
        self.assertFalse(self.db.scan(NOW)["items"])

    def test_conflicting_or_missing_terms(self):
        for source in (DETAIL+"\n지원 제한: 서울 거주자만", DETAIL+"\nAPPLICATION DEADLINE 2026.12.28 10:00 KST",
                       DETAIL.replace(DEGREE, DEGREE+"\n학과 추천 필요"), DETAIL.replace("KST","PST"),
                       DETAIL.replace("필수",""), DETAIL+"\n2026.12.12—12.26 오전 11:59 KST"):
            self.pages[HOST] = source
            self.assertFalse(self.first().get("verified"))

    def test_previous_answer_cannot_cross_a_new_period(self):
        c = self.first()
        self.confirm(c, "yes")
        self.pages[HOST] = DETAIL.replace("6월부터","5월부터")
        current = self.first()
        self.assertNotIn("answer", current)
        self.assertEqual(current["decision"], "RETRACT")
        with self.assertRaises(board.Bad):
            self.confirm(c, "yes")

    def test_applied_and_full(self):
        c = self.first()
        s = self.confirm(c, "yes")
        self.act("apply", id=s["items"][0]["id"])
        with self.assertRaises(board.Bad):
            self.confirm(c, "yes")
        self.pages[HOST] += "\nApplications Closed"
        self.assertEqual(self.first()["decision"], "SILENT")
        self.assertEqual(self.db.scan(NOW)["radar"]["alerts"], 0)

    def test_failed_refresh_preserves_result(self):
        c = self.first()
        s = self.confirm(c, "yes")
        self.pages[HOST] = ""
        later = self.db.scan(NOW)
        self.assertEqual(later["items"][0]["stamp"], s["items"][0]["stamp"])
        self.assertEqual(later["radar"]["alerts"], 0)
        self.assertTrue(later["radar"]["cards"][c["key"]]["verified"])

    def test_day_only(self):
        self.pages = {EXPO: WINDOW}
        c = self.first()
        self.assertEqual(c["decision"], "RECOMMEND")
        self.assertEqual(c["fields"]["deadline"], "")
        self.assertFalse(self.db.scan(NOW)["items"])
        closing = self.db.action("mine", now=NOW + timedelta(days=43))
        self.assertNotIn(closing["radar"]["cards"][c["key"]]["decision"], board.ACTIVE)
        self.assertFalse(closing["items"])

    def test_date_without_eligibility(self):
        self.pages = {EXPO: WINDOW}
        self.act("profile", **dict(self.profile, adult="unknown"))
        self.assertEqual(self.first()["decision"], "DEFER")
        self.pages[EXPO] += "\n접수 종료"
        self.assertEqual(self.first()["decision"], "SILENT")

    def test_busy_dates(self):
        c = self.first()
        self.act("settings", enabled=False, interval=6, sites=["dev"], busyDays=["2027-07-05"])
        self.assertFalse(self.confirm(c, "yes")["items"])
        s = self.act("settings", enabled=False, interval=6, sites=["dev"], busyDays=[])
        self.assertEqual(s["items"][0]["decision"], "RECOMMEND")
