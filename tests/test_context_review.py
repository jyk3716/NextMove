import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from scripts import trace_054 as demo
from service import board, context_review


class ContextReviewTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.db = board.Board(Path(tmp.name) / "demo.db")

    @patch("nextmove.local_model.request")
    def test_sequence_and_policy(self, send):
        def reply(endpoint, body):
            self.assertEqual(endpoint, "/api/chat")
            packet = json.loads(body["messages"][-1]["content"])
            self.assertIn("원문 발췌", packet)
            self.assertIn("이력", packet)
            self.assertNotIn("decision", packet)
            self.assertNotIn("윤정", json.dumps(packet, ensure_ascii=False))
            response = dict(proposed_action="RECOMMEND", rationale="미확인 0개",
                            checklist=["임의 발송"])
            return dict(done=True, model="qwen3:4b", message=dict(content=json.dumps(response)))

        send.side_effect = reply
        rows = []
        demo.exercise(self.db, "mock", rows.append)
        self.assertEqual((len(rows), send.call_count), (6, 5))
        self.assertEqual(rows[1]["steps"], [])
        self.assertEqual(rows[1]["new_notifications"], 0)
        self.assertTrue(rows[3]["previous"]["마감 변경"])
        self.assertTrue(rows[4]["guard"]["blocked"])
        for row in rows:
            self.assertNotIn("임의 발송", row["checklist"])
            if row["steps"]:
                self.assertEqual([s["tool"] for s in row["steps"]],
                                 ["read_context", "submit_assessment"])

    @patch("nextmove.local_model.request")
    def test_failed_read_never_sends(self, send):
        s = self.db.action("demo", now=demo.NOW)
        with patch.object(context_review.agent, "review_input", side_effect=ValueError("read failed")):
            with self.assertRaises((ValueError, board.Bad)):
                context_review.review(s["items"][0], s["profile"], "mock")
        send.assert_not_called()

    @patch("nextmove.local_model.request")
    def test_incomplete_response_never_applied(self, send):
        s = self.db.action("demo", now=demo.NOW)
        send.return_value = dict(model="qwen3:4b", done=True, message=dict(content="{}"))
        with self.assertRaises(board.Bad):
            context_review.review(s["items"][0], s["profile"], "mock")
        self.assertEqual(send.call_count, 1)
        self.assertEqual(self.db.action("demo", now=demo.NOW), s)
