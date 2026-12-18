import io
import json
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

from scripts import evaluate_049 as ex


class EvidenceExperiment(unittest.TestCase):
    def setUp(self):
        from nextmove import local_model

        self.folder = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(redirect_stdout(io.StringIO()))
        self.enterContext(patch("socket.socket.connect", side_effect=AssertionError))
        self.enterContext(patch("sqlite3.connect", side_effect=AssertionError))
        cases, ref = ex.prior.inputs()
        self.sources = [cases[k]["item"]["source"] for k in ex.TARGETS]
        self.available = self.enterContext(
            patch.object(ex.prior.base.agent, "available", return_value=ref["digest"])
        )
        self.send = self.enterContext(
            patch.object(local_model, "request", side_effect=self.reply)
        )

    def reply(self, endpoint, body):
        self.assertEqual(endpoint, "/api/chat")
        source = self.sources[self.send.call_count - 1]
        self.assertEqual(body, ex.search.payload(source))
        draft = [
            {"topic": k, "quote": v} for k, v in ex.clarify.matches(source).items()
        ]
        draft.append({"topic": "proof", "quote": "원문에 없는 인용"})
        return {
            "model": "qwen3:4b",
            "done": True,
            "eval_count": 10,
            "message": {"content": json.dumps({"candidates": draft})},
        }

    def test_offline(self):
        d, path = ex.run(folder=self.folder)
        self.assertTrue(path.name.startswith("EVIDENCE_CHECK_"))
        self.assertEqual(
            d["summary"]["rule"], {"exact": 5, "matched": 8, "missing": 0, "extra": 0}
        )
        self.assertEqual(d["calls"], 0)
        self.available.assert_not_called()
        self.send.assert_not_called()

    def test_bounded(self):
        d, path = ex.run(folder=self.folder, live=True)
        self.assertEqual(json.loads(path.read_bytes()), d)
        self.assertTrue(d["complete"])
        self.assertEqual((d["calls"], self.send.call_count), (5, 5))
        self.assertEqual(d["summary"]["rejected"], 5)
        self.assertEqual(d["summary"]["timing"]["eval_count"], 50)
        self.assertEqual(d["summary"]["new_matches"], 0)
        self.assertEqual(d["summary"]["combined"]["matched"], 8)
        with self.assertRaises(ValueError):
            ex.summarize(d["rows"][1:], True)

    def test_no_retry(self):
        self.send.side_effect = TimeoutError
        with self.assertRaises(TimeoutError):
            ex.run(folder=self.folder, live=True)
        d = json.loads(next(self.folder.glob("*.json")).read_bytes())
        self.assertFalse(d["complete"])
        self.assertNotIn("summary", d)
        self.assertEqual(d["calls"], 1)

    def test_input_and_model_mismatch(self):
        with patch.object(ex, "REQUESTS", "changed"), self.assertRaises(ValueError):
            ex.run(folder=self.folder, live=True)
        self.available.return_value = None
        with self.assertRaises(RuntimeError):
            ex.run(folder=self.folder, live=True)
        self.send.assert_not_called()
