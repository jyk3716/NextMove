from datetime import datetime
import unittest
from service import board, agent


class ReviewTest(unittest.TestCase):
    def test_inputs(self):
        now = datetime.fromisoformat("2026-12-19T00:00+09:00")
        s = board.starter("demo", now)
        a = s["items"][1]
        d = agent.review_input(a, s["profile"], now)
        self.assertEqual((d["확정 불충족 수"], d["미확인 수"]), (0, 2))
        self.assertNotIn("expected", d)
        self.assertNotIn("decision", d)
        self.assertIn("빈 배열이면 SILENT", agent.LOCAL_PROMPT)
