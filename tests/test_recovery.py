from pathlib import Path
from tempfile import TemporaryDirectory
import json, unittest
from unittest.mock import patch
from google.genai.models import Models
from google.genai.errors import ServerError, ClientError
from run_gemini import run, Meter, build_model, REPORT
from tests.mock_transport import responses, reply

SECRET = "dummy-key-must-stay-private"
REST = [4, 5, 6, 7, 10, 0, 1, 2]


def failure(code=503):
    err = ServerError if code >= 500 else ClientError
    return err(
        code,
        {
            "error": {
                "code": code,
                "message": SECRET,
                "status": "UNAVAILABLE" if code == 503 else "UNKNOWN",
            }
        },
        None,
    )


class Recovery(unittest.TestCase):
    def setUp(self):
        self.tmp = TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.folder = Path(self.tmp.name)
        self.model = build_model(SECRET)

    def play(self, seq):
        with (
            patch.object(Models, "generate_content", side_effect=seq) as fake,
            patch("time.sleep"),
        ):
            status = run(self.folder, self.model, Meter(0), test=True)
        data = (self.folder / REPORT).read_text(encoding="utf8")
        self.assertNotIn(SECRET, data)
        return status, json.loads(data), fake.call_count

    def test_second_request_server_failure(self):
        read, submit = list(responses([3]))
        code, r, calls = self.play([read, failure(), submit, *responses(REST)])
        self.assertEqual((code, calls, r["flow_passes"]), (0, 19, 12))
        self.assertEqual(r["usage_missing"], 1)
        row = next(x for x in r["events"] if x["event_id"] == "evt-04")
        self.assertEqual(row["tool_calls"], ["read_context", "submit_assessment"])
        self.assertEqual(row["diagnostics"][0]["http_status"], 503)
        self.assertEqual(row["diagnostics"][0]["stage"], "submit_assessment")

    def test_continue_after_persistent_503(self):
        code, r, calls = self.play(
            [
                reply("read_context", {}),
                failure(),
                failure(),
                failure(),
                *responses(REST),
            ]
        )
        self.assertEqual(
            (code, calls, r["failed_ids"], r["completed"]), (2, 20, ["evt-04"], 11)
        )
        self.assertEqual(
            [x["delay_seconds"] for x in r["failed_attempts"][0]["diagnostics"]],
            [15, 30, 0],
        )
        code, r, calls = self.play(responses([3]))
        self.assertEqual(
            (code, calls, r["completed"], r["flow_passes"]), (0, 2, 12, 12)
        )
        self.assertEqual(r["total_model_calls"], 22)

    def test_circuit_break_and_resume(self):
        code, r, count = self.play([failure(500) for _ in range(6)])
        self.assertEqual(
            (code, count, r["completed"], r["failed_ids"]),
            (2, 6, 3, ["evt-04", "evt-05"]),
        )
        self.assertEqual(r["control_passes"], 3)

    def test_client_no_retry(self):
        for n in (400, 403, 429):
            status, r, count = self.play([failure(n)])
            self.assertEqual(
                (status, count, r["failed_attempts"][-1]["http_status"]), (2, 1, n)
            )
