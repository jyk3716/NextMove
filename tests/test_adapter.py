"""Mock the Google transport only; all routing, policy, persistence and scoring run locally."""

import json, unittest
from tempfile import TemporaryDirectory
from pathlib import Path
from unittest.mock import patch
from google.genai.models import Models
from tests.mock_transport import responses, response, reply, args
from tests.samples import EVENTS, PROFILE
from run_gemini import build_model, Meter, REPORT, run, categorize, LIMIT
from nextmove.store import Store
from nextmove.runtime import execute
from nextmove.grading import grade

ORDER = [3, 4, 5, 6, 7, 10, 0, 1, 2]
SECRET = "offline-dummy-do-not-include"


class Adapter(unittest.TestCase):
    def setUp(self):
        self.model = build_model(SECRET)
        self.temp = TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.folder = Path(self.temp.name)

    def replay(self, stream):
        with patch.object(Models, "generate_content", side_effect=stream) as fake:
            code = run(self.folder, self.model, Meter(0), test=True)
        content = (self.folder / REPORT).read_text(encoding="utf8")
        self.assertNotIn(SECRET, content)
        return code, json.loads(content), fake

    def test_control_and_all_judgments(self):
        code, r, m = self.replay(responses(ORDER))
        self.assertEqual(code, 0)
        self.assertEqual(
            (r["model_matches"], r["control_passes"], r["flow_passes"]), (9, 3, 12)
        )
        self.assertEqual(m.call_count, 18)
        for i, call in enumerate(m.call_args_list):
            config = call.kwargs["config"]
            self.assertEqual(
                config.tool_config.function_calling_config.allowed_function_names,
                [["read_context"], ["submit_assessment"]][i % 2],
            )
            self.assertEqual(config.thinking_config.thinking_level.value, "MINIMAL")
        for e in r["events"]:
            if e["execution_mode"] == "local_control":
                continue
            self.assertEqual(e["model_calls"], 2)
            self.assertEqual(e["finish_reasons"], ["STOP", "STOP"])
            self.assertEqual("faq" in e["context_sources"], e["event_id"] == "evt-05")
        self.assertEqual(r["recorded_tokens"]["total_tokens"], 360)
        with self.assertRaises(ValueError):
            grade(r["events"], live=True)

    def test_resume_quota(self):
        code, r, _ = self.replay([*responses(ORDER[:2]), RuntimeError("429 " + SECRET)])
        self.assertEqual(code, 2)
        self.assertEqual(r["completed"], 5)
        self.assertEqual(r["failed_attempts"][0]["code"], "QUOTA")
        code, r, fake = self.replay(responses(ORDER[2:]))
        self.assertEqual(code, 0)
        self.assertEqual(fake.call_count, 14)
        self.assertEqual(r["total_model_calls"], 19)
        self.assertEqual(r["failed_ids"], [])

    def test_max_tokens_then_recover(self):
        code, r, _ = self.replay(
            [reply("read_context", {}), response([], "MAX_TOKENS"), *responses(ORDER)]
        )
        self.assertEqual(code, 0)
        row = next(e for e in r["events"] if e["event_id"] == "evt-04")
        self.assertEqual(row["model_calls"], 4)
        self.assertIn("MAX_TOKENS", row["finish_reasons"])
        self.assertTrue(row["diagnostics"])

    def test_persistent_no_call_does_not_block_05(self):
        code, r, _ = self.replay(
            [reply("read_context", {}), response([], "MAX_TOKENS")] * 2
            + list(responses(ORDER[1:]))
        )
        self.assertEqual(code, 2)
        self.assertEqual(r["failed_ids"], ["evt-04"])
        self.assertEqual(r["completed"], 11)
        self.assertTrue(r["grading"][4]["flow_ok"])
        code, r, fake = self.replay(responses([3]))
        self.assertEqual((code, r["completed"], fake.call_count), (0, 12, 2))
        self.assertEqual(r["recorded_tokens"]["total_tokens"], 440)

    def test_first_wrong_proposal_is_retained_after_correction(self):
        bad = args(3)
        bad.update(proposed_action="SILENT", requirements=["advanced_unused"])
        with patch.object(
            Models,
            "generate_content",
            side_effect=[
                reply("read_context", {}),
                reply("submit_assessment", bad),
                *responses([3]),
            ],
        ):
            s = Store(":memory:")
            r = execute(EVENTS[3], PROFILE, s, model=self.model, scripted=True)
            s.close()
        self.assertEqual(r["first_proposal"], "SILENT")
        self.assertEqual(r["decision"], "RECOMMEND")
        self.assertIn("INCOMPLETE_REQUIREMENTS", r["diagnostics"])
        self.assertFalse(grade([r], live=False)[3]["proposal_ok"])

    def test_limits(self):
        m = Meter(0)
        m.calls = LIMIT
        with self.assertRaises(RuntimeError):
            m.on_chat_model_start(None, None)

    def test_error_categories(self):
        for msg, expected in [
            ("403", "AUTH"),
            ("429", "QUOTA"),
            ("ConnectionError", "NETWORK"),
            ("404", "MODEL"),
            ("thread id 1405009000", "UNKNOWN"),
        ]:
            self.assertEqual(categorize(Exception(msg)), expected)
