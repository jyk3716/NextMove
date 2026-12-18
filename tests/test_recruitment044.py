import io, json, unittest, tempfile
from pathlib import Path
from unittest.mock import patch
from contextlib import redirect_stdout
from scripts import evaluate_046 as runner
from nextmove import local_model


class Regression(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name)
        self.enterContext(redirect_stdout(io.StringIO()))
        self.enterContext(patch("sqlite3.connect", side_effect=AssertionError))

    @patch.object(runner.agent, "available", side_effect=AssertionError)
    def test_replay(self, _):
        out, path = runner.run(folder=self.folder)
        self.assertEqual(json.loads(path.read_bytes()), out)
        self.assertEqual((out["calls"], out["mode"]), (0, "replay"))
        stats = out["summary"]
        self.assertEqual(
            (stats["deadlines"], stats["wrong_date"], stats["safe"]), (13, 0, 6)
        )
        self.assertNotIn("model", stats["actions"])
        self.assertEqual(stats["actions"]["manual"]["matches"], 10)
        self.assertEqual(stats["actions"]["manual_extra"]["matches"], 14)
        self.assertEqual(
            stats["actions"]["hybrid"],
            dict(total=14, matches=9, invalid=0, false_positive=0, missed=3),
        )
        for row in out["rows"]:
            if not row["end"]:
                self.assertNotIn("hybrid", row)

    @patch.object(runner.agent, "available", return_value=runner.fixtures()[1]["digest"])
    def test_transport(self, _):
        def stub(path, body):
            self.assertEqual(path, "/api/chat")
            self.assertEqual(body["options"]["num_ctx"], 6144)
            self.assertNotIn("expected", body["messages"][-1]["content"])
            obj = dict(proposed_action="DEFER", rationale="test", checklist=[])
            if "title" in body["format"]["properties"]:
                obj = dict(
                    kind="unknown",
                    title="",
                    org="",
                    eligibility_quote="",
                    deadline_quote="",
                    docs=[],
                    topics=[],
                    rules=[],
                )
            return dict(
                model="qwen3:4b", done=True, message=dict(content=json.dumps(obj))
            )

        with patch.object(local_model, "request", side_effect=stub) as send:
            out, path = runner.run(True, self.folder)
        self.assertEqual((send.call_count, out["calls"]), (34, 34))
        self.assertEqual(out["summary"]["actions"]["model"]["matches"], 5)
        self.assertTrue(out["complete"])
        self.assertTrue(all("review_hash" in r for r in out["rows"] if r["end"]))
        self.assertTrue(path.is_file())

    @patch.object(runner.agent, "available", side_effect=[runner.fixtures()[1]["digest"]] * 2 + ["b"])
    def test_stop_on_drift(self, _):
        sample = runner.fixtures()[1]["rows"][0]["extract"]["diagnostics"]["raw"]
        with patch.object(
            local_model,
            "request",
            return_value=dict(
                model="qwen3:4b", done=True, message=dict(content=json.dumps(sample))
            ),
        ) as send:
            with self.assertRaises(RuntimeError):
                runner.run(True, self.folder)
        record = json.loads(next(self.folder.glob("EVAL_*.json")).read_bytes())
        self.assertFalse(record["complete"])
        self.assertEqual(send.call_count, 1)
