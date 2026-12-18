"""No Ollama connection, model download or personal DB."""

import io
import json
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

sys.path.insert(
    0, str(Path(__file__).resolve().parents[1] / "evaluation" / "experiments")
)
import context_046 as exp
from nextmove import local_model


class ContextExperiment(unittest.TestCase):
    def setUp(self):
        self.folder = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(redirect_stdout(io.StringIO()))
        self.enterContext(patch("sqlite3.connect", side_effect=AssertionError))
        self.cases, self.digest = exp.inputs()
        self.available = self.enterContext(
            patch.object(exp.base.agent, "available", return_value=self.digest)
        )
        self.by_hash = {
            case[stage + "_hash"]: (k, stage)
            for k, case in self.cases.items()
            for stage in exp.STAGES
        }
        self.observed = []
        self.send = self.enterContext(
            patch.object(local_model, "request", side_effect=self.stub)
        )

    def stub(self, endpoint, body):
        self.assertEqual(endpoint, "/api/chat")
        stage = "extract" if "title" in body["format"]["properties"] else "review"
        ctx = body["options"]["num_ctx"]
        canonical = exp.with_context(body, 6144 if stage == "extract" else 4096)
        k, expected_stage = self.by_hash[exp.signature(canonical)]
        self.assertEqual(stage, expected_stage)
        self.observed.append((k, stage, ctx))
        if stage == "extract":
            output = self.cases[k]["sample"]
        else:
            output = {
                "proposed_action": "RECOMMEND" if ctx == 6144 else "DEFER",
                "checklist": [],
                "rationale": "모의 응답",
            }
        return {
            "model": "qwen3:4b",
            "done": True,
            "done_reason": "stop",
            "message": {"content": json.dumps(output)},
            "load_duration": 2000000,
            "prompt_eval_duration": 3000000,
            "eval_duration": 4000000,
            "eval_count": 10,
            "total_duration": 10000000,
        }

    def read(self):
        return json.loads(next(self.folder.glob("*.json")).read_bytes())

    def test_relocated_engine_still_rejects_changed_source(self):
        with patch.object(exp.base, "SOURCE_FILES", exp.base.SOURCE_FILES[1:]):
            with self.assertRaisesRegex(ValueError, "소스"):
                exp.inputs()

    def test_offline_and_order(self):
        plan, path = exp.run(folder=self.folder)
        self.assertTrue(path.name.startswith("CTX_PLAN_"))
        self.assertEqual(plan, self.read())
        self.assertEqual((plan["calls"], len(plan["schedule"])), (0, 24))
        self.assertNotIn("summary", plan)
        for order in ("AAAB", "ABC", "ABCDX", ""):
            with self.assertRaises(ValueError):
                exp.run(order=order, live=True, folder=self.folder)
        self.send.assert_not_called()
        self.available.assert_not_called()

    def test_controlled_requests(self):
        report, path = exp.run(live=True, order="DCBA", folder=self.folder)
        self.assertEqual(report, self.read())
        self.assertTrue(report["complete"])
        self.assertEqual((report["calls"], self.send.call_count), (24, 24))
        self.assertFalse(path.name.startswith("CTX_PLAN_"))
        ids = ("R03", "R07", "R11")
        for i, label in enumerate("DCBA"):
            review_ctx = 6144 if label in "BD" else 4096
            expected = [
                (k, s, 6144 if s == "extract" else review_ctx)
                for k in ids
                for s in ("extract", "review")
            ]
            if label in "CD":
                expected = expected[::2] + expected[1::2]
            self.assertEqual(self.observed[6 * i : 6 * i + 6], expected)
        summary = report["summary"]
        for label, group in summary["conditions"].items():
            self.assertEqual(
                group["ctx_switches_within"], {"A": 5, "B": 0, "C": 1, "D": 0}[label]
            )
            self.assertEqual(group["all"]["load_ms"], 12)
            self.assertEqual(group["without_first"]["load_ms"], 10)
            self.assertEqual(group["extract"]["eval_count"], 30)
            self.assertIsNone(group["review"]["prompt_eval_count"])
            self.assertEqual(group["deadline_matches"], 3)
        self.assertEqual(len(summary["changes_vs_A"]), 6)
        self.assertEqual({r["condition"] for r in summary["changes_vs_A"]}, {"B", "D"})
        self.assertTrue(all(r["stage"] == "review" for r in summary["changes_vs_A"]))
        for row in report["rows"]:
            row["timing"]["request_ms"] = {"A": 8, "B": 6, "C": 5, "D": 4}[
                row["condition"]
            ]
        deltas = exp.summarize(report["rows"], "DCBA")["deltas"]
        self.assertEqual(
            {k: v["request_ms"] for k, v in deltas["all"].items()},
            {"B-A": -12, "D-C": -6, "C-A": -18, "D-B": -12, "interaction": 6},
        )
        self.assertIsNone(deltas["all"]["interaction"]["prompt_eval_count"])
        self.assertEqual(deltas["without_first"]["B-A"]["request_ms"], -10)
        with self.assertRaises(ValueError):
            exp.summarize(report["rows"][:-1], "DCBA")

    def test_preflight_blocks_changed_input(self):
        with (
            patch.object(exp.base.agent, "LOCAL_PROMPT", "changed"),
            self.assertRaisesRegex(ValueError, "E14"),
        ):
            exp.run(live=True, folder=self.folder)
        self.send.assert_not_called()
        self.assertFalse(self.read()["complete"])

    def test_model_drift(self):
        self.available.side_effect = [self.digest, self.digest, "changed"]
        with self.assertRaisesRegex(RuntimeError, "해시"):
            exp.run(live=True, folder=self.folder)
        self.assertEqual(self.send.call_count, 1)
        state = self.read()
        self.assertFalse(state["complete"])
        self.assertNotIn("summary", state)

    def test_truncation(self):
        def truncated(endpoint, body):
            return {**self.stub(endpoint, body), "done_reason": "length"}

        self.send.side_effect = truncated
        with self.assertRaisesRegex(RuntimeError, "잘림"):
            exp.run(live=True, folder=self.folder)
        self.assertEqual(self.read()["calls"], 1)
        self.assertFalse(self.read()["complete"])

    def test_timeout(self):
        self.send.side_effect = TimeoutError
        with self.assertRaises(TimeoutError):
            exp.run(live=True, folder=self.folder)
        state = self.read()
        self.assertEqual(state["error"], "TimeoutError")
        self.assertIn("request_ms", state["rows"][0]["timing"])
        self.assertEqual(self.send.call_count, 1)
        self.assertFalse(state["complete"])
