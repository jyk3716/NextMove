import unittest
from unittest.mock import patch

from scripts.inference_timing import stage_summary, timed_request


class Timing(unittest.TestCase):
    @patch("scripts.inference_timing.perf_counter_ns", side_effect=[1, 50000001])
    def test_units_and_missing(self, clock):
        m = {}
        timed_request(
            lambda *a: {
                "eval_count": 10,
                "eval_duration": 40000000,
                "load_duration": 0,
            },
            "/api/chat",
            {},
            m,
        )
        self.assertEqual(
            (m["request_ms"], m["eval_ms"], m["tokens_per_second"]), (50, 40, 250)
        )
        self.assertIsNone(m["prompt_eval_ms"])
        stats = stage_summary(
            [{"timing": {"extract": m}}, {"timing": {"extract": {"request_ms": 60}}}]
        )
        self.assertEqual(stats["extract"]["request_ms"]["median"], 55)
        self.assertEqual(stats["extract"]["load_ms"]["count"], 1)
        self.assertNotIn("review", stats)
        self.assertNotIn("prompt_eval_ms", stats["extract"])

    def test_failure_records_client_wait(self):
        m = {}

        def fail(*args):
            raise TimeoutError

        with self.assertRaises(TimeoutError):
            timed_request(fail, "/api/chat", {}, m)
        self.assertGreaterEqual(m["request_ms"], 0)
        self.assertNotIn("eval_ms", m)
