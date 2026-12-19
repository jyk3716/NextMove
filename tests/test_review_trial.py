import io
import json
from contextlib import redirect_stdout
from itertools import permutations
from pathlib import Path
import random
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from scripts.checks import review_trial as trial
from scripts.checks import review_sets


class ReviewTrial(unittest.TestCase):
    def test_assignments(self):
        for seed in range(200):
            plan = trial.schedule(random.Random(seed))
            self.assertCountEqual([s["case"] for s in plan], trial.SETS)
            for mode in trial.MODES:
                group = [s for s in plan if s["mode"] == mode]
                self.assertEqual(len(group), 4)
                self.assertEqual(sum(s["mode"] == mode for s in plan[::2]), 2)
                for i in range(3):
                    self.assertEqual({s["order"].index(i) for s in group}, {0, 1, 2})
            for a, b in zip(plan[::2], plan[1::2]):
                self.assertEqual(a["case"][0], b["case"][0])
                self.assertNotEqual(a["mode"], b["mode"])
                self.assertTrue(all(x != y for x, y in zip(a["order"], b["order"])))

    def test_originals_and_policy(self):
        titles, dates = set(), set()
        for case_id, notices in trial.SETS.items():
            case = trial.prepare(case_id)
            for i, (title, rule, date) in enumerate(notices):
                titles.add(title)
                dates.add(date)
                self.assertIn(rule, case["manual"][i])
                self.assertIn(f"접수 마감: {date}", case["manual"][i])
                self.assertIn(title + " · " + ("추천", "확인 필요", "제외")[i], case["assisted"][i])
            self.assertIn(notices[0][2].replace(".", "-"), case["assisted"][0])
        self.assertEqual((len(titles), len(dates)), (24, 24))

    def test_refuse_policy_drift_before_showing_notices(self):
        with patch.object(review_sets, "KEY", ("SILENT", "DEFER", "RECOMMEND")):
            with self.assertRaises(ValueError):
                trial.prepare("1A")

    def test_scoring_including_leading_zero(self):
        for order in permutations(range(3)):
            step = dict(case="2A", order=order)
            nums = f"{order.index(0)+1} {order.index(1)+1}"
            self.assertTrue(trial.score(step, nums + " 0107")["correct"])
            self.assertEqual(trial.score(step, nums + " 0110")["fields"],
                             dict(recommend=True, defer=True, deadline=False))
            for invalid in ("", nums, nums + " 107", nums + " 0107 extra"):
                self.assertFalse(trial.score(step, invalid)["format_ok"])
                self.assertFalse(any(trial.score(step, invalid)["fields"].values()))

    def simulate(self, answers, ticks):
        stream = io.StringIO()
        with TemporaryDirectory() as root, redirect_stdout(stream):
            path = Path(root) / "test.json"
            result = trial.run(path, lambda _: next(answers), ticks.__next__, random.Random(42))
            self.assertEqual(result, json.loads(path.read_text(encoding="utf-8")))
            self.assertNotIn("오답 항목", stream.getvalue())
            trial.display(result)
        self.assertNotIn("sensitive", str(result) + stream.getvalue())
        self.assertEqual(result["kind"], "simulation")
        return result, stream.getvalue()

    def test_all_times_and_accuracy_independent(self):
        plan = trial.schedule(random.Random(42))
        times = dict(manual=iter([1, 3, 5, 9]), assisted=iter([5, 6, 8, 10]))
        answers, ticks = [], []
        for row in plan:
            seconds = next(times[row["mode"]])
            ticks.extend([100, 100 + seconds])
            order = row["order"]
            mmdd = trial.SETS[row["case"]][0][2].replace(".", "")[-4:]
            answer = f"{order.index(0)+1} {order.index(1)+1} {mmdd}"
            answers.extend(["", "sensitive" if seconds == 9 else answer])
        report, output = self.simulate(iter(answers), iter(ticks))
        self.assertTrue(report["complete"])
        stats = report["summary"]
        self.assertEqual(stats["manual"], dict(tasks=4, correct=3, accuracy_pct=75,
                         field_correct=dict(recommend=3, defer=3, deadline=3),
                         format_errors=1, median_seconds=4, total_seconds=18))
        self.assertEqual(stats["assisted"]["correct"], 4)
        self.assertEqual(stats["median_reduction_pct"], -75)
        self.assertIn("75% 증가", output)
        rows = report["rows"]
        for bad in (rows[:-1], rows[:-1] + [rows[0]], [dict(row, mode="manual") for row in rows]):
            with self.assertRaises(ValueError):
                trial.summarize(bad)
        self.assertIsNone(trial.summarize([dict(r, seconds=0) for r in rows])["median_reduction_pct"])

    def test_interrupt_keeps_rows_without_comparison(self):
        def answers():
            yield ""
            yield "sensitive"
            yield ""
            raise KeyboardInterrupt
        report, output = self.simulate(answers(), iter([11, 13, 25]))
        self.assertFalse(report["complete"])
        self.assertNotIn("summary", report)
        self.assertEqual(len(report["rows"]), 1)
        self.assertEqual(report["rows"][0]["seconds"], 2)
        self.assertNotIn("중앙값", output)
