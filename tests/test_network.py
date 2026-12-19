"""No live calls. Exercise the actual scheduler, transport adapter and persistence."""
from datetime import datetime, timedelta
from pathlib import Path
import socket
import ssl
import tempfile
import unittest
from unittest.mock import patch

from scripts.checks import network
from service import board, scout, sources, url_input

NOW = datetime(2026, 12, 19, 11, tzinfo=board.KST)
AF = sources.SITES["af"][1]
INDEX = '<a href="/ko/competitions/123">AI 에이전트 해커톤</a>'
DETAIL = """<h1>AI 에이전트 해커톤</h1><p>참가 접수: 2026.12.26 18:00</p>
<p>지원 자격: 누구나 참가 가능</p><p>제출물: 지원서, 프로젝트 기획서</p>"""


def offline(url):
    raise socket.gaierror(11001, "should never appear in reports")


def fixture(url):
    if url.endswith("/robots.txt"):
        return ""
    if url == AF:
        return INDEX
    if url.endswith("/123"):
        return DETAIL
    return ""


class Network(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.path = Path(temp.name) / "network.db"
        self.fetch = offline
        self.calls = []

        def collect(sites, now, previous):
            self.calls.append(sites)
            return sources.collect(sites, now, previous, fetch=self.fetch, pause=lambda _: None)

        self.collect = collect
        self.db = scout.WatchBoard(self.path, collect)
        self.settings(["af"])

    def settings(self, sites, enabled=True):
        state = self.db.action("mine", now=NOW)
        return self.db.action("mine", "settings", dict(enabled=enabled, interval=6, sites=sites),
                              state["rev"], NOW)

    def scan(self, minute, scheduled=True):
        return self.db.scan(NOW + timedelta(minutes=minute), scheduled)["radar"]

    def test_dns_recovery_and_repeat(self):
        failed = self.scan(0)
        self.assertTrue(failed["failed"])
        self.assertEqual(failed["reports"][0]["issues"],
                         [dict(stage="robots", kind="dns", host="aifactory.space", code=11001)])
        self.assertNotIn("should never appear", str(failed))
        self.db = scout.WatchBoard(self.path, self.collect)
        self.fetch = fixture
        self.scan(4)
        self.assertEqual(len(self.calls), 1)
        good = self.scan(5)
        self.assertFalse(good["failed"])
        self.assertNotIn("retry", good["reports"][0])
        self.assertEqual(good["alerts"], 1)
        self.fetch = offline
        self.scan(10)
        self.assertEqual(len(self.calls), 2)
        retry = self.scan(11, False)
        self.assertEqual(good["cards"], retry["cards"])
        self.assertEqual(retry["reports"][0]["lastRead"], good["last"])
        self.fetch = fixture
        restored = self.scan(16)
        self.assertEqual(restored["alerts"], 0)
        self.assertEqual(len(restored["history"]), 1)

    def test_delay_cap_and_stop(self):
        for minute, due in [(0, 5), (5, 20), (20, 50), (50, 110), (110, 170)]:
            info = self.scan(minute)["reports"][0]
            self.assertEqual(datetime.fromisoformat(info["retry"]), NOW + timedelta(minutes=due))
            self.scan(due - 1)
        self.assertEqual(len(self.calls), 5)
        self.settings(["af"], False)
        self.scan(500)
        self.assertEqual(len(self.calls), 5)

    def test_only_failed_source_retried(self):
        self.settings(["af", "khu"])
        self.fetch = lambda url: offline(url) if "khu.ac.kr" in url else fixture(url)
        first = self.scan(0)
        self.assertEqual(first["alerts"], 1)
        again = self.scan(5)
        self.assertEqual(self.calls[-1], ["khu"])
        self.assertEqual(len(again["reports"]), 2)
        self.assertEqual(again["cards"], first["cards"])
        self.assertEqual(self.settings(["af"])["radar"]["reports"], [])

    def test_policy_http_and_tls_do_not_retry_early(self):
        for exc, kind in [(ValueError("HTTP 429"), "http"), (ssl.SSLError(), "tls"),
                          (ValueError("수집 제한"), "policy")]:
            def fail(url):
                raise exc
            self.fetch = fail
            report = self.scan(0, False)["reports"][0]
            self.assertEqual(report["issues"][0]["kind"], kind)
            self.assertNotIn("retry", report)
        self.scan(30)
        self.assertEqual(len(self.calls), 3)

    def test_detail_timeout_distinct_from_empty(self):
        def timeout(url):
            if url.endswith("/123"):
                raise TimeoutError()
            return fixture(url)
        self.fetch = timeout
        r = self.scan(0)["reports"][0]
        self.assertEqual((r["found"], r["read"], r["status"]), (1, 0, "error"))
        self.assertEqual(r["issues"][0]["stage"], "detail")
        self.assertEqual(r["issues"][0]["kind"], "timeout")
        self.fetch = lambda url: ""
        self.assertEqual(self.scan(5)["reports"][0]["status"], "empty")

    def test_user_link_dns(self):
        with patch.object(socket, "getaddrinfo", side_effect=socket.gaierror(11001, "secret")):
            with self.assertRaisesRegex(board.Bad, "DNS"):
                url_input.read_page(AF)

    def test_dku_uses_only_numeric_ids_on_fixed_route(self):
        html = """<a href="#none" onclick="_dku_bbs_web_BbsPortlet_viewMessage(186862, true, false)">공고 1</a>
        <a href="javascript:viewMessage(123)">공고 2</a>
        <a href="https://example.com/" data-message-id="888">외부</a>
        <a href="#" data-message-id="../42">잘못된 경로</a>"""
        self.assertEqual(list(sources.listing("dku", html)), [
            sources.detail_url("dku", "?_dku_bbs_web_BbsPortlet_bbsMessageId=" + v)
            for v in ("186862", "123")])
        self.assertEqual(sources.listing("af", html), {})

    def test_early_closure_and_no_static_text(self):
        closed = ("<p>접수 마감</p><p>참가 신청이 조기 마감되었습니다. 지원해 주셔서 감사합니다.</p>")
        row = sources.detail("af", AF, "AI 공모전", closed)
        self.assertTrue(scout.notice.extract(row)["closed"])
        with self.assertRaises(ValueError):
            sources.detail("af", AF, "AI 공모전", closed.replace("조기 마감되었습니다", "진행 중입니다"))
        with self.assertRaisesRegex(ValueError, "별도 안내"):
            sources.detail("dku", AF, "AI 공모전", "<p>조회수 31</p><p>[안내 페이지 바로가기]</p>")

    def test_linked_failure_identifies_host_without_query(self):
        def fetch(url):
            if url == sources.SITES["dev"][1]:
                return ("## `26년 12월`\n- __[AI 서비스](https://silsokplus.com/expo?ref=devevent)__\n"
                        "  - 주최: 테스트\n")
            if "silsokplus" in url:
                return offline(url)
            return ""
        rows, report = sources.collect_site("dev", NOW.date(), [], fetch)
        self.assertFalse(rows[0]["official"])
        self.assertEqual(report["status"], "partial")
        self.assertEqual(report["issues"], [
            dict(stage="robots", host="silsokplus.com", kind="dns", code=11001)])

    def test_offline_cache_cannot_fall_back_to_live_requests(self):
        cache = self.path.with_suffix(".zip")
        with patch.object(sources, "download", side_effect=fixture) as fetch:
            result = network.snapshot(cache, NOW)
            self.assertEqual(fetch.call_count, 2 * len(sources.SITES) + 1)
        with patch.object(socket, "getaddrinfo", side_effect=AssertionError()):
            repeated = network.replay(cache)
        self.assertFalse(result["complete"])
        self.assertEqual(result["official"], 1)
        self.assertTrue(result["recommendation_verified"])
        self.assertFalse(result["all_sources_ok"])
        self.assertEqual(len(result["cases"]), 1)
        self.assertEqual(result["repeat_alerts"], 0)
        self.assertEqual(result["recommended"], repeated["recommended"])
        self.assertEqual(repeated["mode"], "offline-html")

    def test_directory_is_not_a_success(self):
        def collect(*args):
            row = dict(scout.scenario(NOW, "start")[2], site="dev", official=False)
            return [row], [dict(site=s, status="ok") for s in sources.SITES]
        result = network.check(NOW, collect)
        self.assertEqual(result["unique"], 1)
        self.assertFalse(result["complete"])
        self.assertEqual(result["official"], 0)
        self.assertFalse(result["recommendation_verified"])

    def test_network_failures_survive_replay(self):
        cache = self.path.with_suffix(".zip")
        def limited(url):
            if "dankook" in url:
                raise sources.Limited(900)
            if "khu.ac.kr" in url:
                raise sources.PolicyRedirect(302, "other_path")
            if "githubusercontent" in url:
                return offline(url)
            return fixture(url)

        with patch.object(sources, "download", side_effect=limited):
            result = network.snapshot(cache, NOW)
        with patch.object(socket, "getaddrinfo", side_effect=AssertionError()):
            replay = network.replay(cache)
        for site in ("dku", "khu", "dev"):
            def issues(data):
                return next(r["issues"] for r in data["reports"] if r["site"] == site)
            self.assertEqual(issues(result), issues(replay))
