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
