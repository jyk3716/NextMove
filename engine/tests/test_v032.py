import unittest
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from google.genai.models import Models
from nextmove.local_model import LocalChat, MODEL, installed_digest, request
from nextmove.policy import InvalidAssessment, source_deadline
from nextmove.runtime import execute, materialize, read_fixture
from nextmove.store import Store
from run_gemini import run, Meter, REPORT, build_model
from tests.mock_transport import args, reply, responses
from tests.samples import EVENTS, PROFILE
from tests.test_recovery import failure

ORDER = [3, 4, 5, 6, 7, 10, 0, 1, 2]


class DeadlineTests(unittest.TestCase):
    def test_reject_ambiguous_or_invalid_time_before_model(self):
        raw = read_fixture("notices", EVENTS[3]["file"])
        line = "마감: 2026-12-25 18:00 KST"
        self.assertEqual(source_deadline(raw), line[4:])
        model = build_model("dummy")
        s = Store(":memory:")
        self.addCleanup(s.close)
        for new, code in [
            ("", "MISSING"),
            (line + "\n" + line, "DUPLICATE"),
            (line + "\n 마감：내일", "DUPLICATE"),
            (line.replace("KST", "UTC"), "INVALID"),
            (line.replace("12-25", "02-30"), "INVALID"),
            (line.replace("18:00", "24:00"), "INVALID"),
            (line + " 예상", "INVALID"),
        ]:
            with (
                self.subTest(new=new),
                patch(
                    "nextmove.runtime.read_fixture", return_value=raw.replace(line, new)
                ),
                patch.object(Models, "generate_content") as transport,
            ):
                with self.assertRaisesRegex(
                    InvalidAssessment, "SOURCE_DEADLINE_" + code
                ):
                    execute(EVENTS[3], PROFILE, s, model=model, scripted=True)
                transport.assert_not_called()
        self.assertEqual(s.count(), 0)

    def test_legacy_date_cannot_override_notice(self):
        for i, day in [(3, 25), (4, 24), (5, 20)]:
            raw = read_fixture("notices", EVENTS[i]["file"])
            a = materialize(
                raw, "마감: 2099-12-31 23:59 KST", {**args(i), "deadline": "2026-11-12"}
            )
            self.assertEqual(a["deadline"], f"2026-12-{day} 18:00 KST")
            self.assertEqual(a["deadline_quote"], "마감: " + a["deadline"])

    def test_bad_action_is_not_erased_after_quota_and_restart(self):
        with TemporaryDirectory() as root:
            folder = Path(root)
            model = build_model("dummy")
            bad = {
                **args(3),
                "requirements": ["regular_completed"],
                "proposed_action": "SILENT",
            }
            with patch.object(
                Models,
                "generate_content",
                side_effect=[reply("submit_assessment", bad), failure(429)],
            ) as fake:
                self.assertEqual(run(folder, model, Meter(0), test=True), 2)
            self.assertEqual(fake.call_count, 2)
            decl = fake.call_args.kwargs["config"].tools[0].function_declarations[0]
            self.assertNotIn("deadline", decl.parameters.properties)
            self.assertEqual(len(decl.parameters.required), 6)
            self.assertIn(
                "일반 KDT 수료자", fake.call_args.kwargs["contents"][0].parts[0].text
            )
            trial = json.loads((folder / REPORT).read_text(encoding="utf8"))[
                "failed_attempts"
            ][0]
            self.assertEqual(trial["first_proposal"], "SILENT")
            self.assertEqual(trial["tool_calls"], ["read_context", "submit_assessment"])
            self.assertEqual(
                trial["submissions"][0]["requirements"], ["regular_completed"]
            )
            with patch.object(Models, "generate_content", side_effect=responses(ORDER)):
                self.assertEqual(run(folder, model, Meter(0), test=True), 1)
            r = json.loads((folder / REPORT).read_text(encoding="utf8"))
            self.assertEqual((r["model_matches"], r["flow_passes"]), (8, 12))
            self.assertFalse(r["grading"][3]["proposal_ok"])

    def test_retry_timeouts_then_success(self):
        with (
            TemporaryDirectory() as root,
            patch("time.sleep"),
            patch.object(
                Models,
                "generate_content",
                side_effect=[failure(504), failure(504), *responses(ORDER)],
            ) as fake,
        ):
            self.assertEqual(
                run(Path(root), build_model("dummy"), Meter(0), test=True), 0
            )
            self.assertEqual(fake.call_count, 11)
            report = json.loads((Path(root) / REPORT).read_text(encoding="utf8"))
            self.assertEqual(report["retried_requests"], 2)
            self.assertEqual(
                report["events"][3]["tool_calls"], ["read_context", "submit_assessment"]
            )
            self.assertEqual(report["events"][4]["decision"], "DEFER")


