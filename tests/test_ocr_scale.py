import unittest

from scripts.checks.poster_score import hits
from service.public_media import merge_ocr


class ScaleTests(unittest.TestCase):
    def test_deduplicate_but_keep_conflicting_readings_for_review(self):
        text = merge_ocr("신청 기간 2026.10.11\n해커톤 팀 참가 안내입니다\x1e\n신청기간 2026.10.11\n신청 기간 2026.10.17\n아무말\n12학점 이상")
        self.assertEqual(text.count("10.11"), 1)
        self.assertNotIn("아무말", text)
        self.assertIn("원본과 대조", text)
        self.assertEqual(hits(["신청기간", "10.17", "12학점이상", "10.18"], text), 3)

    def test_fallback_and_limit(self):
        self.assertEqual(merge_ocr("a" * 50), "a" * 50)
        self.assertEqual(merge_ocr("\x1e" + "b" * 11000), "b" * 10000)
        self.assertEqual(merge_ocr("a" * 11000 + "\x1e신청 기간"), "a" * 10000)
