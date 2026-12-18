import io
import json
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

from scripts import evaluate_046 as runner


class Routes(unittest.TestCase):
    def setUp(self):
        temp = self.enterContext(tempfile.TemporaryDirectory())
        self.path = Path(temp)
        self.enterContext(redirect_stdout(io.StringIO()))
        self.enterContext(patch("sqlite3.connect", side_effect=AssertionError))

    def test_replay_arms(self):
        with patch.object(runner.agent, "available", side_effect=AssertionError):
            run, _ = runner.run(folder=self.path)
        self.assertEqual(run["calls"], 0)
        self.assertEqual(run["summary"]["timing"], {})
        self.assertEqual(run["summary"]["selected"], 7)
        for key in ("keyword", "hybrid", "selective"):
            scores = run["summary"]["actions"]
            self.assertEqual(scores[key]["missed"], 3)
            self.assertEqual(scores[key + "_common"]["matches"], 12)
            self.assertEqual(
                scores[key + "_confirmed"],
                {
                    "matches": 14,
                    "invalid": 0,
                    "missed": 0,
                    "false_positive": 0,
                    "total": 14,
                },
            )
            info = run["summary"]["by_path"][key]
            self.assertEqual(info["fields"]["topics"], 20)
            self.assertEqual(info["dates"], {"matches": 13, "wrong": 0, "safe": 6})
        self.assertNotIn("age_range", runner.answered("R02", {}))

    @patch.object(runner.agent, "available", return_value=runner.fixtures()[1]["digest"])
    def test_selective_live(self, _):
        from nextmove import local_model

        data, old = runner.fixtures()
        lookup = {
            runner.source(o): r["extract"]["diagnostics"]["raw"]
            for o, r in zip(data["notices"], old["rows"])
        }

        def stub(endpoint, body):
            self.assertEqual(endpoint, "/api/chat")
            raw = lookup[body["messages"][-1]["content"]]
            return {
                "done": True,
                "model": "qwen3:4b",
                "message": {"content": json.dumps(raw)},
                "total_duration": 75000000,
            }

        with patch.object(local_model, "request", side_effect=stub) as send:
            run, path = runner.run(True, self.path, selective=True)
        self.assertEqual(send.call_count, 7)
        self.assertEqual(run, json.loads(path.read_bytes()))
        self.assertNotIn("hybrid", run["summary"]["actions"])
        self.assertNotIn("model", run["summary"]["actions"])
        self.assertEqual(run["summary"]["timing"]["extract"]["total_ms"]["mean"], 75)
        for row in run["rows"]:
            self.assertEqual("extract_hash" in row, bool(row["route"]))
            self.assertNotIn("review_hash", row)
        self.assertGreater(run["elapsed_ms"], 0)

    @patch.object(runner.agent, "available", return_value=runner.fixtures()[1]["digest"])
    def test_timeout(self, _):
        from nextmove import local_model

        with (
            patch.object(local_model, "request", side_effect=TimeoutError),
            self.assertRaises(TimeoutError),
        ):
            runner.run(True, self.path)
        run = json.loads(next(self.path.glob("*.json")).read_bytes())
        self.assertFalse(run["complete"])
        self.assertIn("finished", run)
        self.assertEqual(run["calls"], 1)
        self.assertEqual(run["rows"][0]["timing"]["extract"]["error"], "TimeoutError")
