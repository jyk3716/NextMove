import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from scripts.checks import poster_vision as experiment, vision_score
from service import poster_vision as vision


class VisionCheck(unittest.TestCase):
    def test_same_input_no_answers(self):
        raw = b"\xff\xd8\xffabc"
        a, b = [vision.payload(raw, model) for model in vision.MODELS]
        self.assertNotEqual(a.pop("model"), b.pop("model"))
        self.assertEqual(a, b)
        self.assertEqual(list(a["messages"][0]), ["role", "content", "images"])
        self.assertNotIn("경진대회", vision.PROMPT)
        self.assertFalse(a["think"])
        for data, name in [(raw, "other"), (b"html", vision.MODELS[0])]:
            with self.assertRaises(ValueError):
                vision.payload(data, name)

    def test_partial_or_different_is_rejected(self):
        model = vision.MODELS[0]
        result = dict(model=model, done=True, done_reason="stop", message=dict(content="  모집  "))
        self.assertEqual(vision.content(result, model), "모집")
        for change in (dict(done_reason="length"), dict(done=False), dict(model="other"), dict(message={})):
            with self.assertRaises(ValueError):
                vision.content(dict(result, **change), model)

    def test_local_ledger(self):
        model = vision.MODELS[0]
        entries = [("0001", b"\xff\xd8\xfftest")]
        def fake(path, data=None, **kwargs):
            if path == "version":
                return {"version":"0.40.24"}
            if path == "tags":
                return {"models":[dict(name=model, digest="test")]}
            if path == "show":
                return {"capabilities":["vision"]}
            if path == "chat":
                return dict(model=model, done=True, done_reason="stop", message=dict(content="공개 모집"))
            raise AssertionError(path)
        with tempfile.TemporaryDirectory() as tmp, patch.object(experiment, "OUT", Path(tmp)), \
                patch.object(experiment, "samples", return_value=entries), \
                patch.object(vision, "request", side_effect=fake) as req:
            experiment.run(None, model, 0)
            experiment.run(None, model, 0)
            self.assertEqual(sum(c.args[0] == "chat" for c in req.call_args_list), 1)
            folder = Path(tmp)/model.replace(":", "-")
            self.assertTrue(vision_score.verify(folder, model, entries)[1]["complete"])
            path = folder / "0001.json"
            obj = json.loads(path.read_text(encoding="utf8"))
            obj["text"] = "수정"
            path.write_text(json.dumps(obj), encoding="utf8")
            with self.assertRaises(ValueError):
                vision_score.verify(folder, model, entries)
            path.unlink()
            with self.assertRaises(FileExistsError):
                experiment.run(None, model, 0)
            self.assertEqual(sum(c.args[0] == "chat" for c in req.call_args_list), 1)
