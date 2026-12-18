import http.client
import json
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import patch

from service import app
from service import evidence_search as evidence


def response(items):
    return {
        "model": "qwen3:4b",
        "done": True,
        "message": {"content": json.dumps({"candidates": items})},
    }


class Search(unittest.TestCase):
    def test_quote_rejections(self):
        quote = "하루 8시간 상주해야 합니다."
        row = {"topic": "schedule", "quote": quote}
        result = evidence.inspect(
            quote,
            response(
                [
                    row,
                    row,
                    {**row, "quote": "매일 온라인 출석 필수"},
                    {**row, "topic": "career"},
                    {**row, "action": "RECOMMEND"},
                ]
            ),
        )
        self.assertEqual(result["hits"], {"schedule": quote})
        self.assertEqual(
            result["rejected"], ["duplicate", "not_in_source", "unrelated", "invalid"]
        )

    def test_invalid_replies_and_input_limits(self):
        for x in ["", "a" * 2401]:
            with self.assertRaises(ValueError):
                evidence.payload(x)
        for change in [
            {"model": "wrong"},
            {"done_reason": "length"},
            {"done": False},
            {"message": {"content": "{}"}},
        ]:
            with self.assertRaises(ValueError):
                evidence.inspect("source", {**response([]), **change})

    def test_http_evidence_has_no_writes(self):
        from nextmove import local_model

        path = Path(self.enterContext(tempfile.TemporaryDirectory())) / "example.db"
        server = app.serve(path)
        self.addCleanup(server.server_close)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.shutdown)
        conn = http.client.HTTPConnection(*server.server_address, timeout=5)
        self.addCleanup(conn.close)
        s = server.db.action("demo")
        a = s["items"][1]
        query = {
            "space": "demo",
            "rev": s["rev"],
            "data": {"id": a["id"], "stamp": a["stamp"]},
        }

        def post(op):
            conn.request(
                "POST",
                "/api",
                json.dumps({**query, "op": op}),
                {"Content-Type": "application/json", "X-NextMove": server.secret},
            )
            res = conn.getresponse()
            return res.status, json.loads(res.read())

        with (
            patch.object(app.agent, "available", return_value="mock"),
            patch.object(local_model, "request", return_value=response([])) as send,
        ):
            status, out = post("questions")
            self.assertEqual(status, 200)
            self.assertEqual(out["questions"][0]["value"], "unknown")
            send.assert_not_called()
            self.assertEqual(post("evidence")[0], 200)
            send.assert_called_once()
            body = send.call_args.args[1]
            self.assertEqual(body["messages"][1]["content"], a["source"])
            self.assertNotIn(s["profile"]["name"], str(body))
            self.assertEqual(server.db.action("demo")["rev"], s["rev"])
            query["data"]["answers"] = {"prior_training_unknown": "yes"}
            status, state = post("clarify")
            self.assertEqual(status, 200)
            self.assertEqual(
                state["items"][1]["checks"]["prior_training_unknown"], "충족"
            )
            self.assertEqual(post("evidence")[0], 409)
            send.assert_called_once()
