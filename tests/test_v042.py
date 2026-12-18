"""Synthetic regression checks. All inference calls here use stubs."""

import io
import json
import tempfile
from contextlib import redirect_stdout
from datetime import datetime, timedelta
from pathlib import Path
from unittest import TestCase
from unittest.mock import patch

from service import agent
from scripts.checks import clock_test as trial
from service import evaluation
from scripts.checks import verify_qwen
from service.board import Bad, starter
from nextmove import local_model

NOW = datetime.fromisoformat(trial.ANCHOR)


def stub(endpoint, body):
    return {
        "done": True,
        "model": "qwen3:4b",
        "message": {
            "content": json.dumps(
                {"rationale": "모의 응답", "proposed_action": "SILENT", "checklist": []}
            )
        },
    }


class ClockTests(TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / "result.json"
        self.s = starter("demo", NOW)
        stream = redirect_stdout(io.StringIO())
        stream.__enter__()
        self.addCleanup(stream.__exit__, None, None, None)

    def test_default_minutes_and_seconds_control(self):
        a = self.s["items"][1]

        def d(t, unit="minutes"):
            return agent.review_input(a, self.s["profile"], t, precision=unit)

        self.assertEqual(d(NOW), d(NOW + timedelta(seconds=22)))
        self.assertNotEqual(
            d(NOW, "seconds"), d(NOW + timedelta(seconds=22), "seconds")
        )
        self.assertEqual(d(NOW)["현재 시각"], "2026-12-19T00:04+09:00")
        with self.assertRaises(Bad):
            d(NOW, "hours")

    def test_deadline_boundary(self):
        a = self.s["items"][1]
        end = datetime.fromisoformat("2026-12-24T18:00:00+09:00")
        for elapsed, expected in [(-1, "마감 전"), (0, "마감 경과"), (1, "마감 경과")]:
            self.assertEqual(
                agent.review_input(
                    a, self.s["profile"], end + timedelta(seconds=elapsed)
                )["모집 상태"],
                expected,
            )

    @patch("nextmove.local_model.request", side_effect=stub)
    def test_prompt_and_history(self, request):
        a = self.s["items"][3]
        answer = agent.review(a, self.s["profile"], "test", instant=NOW)
        system, user = request.call_args.args[1]["messages"]
        self.assertIn(agent.LOCAL_PROMPT, system["content"])
        self.assertNotIn("거짓인 변경은 언급하지", system["content"])
        d = json.loads(user["content"])
        self.assertTrue(d["이력"]["마감 변경"])
        self.assertFalse(d["이력"]["프로필 변경"])
        self.assertNotIn("expected", d)
        self.assertEqual(answer["verified_message"], a["message"])
        self.assertEqual(a["decision"], "UPDATE")
        self.assertEqual(answer["action"], "SILENT")

    @patch("sqlite3.connect", side_effect=AssertionError)
    @patch("service.agent.available", side_effect=AssertionError)
    def test_preflight_offline(self, *args):
        for precision, n in [("minutes", 3), ("seconds", 4)]:
            out = trial.experiment(self.path, precision)
            self.assertEqual(out["summary"]["calls"], 0)
            self.assertEqual(out["rows"], [])
            self.assertEqual(len(out["conditions"]), 2 * n)
            for title, (deadline, expected) in trial.CASES.items():
                group = [r for r in out["conditions"] if r["title"] == title]
                self.assertEqual({r["deadline"] for r in group}, {deadline})
                self.assertEqual({r["policy"] for r in group}, {expected})
                self.assertEqual(len({r["fixed_hash"] for r in group}), 1)
                self.assertEqual(len({r["input_hash"] for r in group}), n)

    @patch("service.agent.available", return_value="mock")
    @patch("sqlite3.connect", side_effect=AssertionError)
    def test_full_request_invariants(self, *args):
        for unit, n in [("minutes", 12), ("seconds", 16)]:
            with patch.object(local_model, "request", side_effect=stub) as send:
                out = trial.experiment(self.path, unit, live=True)
            self.assertEqual(send.call_count, n)
            self.assertTrue(out["complete"])
            self.assertEqual(
                set(out["summary"]["changed_within_minute"].values()),
                {False if unit == "seconds" else None},
            )
            self.assertEqual(out["summary"]["matches"], 0)
            self.assertEqual(out["summary"]["completed"], n)
            self.assertEqual(len({r["request_fixed_hash"] for r in out["rows"]}), 2)
            self.assertEqual(len({r["request_hash"] for r in out["rows"]}), n // 2)
            self.assertTrue(all(g["stable"] for g in out["summary"]["groups"]))
            self.assertEqual(
                set(out["summary"]["changed_across_times"].values()), {False}
            )

    def test_incomplete_and_unstable(self):
        title = next(iter(trial.CASES))
        rows = [
            dict(title=title, clock=t, repeat=i, model_action=v, calls=1)
            for t, v in (("a", "SILENT"), ("b", "DEFER"))
            for i in (1, 2)
        ]

        def result():
            return trial.summarize(rows, 2)["changed_across_times"][title]

        self.assertTrue(result())
        rows[1]["model_action"] = "DEFER"
        self.assertIsNone(result())
        rows[1].pop("model_action")
        self.assertIsNone(result())

    @patch("service.agent.available", side_effect=["test", "test", "changed"])
    @patch("nextmove.local_model.request", side_effect=stub)
    def test_digest_change_stops_and_retains_partial(self, request, digest):
        with self.assertRaises(Bad):
            trial.experiment(self.path, live=True)
        self.assertEqual(request.call_count, 1)
        data = json.loads(self.path.read_text(encoding="utf-8"))
        self.assertFalse(data["complete"])
        self.assertEqual(data["summary"]["completed"], 1)

    def test_unexpected_change_blocks_plan(self):
        f = agent.review_input

        def drift(*a, **kw):
            d = f(*a, **kw)
            d["공고"] += d["현재 시각"]
            return d

        with patch.object(agent, "review_input", drift), self.assertRaises(Bad):
            trial.conditions("minutes")

    def test_latest_reports_allowlist(self):
        with patch.object(evaluation, "ROOT", self.path.parent):
            p = evaluation.output_path("PLAN")
            evaluation.save(p, {"version": "0.4.2", "mode": "offline_plan"})
            p.with_name("private.json").write_bytes(p.read_bytes())
            self.assertEqual([x["name"] for x in evaluation.latest()], [p.name])

    @patch("scripts.checks.verify_qwen.available", return_value="mock")
    @patch("nextmove.local_model.request", side_effect=stub)
    def test_service_retains_evidence_on_extraction_failure(self, request, available):
        with patch.object(verify_qwen, "output_path", return_value=self.path):
            self.assertEqual(verify_qwen.main(), 1)
        data = json.loads(self.path.read_text(encoding="utf-8"))
        self.assertEqual(data["summary"]["policy_matches"], 6)
        self.assertEqual(data["summary"]["model_matches"], 1)
        self.assertFalse(data["complete"])
        self.assertFalse(data["reviews"][3]["evidence"]["이력"]["프로필 변경"])
        self.assertEqual(request.call_count, 7)
