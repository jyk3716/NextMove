import io
import json
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

from scripts import evaluate_051 as ex
from service import evidence_search


class Regression(unittest.TestCase):
    def setUp(self):
        self.folder = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(redirect_stdout(io.StringIO()))
        self.enterContext(patch("socket.socket.connect", side_effect=AssertionError))
        self.enterContext(patch("sqlite3.connect", side_effect=AssertionError))

    def test_regression_without_files(self):
        r, path = ex.run(folder=self.folder)
        self.assertEqual(r, json.loads(path.read_bytes()))
        self.assertTrue(r["complete"])
        self.assertEqual(r["calls"], 0)
        self.assertEqual(
            r["summary"]["old_rule"], {"matched": 21, "extra": 3, "exact": 13}
        )
        self.assertEqual(r["summary"]["rule"], {"matched": 26, "extra": 0, "exact": 20})
        self.assertEqual(r["summary"]["policy"], {"correct": 20, "false_recommend": []})
        self.assertNotIn("model", r["summary"])
        (self.folder / ex.REFERENCE).write_text("{}")
        with self.assertRaises(ValueError):
            ex.run(folder=self.folder)

    def test_model_only_change(self):
        from nextmove import local_model

        model = "qwen3.5:4b"
        requested = []
        notices = ex.baseline.fixtures()[1]["notices"]

        def respond(endpoint, body=None):
            if endpoint == "/api/tags":
                return {"models": [{"name": model, "digest": "a" * 64}]}
            self.assertEqual(endpoint, "/api/chat")
            src = notices[len(requested)]["source"]
            self.assertEqual(body, {**evidence_search.payload(src), "model": model})
            requested.append(src)
            return {
                "model": model,
                "done": True,
                "message": {"content": '{"candidates":[]}'},
                "eval_duration": 10000000,
            }

        with patch.object(local_model, "request", side_effect=respond):
            r, path = ex.run(folder=self.folder, model=model)
        self.assertEqual(r, json.loads(path.read_bytes()))
        self.assertTrue(r["complete"])
        self.assertEqual(len(requested), 20)
        self.assertEqual(r["summary"]["timing"]["eval_ms"]["total"], 200)
        self.assertEqual(evidence_search.payload("test")["model"], "qwen3:4b")

    def test_local_only_and_abort(self):
        from nextmove import local_model

        model = "qwen3.5:9b"
        tag = {"name": model, "digest": "a" * 64}
        good = {"models": [tag]}
        reply = {
            "model": model,
            "done": True,
            "message": {"content": '{"candidates":[]}'},
        }
        for responses, calls in [
            ([{"models": [dict(tag, remote_host="remote")]}], 0),
            ([good, TimeoutError()], 1),
            ([good, dict(reply, model="qwen3:4b")], 1),
            ([good, reply, {"models": [dict(tag, digest="b" * 64)]}], 1),
        ]:
            with (
                patch.object(local_model, "request", side_effect=responses),
                self.assertRaises((RuntimeError, TimeoutError, ValueError)),
            ):
                ex.run(folder=self.folder, model=model)
            (path,) = self.folder.glob("*.json")
            r = json.loads(path.read_bytes())
            self.assertFalse(r["complete"])
            self.assertEqual(r["calls"], calls)
            self.assertNotIn("summary", r)
            path.unlink()
