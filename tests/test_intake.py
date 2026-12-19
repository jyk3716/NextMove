"""E28 uses the frozen 20 examples for regression only."""
import http.client
import json
import tempfile
import threading
import unittest
from pathlib import Path
from datetime import datetime, timedelta
from unittest.mock import patch

from scripts import evaluate_050, evaluate_051, evaluate_053
from service import app, board, intake

NOW = datetime.fromisoformat(evaluate_050.AT)


class ConditionalIntake(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        _, cls.data, _ = evaluate_053.fixtures()
        cls.source = cls.data["notices"][18]["source"]
        cls.profile = {**board.profile(cls.data["profile"]), "version": 1}

    def test_twenty_notices(self):
        before, after = [], []
        for n in self.data["notices"]:
            expected = self.data["expected"][n["id"]]["action"]
            old = evaluate_051.policy(n, self.profile)
            with patch.object(evaluate_051, "conditions", intake):
                new = evaluate_051.policy(n, self.profile)
            if n["id"] == "C19":
                self.assertEqual((old["action"], new["action"]), ("RECOMMEND", "DEFER"))
                self.assertEqual(new["approval"], "none")
            else:
                self.assertEqual(old, new, n["id"])
            before.append(old["action"] == expected)
            after.append(new["action"] == expected)
        self.assertEqual((sum(before), sum(after)), (15, 16))

    def test_confirm_applicable_requirements(self):
        state = board.starter("mine", NOW)
        fields = intake.classify(self.source)
        self.assertEqual(fields["department"], "unknown")
        self.assertIn("other_unknown", fields["rules"])
        # A manual form with unchecked flags must not discard the qualification.
        fields.update(department="", rules=["undergraduate"], source=self.source,
                      title="실습", org="주관", topics=["ai_agent"], docs=["신청서"],
                      deadline=evaluate_050.END)
        uid = board.mutate(state, "save", intake.for_save(fields), NOW, "mine")
        item = board.find(state, uid)
        self.assertEqual(item["decision"], "DEFER")
        rows = {r["key"]: r for r in intake.questions(item)}
        self.assertIn("비편입생", rows["remaining"]["label"])
        self.assertIn("초급부터", rows["remaining"]["quote"])
        for major, applicable, expected in [
            ("no", "unknown", "SILENT"), ("unknown", "yes", "DEFER"),
            ("yes", "unknown", "DEFER"), ("yes", "no", "SILENT"),
            ("yes", "yes", "RECOMMEND"), ("yes", "no", "RETRACT"),
        ]:
            answers = dict(department=major, remaining=applicable)
            board.mutate(state, "clarify", dict(id=uid, stamp=item["stamp"], answers=answers),
                         NOW, "mine")
            self.assertEqual(item["decision"], expected)
            if expected != "RECOMMEND":
                self.assertIsNone(item["artifact"])

    def test_web_manual_entry_and_reapproval(self):
        tmp = self.enterContext(tempfile.TemporaryDirectory())
        server = app.serve(Path(tmp) / "demo.db")
        self.addCleanup(server.server_close)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.shutdown)

        def post(op, data, rev=0):
            conn = http.client.HTTPConnection(*server.server_address, timeout=4)
            try:
                conn.request("POST", "/api", json.dumps(dict(space="mine", op=op, data=data, rev=rev)),
                             {"Content-Type": "application/json", "X-NextMove": server.secret})
                response = conn.getresponse()
                payload = json.load(response)
                self.assertEqual(response.status, 200, payload)
                return payload
            finally:
                conn.close()

        fields = post("deadline", {"source": self.source})["fields"]
        self.assertEqual(fields["department"], "unknown")
        deadline = (board.clock() + timedelta(days=5)).strftime("%Y-%m-%dT18:00")
        data = dict(source=self.source, title="실습", org="주관", docs=["목록"],
                    kind="non_kdt", rules=["undergraduate"], topics=["ai_agent"], deadline=deadline)
        s = post("save", data)
        item = s["items"][0]
        self.assertEqual(item["decision"], "DEFER")
        args = dict(id=item["id"], stamp=item["stamp"])
        questions = post("questions", args, s["rev"])
        self.assertEqual({q["key"] for q in questions["questions"]}, {"department", "remaining"})
        s = post("clarify", dict(**args, answers=dict(department="yes", remaining="yes")), s["rev"])
        self.assertEqual(s["items"][0]["decision"], "RECOMMEND")
        args["stamp"] = s["items"][0]["stamp"]
        s = post("approve", args, s["rev"])
        self.assertEqual(s["items"][0]["approval"], "approved")
        data.update(id=item["id"], source=self.source.replace("초급", "중급"))
        changed = post("save", data, s["rev"])["items"][0]
        self.assertNotEqual(changed["approval"], "approved")
        self.assertNotIn("answers", changed)
        self.assertNotEqual(changed["decision"], "RECOMMEND")

    def test_modality_and_scope(self):
        for source in ("컴퓨터공학과 재학생 우대", "모든 학과 재학생",
                       "학부재학생 대상", "편입생은 이수 면제", "편입생도 지원 가능",
                       "편입생은 이수 필수가 아님", "편입생은 초급 이수 우대"):
            self.assertEqual(intake.requirements(source), ("", ""), source)
        source = "지원 자격: 경영학과 재학생. 편입생의 경우 기초과목 이수해야 합니다."
        self.assertTrue(all(intake.requirements(source)))
