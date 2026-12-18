import tempfile, json, io, unittest
from pathlib import Path
from unittest.mock import patch
from contextlib import redirect_stdout
from datetime import datetime, timedelta
import assess_eval as ar
from baseline import read, DATA


class TestEval(unittest.TestCase):
    def test_freeze(self):
        d = ar.offline()
        self.assertEqual(d, read(ar.REFERENCE / "offline.json"))
        self.assertEqual(d["summary"]["deadline"], [4, 14])
        self.assertEqual(d["summary"]["safe"], [6, 6])
        self.assertEqual(d["model_calls"], 0)
        self.assertEqual(d["summary"]["keyword_over"], [3, 11])
        self.assertEqual(d["summary"]["confirmed"], [10, 14])

    def test_separation(self):
        o, a, t, ui, p = ar.datasets()
        old = read(DATA / "notices.json")
        from baseline import APP

        seen = {x["url"] for x in read(APP / "tests" / "public_dates.json")}
        self.assertEqual(len({r["url"] for r in old}), 20)
        for r in o:
            self.assertNotIn(r["url"], seen)
            self.assertNotIn("action", r)
            self.assertNotIn("expected", a[r["id"]])
            self.assertTrue(0 < len(ar.source(r)) < 2400)

    def test_clock_boundary(self):
        o, a, t, ui, p = ar.datasets()
        for r in o:
            c = a[r["id"]]
            if not c["confirmed_end"]:
                continue
            end = datetime.fromisoformat(c["confirmed_end"]).replace(
                tzinfo=ar.board.KST
            )
            start = ar.evaluate(r, c, c, p, end - timedelta(seconds=1))
            stop = ar.evaluate(r, c, c, p, end)
            self.assertNotEqual(start["reason"], "CLOSED")
            self.assertEqual(stop["reason"], "CLOSED")
            self.assertEqual(stop["decision"], "SILENT")

    def test_controlled_transport(self):
        from nextmove import local_model

        def stub(path, body):
            self.assertEqual(path, "/api/chat")
            self.assertEqual(body["model"], "qwen3:4b")
            self.assertNotIn("expected", body["messages"][1]["content"])
            if "title" in body["format"]["properties"]:
                obj = dict(
                    title="",
                    org="",
                    deadline_quote="",
                    eligibility_quote="",
                    docs=[],
                    kind="unknown",
                    topics=[],
                    rules=[],
                )
            else:
                obj = dict(proposed_action="DEFER", rationale="mock", checklist=[])
            return dict(
                done=True, model="qwen3:4b", message=dict(content=json.dumps(obj))
            )

        with (
            tempfile.TemporaryDirectory() as tmp,
            patch("sqlite3.connect", side_effect=AssertionError),
            patch.object(ar.agent, "available", return_value="mock"),
            patch.object(local_model, "request", side_effect=stub) as send,
            redirect_stdout(io.StringIO()),
        ):
            run, path = ar.live(Path(tmp))
            self.assertEqual(send.call_count, 34)
            self.assertRegex(path.name, r"^EVAL_\d{8}_\d{6}_[a-f0-9]{8}\.json$")
            self.assertEqual({k: run[k] for k in ar.META}, ar.META)
            self.assertEqual(run["mode"], "local_qwen")
            self.assertTrue(run["complete"])
            self.assertEqual(read(path)["summary"]["reviews"], 14)
            self.assertEqual(run["summary"]["deadline_quote_accepted"], 0)
            self.assertEqual(run["summary"]["final_deadline_matches"], 4)
            self.assertEqual(run["summary"]["action_matches"], 5)

    def test_offline_no_queries(self):
        with (
            patch("sqlite3.connect", side_effect=AssertionError),
            patch.object(ar.agent, "available", side_effect=AssertionError),
        ):
            self.assertEqual(len(ar.offline()["rows"]), 20)

    def test_no_model(self):
        with (
            patch.object(ar.agent, "available", return_value=None),
            self.assertRaises(ValueError),
        ):
            ar.live()

    def test_independent_versions(self):
        from baseline import META, ZIP, SHA, digest

        self.assertEqual(META["version"], "0.4.3")
        self.assertEqual(META["engine_version"], "0.4.2")
        self.assertEqual(META["dataset_version"], "1.0.0")
        self.assertEqual(digest(ZIP), SHA)
        self.assertEqual(META["dataset_sha256"], digest(DATA / "manifest.json"))
        self.assertNotIn("browser.json", read(DATA / "manifest.json")["files"])

    def test_dataset_changes_blocked(self):
        import baseline, shutil

        with tempfile.TemporaryDirectory() as tmp:
            dst = Path(tmp) / "subset"
            shutil.copytree(DATA, dst)
            with patch.object(baseline, "DATA", dst):
                for name in ("profile.json", "manifest.json"):
                    p = dst / name
                    raw = p.read_bytes()
                    p.write_bytes(raw + b" ")
                    with self.assertRaisesRegex(ValueError, "변경 감지"):
                        ar.offline()
                    p.write_bytes(raw)

    def test_offline_export(self):
        import sys

        with (
            tempfile.TemporaryDirectory() as tmp,
            patch.object(sys, "argv", ["assess_eval.py"]),
            patch.object(
                ar, "new_result", lambda: __import__("baseline").new_result(Path(tmp))
            ),
            redirect_stdout(io.StringIO()),
        ):
            for _ in range(2):
                self.assertEqual(ar.main(), 0)
            files = list(Path(tmp).glob("EVAL_*.json"))
            self.assertEqual(len(files), 2)
            for path in files:
                d = read(path)
                self.assertEqual(d["mode"], "offline")
                self.assertTrue(d["complete"])
                self.assertEqual({k: d[k] for k in ar.META}, ar.META)
