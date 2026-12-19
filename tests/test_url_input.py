import socket
import tempfile
import unittest
from datetime import datetime
from pathlib import Path
from unittest.mock import patch

from service import board, scout, url_input as ui

NOW = datetime(2026, 12, 19, 11, tzinfo=board.KST)
URL = "https://events.example/post?id=2"
HTML = """<html><head><meta property="og:title" content="AI 에이전트 해커톤"></head>
<body><nav>주최: 무관</nav><script>접수 마감: 2026.12.01 15:00</script>
<p>주최: 테스트 대학</p><p>지원 자격: 대학생</p>
<p>접수 마감: 2026.12.27 11:59</p><p>행사 일시: 2027.01.10 12:00</p>
<p>제출 서류: 기획서, 지원서</p></body></html>"""


class Input(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.db = scout.WatchBoard(Path(tmp.name)/"db")
        self.state = self.db.action("mine", now=NOW)

    def test_preview_without_save(self):
        with patch.object(ui, "read_page", return_value=(None, HTML)):
            f = ui.preview(self.state, dict(url=URL))["fields"]
        self.assertEqual((f["title"], f["org"], f["deadline"], f["docs"]),
                         ("AI 에이전트 해커톤", "테스트 대학", "2026-12-27T11:59", ["기획서", "지원서"]))
        self.assertNotIn("무관", f["source"])
        self.assertEqual(self.db.action("mine", now=NOW)["items"], [])

    def test_known_before_network_and_on_save(self):
        f = ui.draft(URL, HTML)["fields"]
        s = self.db.action("mine", "save", f, 0, NOW)
        variant = "https://EVENTS.example:443/post/?utm_source=demo&id=2#apply"
        with patch.object(ui, "read_page") as fetch:
            result = ui.preview(s, dict(url=variant))
            fetch.assert_not_called()
        self.assertEqual(result["duplicate"]["item"], s["focus"])
        with self.assertRaisesRegex(board.Bad, "이미 등록"):
            self.db.action("mine", "save", dict(f, url=variant, title="다른 표기"), s["rev"], NOW)
        self.assertFalse(ui.same_url(URL, URL.replace("2", "3")))
        self.assertTrue(ui.same_url("https://aifactory.space/competitions/9326",
                                    "https://aifactory.space/ko/competitions/9326"))
        self.assertTrue(ui.same_url("https://silsokplus.com/expo?ref=devevent", "https://silsokplus.com/expo"))

    def test_redirect_duplicate(self):
        f = ui.draft(URL, HTML)["fields"]
        s = self.db.action("mine", "save", f, 0, NOW)
        with patch.object(ui, "read_page", return_value=(URL, None)) as fetch:
            self.assertIn("duplicate", ui.preview(s, dict(url="https://short.example/public")))
            self.assertEqual(fetch.call_count, 1)

    def test_unknown_or_conflicting_deadline(self):
        for body in [HTML.replace("11:59", ""), HTML + "<p>접수 마감: 2026.12.28 12:00</p>",
                     HTML + "<p>접수 종료</p>"]:
            self.assertFalse(ui.draft(URL, body)["fields"]["deadline"])
        with self.assertRaises(board.Bad):
            ui.draft(URL, "<script>let app = true;</script>")

    def test_restricted_addresses(self):
        for url in ["https://localhost/", "http://127.0.0.1/", "file:///tmp/data", "https://[::1]/",
                    URL + "&access_token=abc", "https://user@host.example/", "https://host.example:81/"]:
            with self.subTest(url=url), self.assertRaises(board.Bad):
                ui.target(url)
        with patch.object(ui, "read_page", return_value=("https://127.0.0.1/", None)) as fetch:
            with self.assertRaises(board.Bad):
                ui.preview(self.state, dict(url=URL))
            fetch.assert_called_once()

    def test_mixed_dns_is_rejected(self):
        for ip in ("10.1.1.1", "169.254.169.254", "::1", "::ffff:127.0.0.1", "224.0.0.1"):
            with patch.object(socket, "getaddrinfo", return_value=[
                    (None, None, None, None, (v, 443)) for v in ("8.8.8.8", ip)]):
                with self.assertRaises(board.Bad):
                    ui.public_ip("events.example", 443)

    def test_pinned_https_host(self):
        with patch.object(ui, "public_ip", return_value="8.8.8.8"), patch.object(socket, "create_connection") as connect:
            conn = ui.PublicHTTPS("events.example", timeout=7)
            with patch.object(conn._context, "wrap_socket") as tls:
                conn.connect()
                connect.assert_called_once_with(("8.8.8.8", 443), timeout=7)
                tls.assert_called_once_with(connect.return_value, server_hostname="events.example")

    def test_bookmark_and_discovered_duplicate(self):
        s = self.db.action("demo", "scenario", dict(step="start"), 0, NOW)
        c = next(x for x in s["radar"]["cards"].values() if not x.get("item"))
        self.assertEqual(ui.existing(s, c["url"])["key"], c["key"])
        s = self.db.action("demo", "bookmark", dict(key=c["key"]), s["rev"], NOW)
        s = self.db.action("demo", "scenario", dict(step="repeat"), s["rev"], NOW)
        self.assertTrue(s["radar"]["cards"][c["key"]]["saved"])
        s = self.db.action("demo", "save", c["fields"], s["rev"], NOW)
        self.assertTrue(board.find(s, s["focus"])["saved"])
        self.assertEqual(ui.existing(s, c["url"])["item"], s["focus"])
