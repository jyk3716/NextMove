import io
import json
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

from scripts import evaluate_048 as ex


class PairedReview(unittest.TestCase):
    def setUp(self):
        from nextmove import local_model

        self.folder = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.cases, self.ref = ex.prior.inputs()
        self.enterContext(redirect_stdout(io.StringIO()))
        self.enterContext(patch("sqlite3.connect", side_effect=AssertionError))
        self.enterContext(patch("socket.socket.connect", side_effect=AssertionError))
        self.available = self.enterContext(
            patch.object(ex.base.agent, "available", return_value=self.ref["digest"])
        )
        self.send = self.enterContext(
            patch.object(local_model, "request", side_effect=self.reply)
        )

    def reply(self, endpoint, body):
        i = self.send.call_count - 1
        self.assertEqual(endpoint, "/api/chat")
        self.assertEqual(body["options"], ex.OPTIONS)
        arm = "ABBA"[i % 4]
        key = f"R{i // 2 + 1:02}"
        case = self.cases[key]
        item = case["item"]
        self.assertNotIn("expected", body["messages"][-1]["content"])
        self.assertEqual("reason_code" in body["format"]["properties"], arm == "B")
        proposal = {
            "proposed_action": item["decision"],
            "checklist": [doc + " 준비" for doc in item["docs"]]
            if item["artifact"]
            else [],
        }
        if arm == "A":
            self.assertEqual(
                ex.control.baseline_hash(body, "review"), case["review_hash"]
            )
            proposal.update(rationale="미확인 0개")
            if key == "R11":
                proposal["proposed_action"] = "RECOMMEND"
        else:
            proposal.update(
                ex.structured.facts(item, case["profile"]), reason_code=item["reason"]
            )
        return {
            "model": "qwen3:4b",
            "done": True,
            "done_reason": "stop",
            "eval_count": 21,
            "message": {"content": json.dumps(proposal)},
        }

    def test_plan_and_no_reference(self):
        report, path = ex.run(folder=self.folder)
        self.assertTrue(path.name.startswith("STRUCT_CHECK_"))
        self.assertEqual(report["audit"], {})
        self.assertEqual(report["calls"], 0)
        self.assertEqual(len(report["schedule"]), 28)
        self.available.assert_not_called()
        self.send.assert_not_called()

    def test_pairs(self):
        report, path = ex.run(live=True, folder=self.folder)
        self.assertEqual(json.loads(path.read_bytes()), report)
        self.assertTrue(report["complete"])
        self.assertEqual((self.send.call_count, report["calls"]), (28, 28))
        summary = report["summary"]
        self.assertEqual(summary["changes"], {"improved": ["R11"], "regressed": []})
        self.assertEqual(summary["B"]["evidence_exact"], 14)
        self.assertEqual(summary["B"]["timing"]["eval_count"], 294)
        self.assertTrue(summary["criteria_met"])
        rows = report["rows"]
        rows[1]["result"]["guard"]["blocked"] = True
        self.assertFalse(ex.summarize(rows, self.cases)["criteria_met"])
        with self.assertRaises(ValueError):
            ex.summarize(rows[::-1], self.cases)
        with self.assertRaises(ValueError):
            ex.summarize(rows[:-1], self.cases)

    def test_timeout_stops_without_retry(self):
        self.send.side_effect = TimeoutError
        with self.assertRaises(TimeoutError):
            ex.run(live=True, folder=self.folder)
        report = json.loads(next(self.folder.glob("STRUCT_*.json")).read_bytes())
        self.assertFalse(report["complete"])
        self.assertEqual(report["calls"], 1)
        self.assertNotIn("summary", report)

    def test_drift_before_generation(self):
        with patch.object(ex, "B_HASH", "changed"), self.assertRaises(ValueError):
            ex.run(live=True, folder=self.folder)
        self.send.assert_not_called()
        self.available.return_value = None
        with self.assertRaises(RuntimeError):
            ex.run(live=True, folder=self.folder)
        self.send.assert_not_called()

    def test_replay_audit_distinguishes_ambiguous_and_errors(self):
        rows = []
        for key in self.cases:
            rows.append(
                {
                    "id": key,
                    "result": {
                        "correct": key != "R11",
                        "guard": {"blocked": key in {"R02", "R08", "R09"}},
                    },
                }
            )
        result = ex.audit_guard.audit(rows, self.cases, "E14")
        self.assertEqual(result["ambiguous"], ["R12"])
        self.assertEqual(result["blocked_clean"], ["R02"])
        self.assertEqual(result["blocked_checklist"], ["R02"])
        self.assertEqual(result["wrong_pass"], ["R10", "R11"])
