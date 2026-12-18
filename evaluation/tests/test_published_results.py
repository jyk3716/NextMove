"""Cross-check the saved local run without a model or a personal database."""

import unittest

import assess_eval as evaluation
from baseline import META, REFERENCE, ROOT, read


class PublishedResults(unittest.TestCase):
    def test_qwen_reference(self):
        run = read(REFERENCE / "qwen3-4b.json")
        self.assertTrue(run["complete"])
        self.assertEqual(run["mode"], "local_qwen")
        self.assertEqual({k: run[k] for k in META}, META)
        rows = run["rows"]
        obs, ann, truth, _, profile = evaluation.datasets()
        self.assertEqual([r["id"] for r in rows], [o["id"] for o in obs])
        for o, r in zip(obs, rows):
            k = r["id"]
            self.assertEqual(r["scores"], evaluation.field_scores(r["extract"], ann[k]))
            self.assertEqual(r["expected"], truth[k]["action"])
            self.assertEqual(r["review_planned"], bool(ann[k]["confirmed_end"]))
            if r["review_planned"]:
                self.assertEqual(r["action_ok"], r["proposal"]["action"] == r["expected"])
                self.assertEqual(r["projected"], evaluation.project(o, ann[k], r["extract"], profile))
        self.assertEqual(evaluation.live_summary(rows), run["summary"])

    def test_controlled_runs(self):
        for name, hits, count in [("compare", 6, 8), ("clock_min", 12, 12), ("clock_sec", 16, 16)]:
            with self.subTest(name=name):
                rows = read(ROOT / "experiments" / (name + ".json"))["rows"]
                self.assertEqual(len(rows), count)
                self.assertEqual(sum(r["model_action"] == r["expected"] for r in rows), hits)
