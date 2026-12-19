"""Verify E27's public demo summary without an inference server or personal data."""
from hashlib import sha256
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from scripts import trace_054
from service import agent, board, context_review
from service.evaluation import signature


class RecordedEvents(unittest.TestCase):
    def test_e27_snapshot(self):
        raw = (board.ROOT / "evaluation/reference/e27-demo.json").read_bytes()
        self.assertEqual(sha256(raw).hexdigest(),
                         "0abe095f69e2241ed0b10fe5408e1193f12c015e9c92ebe2f20c65efa9d6660f")
        report = json.loads(raw)
        self.assertTrue(report["complete"] and report["synthetic"])
        self.assertEqual((report["calls"], report["limit"], len(report["rows"])), (5, 5, 6))
        reviews = [r for r in report["rows"] if r["steps"]]
        self.assertEqual(len({step["id"] for r in reviews for step in r["steps"]}), 10)
        self.assertEqual(sum(r["proposed"] == r["final"] for r in reviews), 4)
        recorded = iter(reviews)

        def replay(item, profile, digest, *, instant):
            row = next(recorded)
            self.assertEqual([s["tool"] for s in row["steps"]],
                             ["read_context", "submit_assessment"])
            packet = agent.review_input(item, profile, instant)
            packet.update({"원문 발췌": item["source"][:600], "원문 일부 생략": len(item["source"]) > 600})
            self.assertEqual(signature(packet), row["context_sha256"])
            self.assertEqual(packet["이력"], row["previous"])
            self.assertEqual(packet["공고"], row["reference"])
            self.assertEqual(row["guard"]["action_conflict"], row["proposed"] != item["decision"])
            return dict(trace={"event": row["event_id"], "steps": row["steps"]},
                        action=row["proposed"], guard=row["guard"], source=row["task_source"],
                        tasks=row["checklist"])

        results = []
        with tempfile.TemporaryDirectory() as tmp, patch.object(context_review, "review", replay):
            trace_054.exercise(board.Board(Path(tmp) / "test.db"), report["digest"], results.append)
        for original, actual in zip(report["rows"], results, strict=True):
            for key, value in actual.items():
                self.assertEqual(original[key], value, key)