class LocalTests(unittest.TestCase):
    def test_local_endpoint_only(self):
        with patch("http.client.HTTPConnection") as conn:
            res = conn.return_value.getresponse.return_value
            res.status = 200
            res.read.return_value = b'{"models":[]}'
            self.assertIsNone(installed_digest())
            conn.assert_called_once_with("127.0.0.1", 11434, timeout=4)
            res.status = 302
            with self.assertRaisesRegex(RuntimeError, "LOCAL_HTTP_302"):
                request("/api/chat", {"model": MODEL})
            self.assertEqual(conn.call_count, 2)
            self.assertEqual(conn.return_value.close.call_count, 2)

    def test_missing_model_does_not_start_gemini(self):
        from run_local import main

        with (
            patch("run_local.installed_digest", return_value=None),
            patch("run_local.run") as start,
            patch("getpass.getpass") as ask,
        ):
            self.assertEqual(main(), 2)
            start.assert_not_called()
            ask.assert_not_called()

    def test_local_12_and_separate_modes(self):
        def simulated(i):
            return {
                "model": MODEL,
                "done": True,
                "message": {
                    "content": json.dumps(
                        {
                            k: args(i)[k]
                            for k in ("rationale", "proposed_action", "checklist")
                        },
                        ensure_ascii=False,
                    )
                },
                "eval_count": 20,
                "prompt_eval_count": 150,
            }

        with (
            TemporaryDirectory() as root,
            patch(
                "nextmove.local_model.request",
                side_effect=[simulated(i) for i in ORDER],
            ) as api,
            patch.object(Models, "generate_content") as google,
        ):
            folder = Path(root)
            self.assertEqual(
                run(folder, LocalChat(digest="local-test"), Meter(0), test=True), 0
            )
            report = json.loads((folder / REPORT).read_text(encoding="utf8"))
            self.assertEqual(
                (
                    report["mode"],
                    report["model"],
                    report["flow_passes"],
                    api.call_count,
                ),
                ("offline_local_test", MODEL, 12, 9),
            )
            self.assertEqual(report["recorded_tokens"]["total_tokens"], 1530)
            path, body = api.call_args_list[1].args
            self.assertEqual(path, "/api/chat")
            self.assertFalse(body["stream"])
            self.assertIn("기존 KDT 수강자의 참여 조건", body["messages"][1]["content"])
            self.assertEqual(
                set(body["format"]["properties"]),
                {"rationale", "proposed_action", "checklist"},
            )
            self.assertNotIn("deadline", body["format"]["properties"])
            for m, test in [
                (build_model("dummy"), True),
                (LocalChat(digest="changed"), True),
                (LocalChat(digest="local-test"), False),
            ]:
                with self.assertRaises(ValueError):
                    run(folder, m, Meter(0), test=test)
            google.assert_not_called()


class ProbeTests(unittest.TestCase):
    def test_two_successes_persist_then_seven_pending(self):
        with (
            TemporaryDirectory() as root,
            patch.object(
                Models, "generate_content", side_effect=responses(ORDER)
            ) as fake,
        ):
            folder = Path(root)
            model = build_model("dummy")
            for _ in range(2):
                self.assertEqual(run(folder, model, Meter(0), test=True, probe=True), 0)
                self.assertEqual(fake.call_count, 2)
                r = json.loads((folder / REPORT).read_text(encoding="utf8"))
                self.assertEqual((r["completed"], r["model_evaluated"]), (5, 2))
            self.assertEqual(run(folder, model, Meter(0), test=True), 0)
            self.assertEqual(fake.call_count, 9)

    def test_probe_failure_limits(self):
        bad = reply(
            "submit_assessment", {**args(3), "requirements": ["regular_completed"]}
        )
        for seq, expected in [
            ([failure(429)], 1),
            ([failure(504), failure(503)], 2),
            ([bad, failure(429)], 2),
        ]:
            with (
                self.subTest(expected=expected),
                TemporaryDirectory() as root,
                patch.object(Models, "generate_content", side_effect=seq) as fake,
                patch("time.sleep") as sleep,
            ):
                self.assertEqual(
                    run(
                        Path(root),
                        build_model("dummy"),
                        Meter(0),
                        test=True,
                        probe=True,
                    ),
                    2,
                )
                self.assertEqual(fake.call_count, expected)
                self.assertFalse(any(c.args[0] > 0 for c in sleep.call_args_list))
