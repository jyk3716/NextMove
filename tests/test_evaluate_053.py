import io
import json
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

from scripts import evaluate_053 as ex
from service import evidence_search


class Holdout(unittest.TestCase):
    def setUp(self):
        self.folder = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(redirect_stdout(io.StringIO()))
        self.enterContext(patch("socket.socket.connect", side_effect=AssertionError))
        self.enterContext(patch("sqlite3.connect", side_effect=AssertionError))
        self.lock, self.data, _ = ex.fixtures()

    def test_offline(self):
        report, path = ex.run(folder=self.folder)
        self.assertEqual(report, json.loads(path.read_bytes()))
        self.assertTrue(report["complete"])
        self.assertEqual(report["engine_version"], "0.5.2")
        self.assertEqual(report["dataset_version"], "1.2.0")
        self.assertEqual(report["calls"], 0)
        s = report["summary"]
        self.assertNotIn("model", s)
        self.assertEqual(s["targets"], 27)
        self.assertEqual(
            [
                s["rule"][k]
                for k in ("matched", "missing", "extra", "exact", "anchor", "both")
            ],
            [15, 12, 2, 10, 14, 8],
        )
        self.assertEqual(s["policy"]["false_recommend"], ["C19"])
        self.assertEqual(
            set(report["rows"][12]["anchors"]), {"residence", "school_scope"}
        )
        self.assertEqual(report["rows"][12]["logic"], "대안")

    def test_locks_before_requests(self):
        for key in ("ENGINE", "DATASET", "REQUESTS"):
            with patch.object(ex, key, "0" * 64), self.assertRaises(ValueError):
                ex.run(folder=self.folder, model=ex.MODELS[0])
        with self.assertRaises(ValueError):
            ex.run(folder=self.folder, model="qwen3.5:9b")
        self.assertFalse(list(self.folder.iterdir()))

    def test_modified_input(self):
        for f in ex.DATA.glob("*.json"):
            (self.folder / f.name).write_bytes(f.read_bytes())
        for name in ("notices", "expected", "profile"):
            path = self.folder / (name + ".json")
            original = path.read_bytes()
            path.write_bytes(original + b" ")
            with patch.object(ex, "DATA", self.folder), self.assertRaises(ValueError):
                ex.fixtures()
            path.write_bytes(original)

    def test_both_models(self):
        from nextmove import local_model

        baseline = ex.run(folder=self.folder)[0]
        for model in ex.MODELS:
            calls = []

            def respond(endpoint, body=None, *, model=model, calls=calls):
                if endpoint == "/api/tags":
                    return {
                        "models": [
                            {"name": model, "digest": self.lock["models"][model]}
                        ]
                    }
                self.assertEqual(endpoint, "/api/chat")
                src = self.data["notices"][len(calls)]["source"]
                self.assertEqual(body, {**evidence_search.payload(src), "model": model})
                calls.append(src)
                candidates = {
                    1: [{"topic": "school_scope", "quote": src}],
                    3: [{"topic": "school_scope", "quote": src}],
                    4: [{"topic": "school_scope", "quote": "원문에 없는 인용"}],
                    14: [
                        {
                            "topic": "school_scope",
                            "quote": "경기도 소재 대학(교) 재학·휴학생",
                        }
                    ],
                }.get(len(calls), [])
                return {
                    "model": model,
                    "done": True,
                    "message": {"content": json.dumps({"candidates": candidates})},
                    "eval_duration": 10000000,
                }

            with patch.object(local_model, "request", side_effect=respond):
                r, path = ex.run(folder=self.folder, model=model)
            self.assertEqual(json.loads(path.read_bytes()), r)
            self.assertEqual(len(calls), 20)
            self.assertTrue(r["complete"])
            self.assertEqual(r["summary"]["timing"]["eval_ms"]["total"], 200)
            self.assertNotIn("load_ms", r["summary"]["timing"])
            self.assertEqual(r["summary"]["policy"], baseline["summary"]["policy"])
            self.assertEqual(r["rows"][0]["new_matches"], ["school_scope"])
            self.assertEqual(r["rows"][3]["lost"], ["school_scope"])
            self.assertEqual(
                r["rows"][13]["model_coverage"]["school_scope"],
                {"anchor": True, "qualifier": False},
            )
            self.assertEqual(r["summary"]["combined"]["matched"], 17)
            self.assertEqual(evidence_search.payload("test")["model"], "qwen3:4b")

    def test_shared_budget(self):
        first = self.folder / "GENERALIZATION_LIVE_1.json"
        second = self.folder / "GENERALIZATION_LIVE_2.json"
        model, other = ex.MODELS
        ex.reserve_trial(first, model)
        with self.assertRaises(RuntimeError):
            ex.reserve_trial(second, model)
        ex.reserve_trial(second, other)
        moved = self.folder / "moved"
        moved.mkdir()
        (moved / first.name).write_text(json.dumps({"model": model, "calls": 1}))
        with self.assertRaises(RuntimeError):
            ex.reserve_trial(moved / second.name, model)

    def test_abort(self):
        from nextmove import local_model

        model = ex.MODELS[0]
        good = {"models": [{"name": model, "digest": self.lock["models"][model]}]}
        bad = {"models": [{"name": model, "digest": "a" * 64}]}
        reply = {
            "model": model,
            "done": True,
            "message": {"content": '{"candidates":[]}'},
        }
        for i, (responses, count) in enumerate(
            [
                ([bad], 0),
                ([good, TimeoutError()], 1),
                ([good, dict(reply, done=False)], 1),
                ([good, reply, bad], 1),
                ([good, reply] * 20 + [bad], 20),
            ]
        ):
            folder = self.folder / str(i)
            with (
                patch.object(local_model, "request", side_effect=responses),
                self.assertRaises((ValueError, RuntimeError, TimeoutError)),
            ):
                ex.run(folder=folder, model=model)
            r = json.loads(next(folder.glob("*.json")).read_bytes())
            self.assertFalse(r["complete"])
            self.assertEqual(r["calls"], count)
            self.assertNotIn("summary", r)
