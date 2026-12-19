"""E21 offline, mock loopback and failure paths. No personal database or network."""

import io
import json
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

from scripts import evaluate_050 as ex


def response(entities):
    return {
        "done": True,
        "model": "qwen3:4b",
        "message": {"content": json.dumps({"candidates": entities})},
        "eval_count": 21,
        "prompt_eval_count": 70,
        "eval_duration": 1000000000,
    }


class Holdout(unittest.TestCase):
    def setUp(self):
        self.enterContext(redirect_stdout(io.StringIO()))
        self.enterContext(patch("socket.socket.connect", side_effect=AssertionError))
        self.enterContext(patch("sqlite3.connect", side_effect=AssertionError))
        self.folder = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.lock, self.data, _ = ex.fixtures()
        from nextmove import local_model

        from service import board

        self.assertEqual(board.ROOT, ex.ROOT)
        self.digest = self.enterContext(
            patch.object(
                local_model, "installed_digest", return_value=self.lock["digest"]
            )
        )
        self.send = self.enterContext(
            patch.object(local_model, "request", side_effect=self.reply)
        )

    def reply(self, endpoint, body):
        from service.evidence_search import payload

        item = self.data["notices"][self.send.call_count - 1]
        self.assertEqual(endpoint, "/api/chat")
        self.assertEqual(body, payload(item["source"]))
        self.assertEqual(
            body["messages"][1], {"role": "user", "content": item["source"]}
        )
        return response([{"topic": "career", "quote": "원문에 없는 인용문"}])

    def run_case(self, live=True):
        report, path = ex.run(live=live, folder=self.folder)
        self.assertTrue(report["complete"])
        self.assertEqual(json.loads(path.read_bytes()), report)
        return report

    def test_baseline(self):
        d = self.run_case(False)
        self.assertEqual(d["calls"], 0)
        self.digest.assert_not_called()
        self.send.assert_not_called()
        self.assertEqual(d["engine_version"], "0.4.9")
        self.assertEqual(d["dataset_version"], "1.1.0")
        s = d["summary"]
        self.assertEqual(s["target_count"], 26)
        self.assertEqual(
            (
                s["rule"]["matched"],
                s["rule"]["missing"],
                s["rule"]["extra"],
                s["rule"]["exact"],
            ),
            (21, 5, 3, 13),
        )
        self.assertEqual(s["policy"]["false_positive"], ["H02", "H05"])
        self.assertEqual(s["policy"]["missed"], ["H03", "H04", "H10"])
        self.assertNotIn("model", s)
        self.assertTrue(all(r["policy"]["approval"] != "approved" for r in d["rows"]))

    def test_twenty(self):
        d = self.run_case()
        self.assertEqual((d["calls"], self.send.call_count), (20, 20))
        s = d["summary"]
        self.assertEqual(s["proposed"]["matched"], 3)
        self.assertEqual(s["verdicts"], {"not_in_source": 20})
        self.assertEqual(s["combined"], s["rule"])
        self.assertIsNone(s["model"]["precision"])
        self.assertEqual(s["model"]["exact"], 4)
        self.assertEqual(s["timing"]["eval_count"], 420)
        self.assertIsNone(s["timing"]["load_ms"])
        with self.assertRaises(ValueError):
            ex.summarize(d["rows"][::-1], True)

    def test_candidate_audit(self):
        src = "평일 근무 필수. 개발 경험 필수."
        row = {
            "source": src,
            "anchors": {"schedule": "평일"},
            "rule_hits": {},
            "rule": ex.score({"schedule": "평일"}, {}),
        }
        rows = [
            {"topic": k, "quote": q}
            for k, q in [
                ("schedule", src),
                ("schedule", src),
                ("experience", src),
                ("career", src),
                ("proof", "공고에 없는 내용"),
            ]
        ]
        ex.measure(row, response(rows + [None]))
        self.assertEqual(
            [x["status"] for x in row["candidates"]],
            [
                "accepted",
                "duplicate",
                "accepted",
                "unrelated",
                "not_in_source",
                "invalid",
            ],
        )
        self.assertEqual(row["new_matches"], ["schedule"])
        self.assertEqual(row["new_extra"], ["experience"])
        self.assertTrue(row["candidates"][0]["anchor_found"])
        self.assertEqual(row["candidates"][0]["lines"], [1])

    def test_changed_pins(self):
        for key in ("ENGINE", "DATASET", "REQUESTS"):
            with (
                self.subTest(key=key),
                patch.object(ex, key, "bad"),
                self.assertRaises(ValueError),
            ):
                self.run_case()
        self.send.assert_not_called()
        self.digest.assert_not_called()

    def test_timeout_partial(self):
        self.send.side_effect = [response([]), TimeoutError()]
        with self.assertRaises(TimeoutError):
            self.run_case()
        self.assertEqual(self.send.call_count, 2)
        data = json.loads(next(self.folder.glob("*.json")).read_bytes())
        self.assertFalse(data["complete"])
        self.assertNotIn("summary", data)
        self.assertEqual(data["calls"], 2)
        self.assertIn("model", data["rows"][0])
        self.assertNotIn("model", data["rows"][1])

    def test_model_drift(self):
        self.digest.side_effect = [self.lock["digest"], "other"]
        with self.assertRaises(RuntimeError):
            self.run_case()
        self.assertEqual(self.send.call_count, 1)

    def test_truncated(self):
        self.send.side_effect = None
        self.send.return_value = {**response([]), "done_reason": "length"}
        with self.assertRaises(ValueError):
            self.run_case()
        self.assertEqual(self.send.call_count, 1)
