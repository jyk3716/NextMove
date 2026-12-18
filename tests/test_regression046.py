"""E16 transport boundaries. No real model, network or private data."""

import io
import json
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

from scripts import evaluate_046 as runner


class RegressionB(unittest.TestCase):
    def setUp(self):
        from nextmove import local_model

        self.local_model = local_model
        self.folder = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(redirect_stdout(io.StringIO()))
        self.enterContext(patch("sqlite3.connect", side_effect=AssertionError))
        _, old = runner.fixtures()
        self.available = self.enterContext(
            patch.object(runner.agent, "available", return_value=old["digest"])
        )
        self.samples = {
            r["extract_hash"]: r["extract"]["diagnostics"]["raw"] for r in old["rows"]
        }
        self.send = self.enterContext(
            patch.object(local_model, "request", side_effect=self.stub)
        )

    def stub(self, endpoint, body):
        self.assertEqual(endpoint, "/api/chat")
        self.assertEqual(body["options"]["num_ctx"], 6144)
        obj = self.samples.get(runner.signature(body))
        return {
            "done": True,
            "model": "qwen3:4b",
            "done_reason": "stop",
            "message": {
                "content": json.dumps(
                    obj
                    or {
                        "proposed_action": "DEFER",
                        "rationale": "모의",
                        "checklist": [],
                    }
                )
            },
            "load_duration": 10_000_000 if self.send.call_count == 1 else 1_000_000,
        }

    def test_whole_schedule_and_matched_totals(self):
        result, path = runner.run(True, self.folder)
        self.assertEqual(result, json.loads(path.read_bytes()))
        self.assertEqual(
            (result["experiment"], result["condition"], result["calls"]),
            ("E16", "B", 34),
        )
        actual = [runner.signature(call.args[1]) for call in self.send.call_args_list]
        ordered = [
            row[stage + "_hash"]
            for row in result["rows"]
            for stage in (("extract", "review") if row["end"] else ("extract",))
        ]
        self.assertEqual(ordered, actual)
        diff = result["summary"]["vs_e14"]
        self.assertEqual(diff["timing"]["all"]["request_ms"]["before"], 675580.824)
        self.assertEqual(diff["timing"]["all"]["load_ms"]["current"], 43)
        self.assertEqual(diff["timing"]["without_first"]["load_ms"]["current"], 33)
        self.assertIsNone(diff["timing"]["review"]["eval_ms"]["delta"])
        self.assertTrue(
            any(
                c["id"] == "R01"
                and c["field"] == "model"
                and c["was_correct"]
                and not c["is_correct"]
                for c in diff["changes"]
            )
        )

    def test_context_mismatch_blocks_first_request(self):
        with (
            patch.object(self.local_model, "NUM_CTX", 4096),
            self.assertRaisesRegex(RuntimeError, "문맥"),
        ):
            runner.run(True, self.folder)
        self.send.assert_not_called()

    def test_prompt_drift_blocks_review(self):
        with (
            patch.object(runner.agent, "LOCAL_PROMPT", "drift"),
            self.assertRaisesRegex(RuntimeError, "기준 요청"),
        ):
            runner.run(True, self.folder)
        self.assertEqual(self.send.call_count, 1)

    def test_wrong_model_blocks_first_request(self):
        self.available.return_value = "different"
        with self.assertRaisesRegex(RuntimeError, "모델 해시"):
            runner.run(True, self.folder)
        self.send.assert_not_called()

    def test_truncated_review_not_scored(self):
        def truncated(endpoint, body):
            reply = self.stub(endpoint, body)
            if self.send.call_count == 2:
                reply["done_reason"] = "length"
            return reply

        self.send.side_effect = truncated
        with self.assertRaisesRegex(RuntimeError, "잘림"):
            runner.run(True, self.folder)
        saved = json.loads(next(self.folder.glob("EVAL_*.json")).read_bytes())
        self.assertFalse(saved["complete"])
        self.assertEqual(saved["calls"], 2)
        self.assertNotIn("summary", saved)

    def test_ambiguous_blank_and_wrong_date(self):
        from scripts.comparison_046 import comparison

        old = runner.checked(
            runner.EVAL / "experiments/e14_baseline.json", runner.BASELINE
        )
        result, _ = runner.run(folder=self.folder)
        self.available.assert_not_called()
        self.send.assert_not_called()
        self.assertNotIn("vs_e14", result["summary"])
        row = result["rows"][-1]
        row["timing"] = {"extract": {"request_ms": 1}}
        row["date"]["value"] = "2026-12-20T14:00"
        change = comparison([row], old)["changes"][0]
        self.assertEqual(change["field"], "deadline")
        self.assertTrue(change["was_correct"])
        self.assertFalse(change["is_correct"])
