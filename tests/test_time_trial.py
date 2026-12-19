import io
import itertools
import random
import unittest
from contextlib import redirect_stdout

from scripts.checks import time_trial


class TimeTrial(unittest.TestCase):
    def test_reference_is_independent_of_sort(self):
        for order in itertools.permutations(range(3)):
            case = time_trial.task(6, order)
            self.assertIn("2026.12.28", case["manual"])
            self.assertIn("2026-12-28", case["assisted"])
            self.assertIn(f"[{order.index(2)+1}] AI 에이전트 프로젝트 · KDT 심화 과정 · 추천", case["assisted"])
            self.assertEqual(case["expected"], [str(order.index(2)+1), str(order.index(1)+1), "1228"])

    def test_ready_time_and_answers_not_recorded(self):
        ticks = iter([5, 20, 41, 53])
        with redirect_stdout(io.StringIO()):
            result = time_trial.measure(lambda _: "private", ticks.__next__, random.Random(18))
        self.assertEqual([r["seconds"] for r in result], [15, 12])
        self.assertEqual({r["mode"] for r in result}, {"manual", "assisted"})
        self.assertFalse(any(r["correct"] for r in result))
        self.assertNotIn("private", str(result))
