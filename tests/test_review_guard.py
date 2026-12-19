import http.client
import json
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import patch

from service import app
from service.review_guard import for_service, inspect_review


class Guard(unittest.TestCase):
    def setUp(self):
        self.profile = {"goals": ["nlp"]}
        self.item = {
            "checks": {"department": "미확인", "school_only": "불충족"},
            "topics": ["other"],
            "decision": "SILENT",
            "reason": "ELIGIBILITY_CONFLICT",
            "message": "소속 대학 불일치",
            "artifact": None,
        }

    def inspect(self, text, action="SILENT"):
        return inspect_review(
            self.item, self.profile, {"action": action, "rationale": text}
        )

    def test_correct_action_but_wrong_reason(self):
        report = self.inspect("확정된 불충족 항목이 1개(학과 제한 미확인)")
        self.assertFalse(report["action_conflict"])
        self.assertEqual(report["flags"], ["rule_state"])
        self.assertEqual(report["failed"], ["school_only"])
        self.assertEqual(report["unknown"], ["department"])
        self.assertTrue(report["blocked"])
        self.assertTrue(self.inspect("학과 제한이 불충족")["blocked"])
        self.assertFalse(self.inspect("소속 대학 불충족, 학과 제한 미확인")["blocked"])

    def test_conflicts_separate(self):
        self.assertEqual(
            self.inspect("관심 주제가 모두 충족됨")["flags"], ["topic_match"]
        )
        self.assertEqual(self.inspect("겹치는 주제가 2개")["flags"], ["topic_count"])
        self.assertEqual(self.inspect("미확인 수가 0")["flags"], ["unknown_count"])
        self.assertEqual(self.inspect("불충족 없음")["flags"], ["ineligible_count"])
        self.assertFalse(self.inspect("관심 분야가 일치하지 않음")["blocked"])
        self.assertTrue(self.inspect("미확인 수가 1", "RECOMMEND")["action_conflict"])
        self.assertEqual(self.inspect("판단 완료")["evidence"], "unparsed")
        self.assertTrue(self.inspect("")["blocked"])

    def test_action_conflict_never_changes_prior_tasks(self):
        self.item.update(artifact={"checklist": ["기존"]}, decision="UPDATE")
        draft = {
            "action": "RECOMMEND",
            "rationale": "미확인 1개",
            "model": "mock",
            "digest": "mock",
            "at": "now",
            "tasks": ["초안"],
            "source": "model_draft",
        }
        result = for_service(self.item, self.profile, draft)
        self.assertEqual(result["tasks"], ["기존"])
        self.assertEqual(result["source"], "retained")
        self.assertNotIn("rationale", result)
        self.assertEqual(result["action"], "RECOMMEND")
        self.assertEqual(result["guard"]["policy"], "UPDATE")
        draft["action"] = "UPDATE"
        self.assertEqual(for_service(self.item, self.profile, draft)["tasks"], ["초안"])

    def test_http_guard_keeps_approval_and_verified_message(self):
        tmp = self.enterContext(tempfile.TemporaryDirectory())
        srv = app.serve(Path(tmp) / "demo.db")
        self.addCleanup(srv.server_close)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        self.addCleanup(srv.shutdown)
        state = srv.db.action("demo")
        item = state["items"][0]
        draft = dict(proposed_action=item["decision"], rationale="미확인 90건", checklist=["가짜"])
        reply = dict(model="qwen3:4b", done=True, message=dict(content=json.dumps(draft)))
        conn = http.client.HTTPConnection(*srv.server_address, timeout=15)
        self.addCleanup(conn.close)
        with (
            patch.object(app.agent, "available", return_value="mock"),
            patch("nextmove.local_model.request", return_value=reply) as model,
        ):
            conn.request(
                "POST",
                "/api",
                json.dumps(
                    {
                        "space": "demo",
                        "op": "review",
                        "data": {"id": item["id"], "stamp": item["stamp"]},
                    }
                ),
                {"Content-Type": "application/json", "X-NextMove": srv.secret},
            )
            response = conn.getresponse()
            self.assertEqual(response.status, 200)
            stored = json.loads(response.read())["items"][0]
            model.assert_called_once()
        self.assertEqual([s["tool"] for s in stored["ai"]["trace"]["steps"]],
                         ["read_context", "submit_assessment"])
        self.assertEqual(stored["ai"]["guard"]["evidence"], "conflict")
        self.assertNotIn("rationale", stored["ai"])
        self.assertEqual(stored["ai"]["verified_message"], item["message"])
        self.assertEqual(stored["ai"]["source"], "retained")
        for key in ("artifact", "decision", "approval", "done", "stamp"):
            self.assertEqual(stored[key], item[key])
