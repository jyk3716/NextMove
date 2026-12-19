import io
import json
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

from scripts import evaluate_052 as ex


class Replay(unittest.TestCase):
    def setUp(self):
        self.folder = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(redirect_stdout(io.StringIO()))
        self.enterContext(patch("socket.socket.connect", side_effect=AssertionError))
        self.enterContext(patch("sqlite3.connect", side_effect=AssertionError))

    def test_missing_or_modified_reference_never_yields_partial_score(self):
        with self.assertRaises(ValueError):
            ex.run(reference_dir=self.folder, folder=self.folder)
        name = next(iter(ex.REFERENCES.values()))[0]
        (self.folder / (name + "(1).json")).write_text("{}")
        with self.assertRaises(ValueError):
            ex.run(reference_dir=self.folder, folder=self.folder)
        self.assertFalse(list(self.folder.glob("CITATIONS*")))

    def test_scope_recovery_and_audit(self):
        row = {
            "id": "T",
            "source": "전국 대학생 누구나\n최소 6개월 근무",
            "anchors": {"schedule": "6개월 근무"},
            "rule_hits": {"schedule": "최소 6개월 근무"},
            "title": "예시",
            "candidates": [
                {"topic": "school_scope", "quote": "전국 대학생 누구나"},
                {"topic": "schedule", "quote": "최소 6 개월 근무"},
            ],
        }
        model = "qwen3.5:4b"
        ex.prior.measure(row, {**ex.prior.reconstruct(row), "model": model}, model)
        out = ex.compare(row, model)
        s = ex.summary([out])
        self.assertEqual(s["before"]["extra"], 1)
        self.assertEqual(s["after"]["extra"], 0)
        self.assertEqual(s["gained"], ["T/schedule"])
        self.assertFalse(s["lost"])
        self.assertEqual(out["candidates"][1]["span"], "최소 6개월 근무")
        self.assertEqual(out["candidates"][1]["before"], "not_in_source")
        row["candidates"][1]["status"] = "accepted"
        with self.assertRaises(ValueError):
            ex.compare(row, model)

    def test_report_uses_both_streams_without_network(self):
        pins = {}
        for model, (stem, _) in ex.REFERENCES.items():
            d, _ = ex.prior.run(folder=self.folder)
            d.update(
                mode="live",
                experiment="E23",
                model=model,
                calls=20,
                limit=20,
                trial_sha256=ex.sha256(
                    (ex.base.ROOT / "scripts/model_trial_051.py").read_bytes()
                ).hexdigest(),
            )
            for r in d["rows"]:
                r["request_hash"] = ex.signature(
                    {**ex.evidence_search.payload(r["source"]), "model": model}
                )
                r["candidates"] = []
                ex.prior.measure(r, {**ex.prior.reconstruct(r), "model": model}, model)
            raw = json.dumps(d).encode()
            (self.folder / (stem + "(1).json")).write_bytes(raw)
            pins[model] = (stem, ex.sha256(raw).hexdigest())
        with patch.object(ex, "REFERENCES", pins):
            report, path = ex.run(reference_dir=self.folder, folder=self.folder)
        self.assertEqual([len(r["rows"]) for r in report["runs"]], [20, 20])
        self.assertEqual(report, json.loads(path.read_bytes()))
        self.assertEqual(report["calls"], 0)
        self.assertTrue(report["complete"])
