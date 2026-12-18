"""Tests use temporary databases and never need an Ollama server or a Gemini key."""

import http.client
import json
import tempfile
import threading
import unittest
from datetime import datetime, timedelta
from pathlib import Path
from unittest.mock import patch
from service import app
from service import agent
from service.board import Board, Bad, Conflict, find, ics, KST

NOW = datetime(2026, 12, 18, 17, tzinfo=KST)


def mock_answer(body):
    return dict(
        model="qwen3:4b",
        done=True,
        message=dict(content=json.dumps(body, ensure_ascii=False)),
    )


class Case(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / "test.db"
        self.db = Board(self.path)
        self.s = self.db.action("demo", now=NOW)
        self.a = self.s["items"][0]

    def act(self, op, a=None, **data):
        a = a or self.a
        self.s = self.db.action(
            "demo",
            op,
            dict({"id": a["id"], "stamp": a["stamp"]}, **data),
            self.s["rev"],
            now=NOW,
        )
        self.a = find(self.s, self.a["id"])
        return find(self.s, a["id"])

    def edit(self, **updates):
        return self.act("save", **{**self.a, **updates})

    def settings(self, **updates):
        self.act("profile", **{**self.s["profile"], **updates})

    def test_workspace_isolation(self):
        s = self.db.action("mine", "save", {**self.a, "id": None}, 0, NOW)
        self.assertEqual(s["items"][0]["decision"], "RECOMMEND")
        self.db.action("demo", "reset", {}, 0, NOW)
        self.assertEqual(Board(self.path).action("mine", now=NOW), {**s, "focus": None})
        with self.assertRaises(Bad):
            self.db.action("mine", "reset", {}, s["rev"], NOW)

    def test_six_examples(self):
        self.assertEqual(
            [a["decision"] for a in self.s["items"]],
            ["RECOMMEND", "DEFER", "RECOMMEND", "UPDATE", "SILENT", "RECOMMEND"],
        )
        self.assertEqual(self.s["items"][4]["reason"], "ELIGIBILITY_CONFLICT")

    def test_kdt_profile(self):
        self.settings(preferences={"advanced_kdt": "exclude"})
        self.assertEqual(self.s["items"][2]["reason"], "PROFILE_EXCLUDED")
        self.settings(preferences={"advanced_kdt": "include_if_eligible"})
        self.assertEqual(self.s["items"][2]["reason"], "PREFERENCE_CHANGED")
        self.settings(advanced_kdt_used=True)
        self.assertEqual(self.s["items"][2]["decision"], "RETRACT")

    def test_interrupted_training_and_school(self):
        self.settings(training="started", education="other")
        self.assertEqual(self.s["items"][4]["checks"]["regular_unused"], "불충족")
        self.assertEqual(self.s["items"][2]["checks"]["regular_completed"], "불충족")
        self.assertEqual(self.a["decision"], "RETRACT")
        self.assertEqual(
            self.edit(rules=["graduated"])["checks"]["graduated"], "불충족"
        )
        self.settings(education="unknown")
        self.assertEqual(self.a["decision"], "DEFER")

    def test_card_eligibility(self):
        self.settings(card_holder=True)
        self.assertEqual(self.s["items"][1]["decision"], "DEFER")
        a = self.edit(kind="card_other", rules=["card_holder"])
        self.assertEqual(a["decision"], "DEFER")
        self.assertEqual(
            self.edit(rules=["card_holder", "no_training_restriction"])["decision"],
            "RECOMMEND",
        )

    def test_rejected_request_and_retry(self):
        stamp = self.a["stamp"]
        self.act("reject")
        with self.assertRaises(Bad):
            self.act("approve")
        self.act("reopen")
        self.assertNotEqual(stamp, self.a["stamp"])
        with self.assertRaises(Bad):
            self.act("approve", stamp=stamp)
        self.act("approve")
        self.act("approve")
        self.assertEqual(sum("일정 승인" in x["text"] for x in self.s["logs"]), 1)
        self.act("cancel")
        self.assertEqual(self.a["approval"], "cancelled")

    def test_deadline_invalidation(self):
        a = self.act("approve")
        v = self.edit(deadline="2027-01-11T14:20")
        self.assertEqual((v["decision"], v["approval"]), ("UPDATE", "pending"))
        with self.assertRaises(Bad):
            self.act("approve", a)
        with self.assertRaises(Bad):
            ics(v)
        self.assertEqual(self.edit(rules=["graduated"])["decision"], "RETRACT")
        with self.assertRaises(Bad):
            self.act("approve")

    def test_expiry_and_applied(self):
        self.act("approve")
        self.assertEqual(self.act("apply")["reason"], "ALREADY_APPLIED")
        self.assertEqual(self.act("apply")["approval"], "pending")
        self.act("approve")
        s = self.db.action("demo", now=NOW + timedelta(days=3, hours=1))
        a = s["items"][0]
        self.assertEqual((a["reason"], a["approval"]), ("CLOSED", "none"))
        self.assertIsNone(a["artifact"])

    def test_two_tabs_and_stale_review(self):
        old = self.a
        self.act("star")
        with self.assertRaises(Conflict):
            self.db.action("demo", "star", {"id": old["id"]}, 0, NOW)
        self.edit(deadline="2026-12-27T15:00")
        with self.assertRaises(Conflict):
            self.act("ai_result", old, result={})
        self.assertNotEqual(old["saved"], self.a["saved"])
        self.assertEqual(
            self.db.action("demo", now=NOW)["items"][0]["saved"], self.a["saved"]
        )

    def test_duplicate_and_input(self):
        with self.assertRaises(Bad):
            self.edit(id=None)
        with self.assertRaises(Bad):
            self.edit(url="javascript:alert(1)")
        with self.assertRaises(Bad):
            self.edit(title="기회\n마감: 2027-01-02")
        with self.assertRaises(Bad):
            self.edit(rules=["graduated", "undergraduate"])
        with self.assertRaises(Bad):
            self.edit(deadline="2026-02-29T14:22")
        self.assertEqual(self.db.action("demo", now=NOW)["rev"], 0)

    def test_progress_on_edit(self):
        self.act("check", doc=self.a["docs"][1])
        self.edit(docs=["참가 신청서", "제안서"])
        self.assertEqual(self.a["done"], ["참가 신청서"])
        self.act("approve")
        self.edit(title="새 이름")
        self.assertEqual(self.a["approval"], "pending")

    def test_ical(self):
        self.edit(title="한글;," + "가" * 80)
        with self.assertRaises(Bad):
            ics(self.a)
        with patch("service.board.clock", return_value=NOW):
            cal = ics(self.act("approve"))
        self.assertIn(b"DTSTART:20261221T090000Z", cal)
        self.assertTrue(all(len(line) <= 75 for line in cal.split(b"\r\n")))
        self.assertIn(r"한글\;\,", cal.decode())

    @patch("nextmove.local_model.request")
    def test_deep_agents_proposal_cannot_change_policy(self, request):
        request.return_value = mock_answer(
            dict(
                rationale="모의 응답",
                proposed_action="RECOMMEND",
                checklist=["임의 작업"],
            )
        )
        a = self.s["items"][4]
        result = agent.review(a, self.s["profile"], "mock")
        reviewed = self.act("ai_result", a, result=result)
        self.assertEqual(request.call_count, 1)
        self.assertEqual(result["action"], "RECOMMEND")
        self.assertEqual(reviewed["decision"], "SILENT")
        self.assertIsNone(reviewed["artifact"])
        self.assertEqual(reviewed["approval"], "none")

    @patch("nextmove.local_model.request")
    def test_reordered_draft_cannot_change_progress(self, request):
        request.return_value = mock_answer(
            dict(
                rationale="모의 응답",
                proposed_action="RECOMMEND",
                checklist=self.a["docs"][::-1],
            )
        )
        result = agent.review(self.a, self.s["profile"], "mock")
        self.assertEqual(result["source"], "notice")
        self.assertEqual(result["tasks"], self.a["artifact"]["checklist"])

    @patch("nextmove.local_model.request")
    def test_ai_extraction_rejects_absent_quotes(self, request):
        request.return_value = mock_answer(
            dict(
                title="개발 대회",
                org="없는 기관",
                deadline_quote="2028년 마감",
                eligibility_quote="누구나 가능",
                kind="non_kdt",
                docs=["기획서", "주민등록증"],
                topics=["backend"],
                rules=["no_training_restriction"],
            )
        )
        draft = agent.extract("개발 대회\n제출물은 기획서")
        self.assertEqual(draft["rules"], ["other_unknown"])
        self.assertEqual(draft["docs"], ["기획서"])
        self.assertEqual((draft["org"], draft["deadline_quote"]), ("", ""))

    def test_http_controls(self):
        server = app.serve(self.path)
        self.addCleanup(server.server_close)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        self.addCleanup(server.shutdown)

        def post(op, token=server.secret, **extra):
            c = http.client.HTTPConnection(*server.server_address, timeout=3)
            try:
                c.request(
                    "POST",
                    "/api",
                    json.dumps(dict(space="demo", op=op)),
                    {"Content-Type": "application/json", "X-NextMove": token, **extra},
                )
                r = c.getresponse()
                r.read()
                return r.status
            finally:
                c.close()

        self.assertEqual(post("state"), 200)
        self.assertEqual(post("state", "wrong"), 403)
        self.assertEqual(post("state", Origin="https://example.org"), 403)
        self.assertEqual(post("ai_result"), 400)
        self.assertEqual(post("delete"), 409)
