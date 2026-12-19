import json
import unittest
from unittest.mock import patch

from scripts import evaluate_047 as ex
from service import structured_review as review


class Structured(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.cases, cls.ref = ex.inputs()

    def proposal(self, k):
        case = self.cases[k]
        item = case["item"]
        return dict(
            **review.facts(item, case["profile"]),
            reason_code=item["reason"],
            proposed_action=item["decision"],
            checklist=[doc + " 준비" for doc in item["docs"]]
            if item["artifact"]
            else [],
        )

    def verify(self, k, **changes):
        c = self.cases[k]
        return review.for_service(
            c["item"], c["profile"], {**self.proposal(k), **changes}, "mock"
        )

    def test_reference_and_permutations(self):
        for k in self.cases:
            self.assertFalse(self.verify(k)["guard"]["blocked"])
        valid = self.verify("R08", unknown_rules=["other_unknown", "department"])
        self.assertEqual(valid["guard"]["facts"]["failed_rules"], ["school_only"])
        self.assertEqual(valid["guard"]["evidence"], "exact")
        self.assertFalse(valid["guard"]["blocked"])

    def test_missing_duplicate_wrong_and_extra(self):
        for field, values in [
            (
                "unknown_rules",
                [
                    [],
                    None,
                    ["department", "department"],
                    ["department", "other_unknown", "extra"],
                ],
            ),
            (
                "failed_rules",
                [["department"], ["school_only", "school_only"], "school_only", [{}]],
            ),
            ("matched_topics", [[], ["other"], ["nlp", "nlp"]]),
            ("reason_code", ["GOAL_MISMATCH"]),
        ]:
            for value in values:
                guard = self.verify("R08", **{field: value})["guard"]
                self.assertEqual(guard["flags"], [field])
                self.assertTrue(guard["blocked"])

    def test_no_draft_or_policy_mutation(self):
        item = self.cases["R01"]["item"]
        for draft in (
            {"checklist": ["외부 요청"]},
            {"proposed_action": "DEFER"},
            {"matched_topics": []},
            {"reason_code": "GOAL_MISMATCH"},
        ):
            result = self.verify("R01", **draft)
            self.assertEqual(result["source"], "retained")
            self.assertEqual(result["tasks"], item["artifact"]["checklist"])
            self.assertEqual(result["verified_message"], item["message"])
            self.assertEqual(result["guard"]["policy"], "RECOMMEND")
        self.assertEqual(self.verify("R01")["source"], "model_draft")

    def test_malformed_model_response_never_retried(self):
        from nextmove import local_model

        case = self.cases["R01"]
        for obj in (
            {},
            dict(self.proposal("R01"), reason_code="OTHER"),
            dict(self.proposal("R01"), extra=True),
        ):
            response = {
                "model": "qwen3:4b",
                "done": True,
                "message": {"content": json.dumps(obj)},
            }
            with patch.object(local_model, "request", return_value=response) as send:
                with self.assertRaises(ValueError):
                    review.review(case["item"], case["profile"], "mock")
                send.assert_called_once()

    def test_structured_route_retains_existing_checklist_and_approval(self):
        import http.client
        import tempfile
        import threading
        from pathlib import Path

        from service import app

        folder = self.enterContext(tempfile.TemporaryDirectory())
        server = app.serve(Path(folder) / "demo.db")
        self.addCleanup(server.server_close)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.shutdown)
        item = server.db.action("demo")["items"][0]
        self.assertTrue(item["artifact"])
        draft = {
            **self.proposal("R01"),
            "failed_rules": ["extra"],
            "checklist": ["external"],
        }
        conn = http.client.HTTPConnection(*server.server_address, timeout=4)
        self.addCleanup(conn.close)
        with (
            patch.object(app.agent, "available", return_value="mock"),
            patch.object(app.agent, "review", side_effect=AssertionError),
            patch.object(app.context_review, "review", side_effect=AssertionError),
            patch.object(review, "review", return_value=draft) as model,
        ):
            conn.request(
                "POST",
                "/api",
                json.dumps(
                    {
                        "space": "demo",
                        "op": "review",
                        "data": {
                            "format": "structured",
                            "stamp": item["stamp"],
                            "id": item["id"],
                        },
                    }
                ),
                {"Content-Type": "application/json", "X-NextMove": server.secret},
            )
            response = conn.getresponse()
            self.assertEqual(response.status, 200)
            saved = json.loads(response.read())["items"][0]
            model.assert_called_once()
        self.assertEqual(saved["ai"]["format"], "structured")
        self.assertEqual(saved["ai"]["source"], "retained")
        self.assertIn("failed_rules", saved["ai"]["guard"]["flags"])
        for k in ("artifact", "stamp", "decision", "approval", "done"):
            self.assertEqual(saved[k], item[k])
