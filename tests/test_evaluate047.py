import io
import json
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

from scripts import evaluate_047 as exp


class Experiment(unittest.TestCase):
    def setUp(self):
        from nextmove import local_model

        self.folder = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(redirect_stdout(io.StringIO()))
        self.enterContext(patch("sqlite3.connect", side_effect=AssertionError))
        self.enterContext(patch("socket.socket.connect", side_effect=AssertionError))
        self.cases, self.ref = exp.inputs()
        self.available = self.enterContext(
            patch.object(exp.base.agent, "available", return_value=self.ref["digest"])
        )
        self.send = self.enterContext(
            patch.object(local_model, "request", side_effect=self.reply)
        )

    def reply(self, endpoint, body):
        self.assertEqual(endpoint, "/api/chat")
        self.assertIn("proposed_action", body["format"]["properties"])
        n = self.send.call_count - 1
        k = exp.IDS[n % 6]
        ctx = {"A": 4096, "B": 6144}["ABBA"[n // 6]]
        self.assertEqual(body["options"]["num_ctx"], ctx)
        self.assertEqual(
            exp.signature(exp.control.with_context(body, 4096)),
            self.ref["review_hashes"][k],
        )
        action = "SILENT" if n != 0 else "RECOMMEND"
        return {
            "model": "qwen3:4b",
            "done": True,
            "done_reason": "stop",
            "message": {
                "content": json.dumps(
                    {
                        "proposed_action": action,
                        "rationale": "불충족 1개(학과 제한)",
                        "checklist": [],
                    }
                )
            },
        }

    def test_plan_without_local_files(self):
        (self.folder / "EVAL_other.json").write_text("invalid", encoding="utf8")
        report, path = exp.run(folder=self.folder)
        self.assertTrue(path.name.startswith("GUARD_CHECK_"))
        self.assertEqual(report["replay"], {})
        self.assertEqual(report["calls"], 0)
        self.assertEqual(len(report["schedule"]), 24)
        self.send.assert_not_called()
        self.available.assert_not_called()

    def test_replay_only_exact_pinned_file(self):
        rows = []
        for k, case in self.cases.items():
            item = case["item"]
            rows.append(
                {
                    "id": k,
                    "manual_extra": item["decision"],
                    "checks": item["checks"],
                    "proposal": {
                        "action": "SILENT",
                        "rationale": "확정된 불충족 항목이 1개(학과 제한)",
                    },
                }
            )
        path = self.folder / "EVAL_run.json"
        path.write_text(
            json.dumps(
                {"complete": True, "mode": "local_qwen", "calls": 34, "rows": rows}
            ),
            encoding="utf8",
        )
        ref = {**self.ref, "result_sha256": exp.base.sha(path)}
        snap = exp.replay(self.folder, self.cases, ref)
        self.assertEqual(snap["E14"]["summary"]["matches"], 6)
        self.assertEqual(snap["E14"]["summary"]["total"], 14)
        self.assertEqual(snap["E14"]["summary"]["policy_matches"], 14)
        path.write_bytes(path.read_bytes() + b" ")
        self.assertEqual(exp.replay(self.folder, self.cases, ref), {})
        self.send.assert_not_called()

    def test_bounded_review_only(self):
        report, path = exp.run(live=True, folder=self.folder)
        self.assertEqual(json.loads(path.read_bytes()), report)
        self.assertTrue(report["complete"])
        self.assertEqual((self.send.call_count, report["calls"]), (24, 24))
        stats = report["summary"]
        self.assertEqual(stats["A"]["changed"]["action"], ["R08"])
        self.assertEqual(stats["B"]["changed"]["action"], [])
        self.assertEqual(stats["between"]["1"]["action"], ["R08"])
        self.assertEqual(stats["A"]["false_positive"], 1)
        self.assertEqual(stats["B"]["false_positive"], 0)
        self.assertEqual(stats["A"]["total"], 12)
        with self.assertRaises(ValueError):
            exp.compare(report["rows"][:-1])

    def test_stop_on_timeout(self):
        self.send.side_effect = TimeoutError
        with self.assertRaises(TimeoutError):
            exp.run(live=True, folder=self.folder)
        saved = json.loads(next(self.folder.glob("GUARD_*.json")).read_bytes())
        self.assertFalse(saved["complete"])
        self.assertEqual(saved["calls"], 1)
        self.assertNotIn("summary", saved)

    def test_no_call_on_drift(self):
        with (
            patch.object(exp.base.agent, "LOCAL_PROMPT", "changed"),
            self.assertRaises(ValueError),
        ):
            exp.run(live=True, folder=self.folder)
        self.send.assert_not_called()
        self.available.return_value = "changed"
        with self.assertRaises(RuntimeError):
            exp.run(live=True, folder=self.folder)
        self.send.assert_not_called()
