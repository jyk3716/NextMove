from datetime import datetime, timedelta
from hashlib import sha256
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from service import board, scout, visual_review as visual

NOW = datetime(2026, 12, 19, 13, 21, tzinfo=board.KST)
PNG = b"\x89PNG\r\n\x1a\n\x00\x00\x00\x0dIHDR\x00\x00\x02\x58\x00\x00\x04\x00"
KEY = scout.identity("https://example.org/notice")
IMAGE = "https://example.org/test.png"


def notice(raw=PNG):
    return dict(title="AI 해커톤", org="교육 기관", site="dku", source="", official=False,
                url="https://example.org/notice", poster=IMAGE, ocr="대학생 2026년 해커톤", posterHash=sha256(raw).hexdigest())


class Review(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.rows = [notice()]
        self.db = scout.WatchBoard(Path(tmp.name)/"test.db", lambda *_:(self.rows, []))
        self.settings(True)

    def settings(self, enabled):
        s = self.db.action("mine", now=NOW)
        return self.db.action("mine", "settings", dict(interval=6, enabled=False, sites=["dku"],
                              posterReview=enabled), s["rev"], NOW)

    def test_background_and_cache(self):
        s = self.db.scan(NOW)
        batch = visual.Batch()
        batch.images[IMAGE] = PNG
        with patch.object(visual, "transcribe", return_value="신청 마감 2027.01.02 15:00") as run, \
                patch.object(visual, "Thread") as thread:
            thread.return_value.start.side_effect = lambda: visual.review(*thread.call_args.kwargs["args"])
            batch.start(self.db, s, NOW)
            updated = self.db.scan(NOW)
            batch.start(self.db, updated, NOW)
            run.assert_called_once_with(PNG)
            c = updated["radar"]["cards"][KEY]
            self.assertIn("2027", c["vision"]["text"])
            self.assertNotIn("2027", c["fields"]["source"])
            self.assertEqual(c["decision"], "DEFER")
            self.assertEqual(updated["radar"]["alerts"], 0)
            self.assertFalse(updated["items"])

    def test_discard_after_change_or_disable(self):
        c = self.db.scan(NOW)["radar"]["cards"][KEY]
        data = dict(key=KEY, image_hash=c["posterHash"], version=c["version"], result={"text":"old"})
        self.rows = [notice(PNG+b"new")]
        self.db.scan(NOW)
        s = self.db.action("mine", "vision_result", data, now=NOW)
        self.assertNotIn("vision", s["radar"]["cards"][KEY])
        data["image_hash"] = s["radar"]["cards"][KEY]["posterHash"]
        self.settings(False)
        s = self.db.action("mine", "vision_result", data, now=NOW)
        self.assertNotIn("vision", s["radar"]["cards"][KEY])

    def test_model_unavailable_and_size(self):
        self.assertEqual(visual.dimensions(PNG), (600,1024))
        self.assertEqual(visual.dimensions(b"\xff\xd8\xff\xc0\x00\x07\x08\x01\x00\x02\x00"), (512,256))
        with patch.object(visual.poster_vision, "request", return_value={"models":[]}) as request:
            with self.assertRaises(ValueError):
                visual.transcribe(b"broken")
            with self.assertRaises(LookupError):
                visual.transcribe(PNG)
            request.assert_called_once_with("tags", timeout=3)

    def test_capture_only_reuses_download(self):
        with patch.object(visual.public_media, "image_bytes", return_value=PNG) as get, \
                patch.object(visual.public_media, "ocr", return_value="초기 판독"):
            batch = visual.Batch()
            self.assertEqual(batch.capture("poster", IMAGE), "초기 판독")
            row = dict(poster=IMAGE)
            batch.mark([row])
            self.assertEqual(row["posterHash"], sha256(PNG).hexdigest())
            get.assert_called_once_with(IMAGE)

    def test_real_clock_and_ocr_failure(self):
        # The collector finishes later than the scan started, even on a fast connection.
        sources = scout.sources
        collect = sources.collect
        stamp = NOW
        def fetch(url):
            nonlocal stamp
            stamp += timedelta(seconds=1)
            if url.endswith("robots.txt"):
                return ""
            if url == sources.SITES["dku"][1]:
                return '<a href="?_dku_bbs_web_BbsPortlet_bbsMessageId=12">AI 개발 대회</a>'
            return ('<p>조회수 3</p><img src="/documents/portlet_file_entry/100148/banner.jpg/'
                    '11111111-1111-1111-1111-111111111111"><p>[안내 페이지 바로가기]</p><p>댓글</p>')
        def local(*args, **kwargs):
            return collect(*args, fetch=fetch, pause=lambda _: None, **kwargs)
        self.db.collector = local
        with patch.object(sources, "collect", local), patch.object(board, "clock", lambda: stamp), \
                patch.object(visual.public_media, "image_bytes", return_value=PNG) as download, \
                patch.object(visual.public_media, "ocr", side_effect=ValueError("ocr unavailable")), \
                patch.object(visual, "transcribe", return_value="지원 마감 2027.01.01") as read, \
                patch.object(visual, "Thread") as thread:
            thread.return_value.start.side_effect = lambda: visual.review(*thread.call_args.kwargs["args"])
            self.db.scan()
            s = self.db.action("mine")
            card, = s["radar"]["cards"].values()
            self.assertTrue(card["ocrFailed"])
            self.assertEqual(card["decision"], "DEFER")
            self.assertIn("2027", card["vision"]["text"])
            self.assertNotIn("2027", card["fields"]["source"])
            self.assertEqual(s["radar"]["alerts"], 0)
            self.assertFalse(s["items"])
            download.assert_called_once()
            read.assert_called_once_with(PNG)
