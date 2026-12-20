import json
from datetime import timedelta
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch

from scripts.checks import preparation as check
from service import agent, board, preparation as plans, scout


class PlanTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.db = scout.WatchBoard(Path(tmp.name)/"test.db")
        self.state, self.item, self.data = check.fixture(self.db)
        self.rev = self.state["rev"]
        self.now = check.NOW
        self.pool = plans.Plans(self.db, lambda: self.now)

    def preview(self, tasks=check.MOCK):
        with patch.object(agent, "available", return_value="mock"), patch.object(
                plans.plan_agent, "propose", return_value=(tasks, [])):
            return self.pool.preview("demo", self.data, self.rev)

    def resolve(self, preview, approve=True):
        return self.pool.resolve("demo", dict(token=preview["token"], approve=approve), self.rev)

    def test_real_graph_fake_transport(self):
        result = check.exercise()
        self.assertTrue(result["complete"] and all(result["scores"].values()))
        self.assertEqual(result["requests"], 0)
        self.assertEqual([r["tool"] for r in result["trace"]], ["read_application", "submit_plan"])
        client = Mock()
        root = check.publish(client)
        self.assertEqual(client.create_run.call_count, 5)
        self.assertEqual(client.create_feedback.call_count, len(result["scores"]))
        self.assertTrue(all(str(c.kwargs["trace_id"]) == root for c in client.create_run.call_args_list))
        self.assertNotIn("윤정", str(client.mock_calls))

    def test_no_save_without_confirmation_and_reuse(self):
        preview = self.preview()
        self.assertEqual(self.resolve(preview, False)["rev"], self.rev)
        with self.assertRaises(board.Bad):
            self.resolve(preview)

    def test_approval_stores_only_output_and_revocation_clears(self):
        saved = self.resolve(self.preview())
        item = board.find(saved, self.item["id"])
        self.assertEqual(item["approval"], "pending")
        self.assertEqual(item["plan"][0]["day"], "2026-12-21")
        self.assertNotIn("부스 장식", json.dumps(saved, ensure_ascii=False))
        changed = self.db.action("demo", "scenario", {"step":"earlier"}, saved["rev"], self.now)
        self.assertNotIn("plan", board.find(changed, item["id"]))

    def test_late_approval_after_rejection(self):
        preview = self.preview()
        self.db.action("demo", "reject", self.data, self.rev, self.now)
        with self.assertRaises(board.Conflict):
            self.resolve(preview)

    def test_midnight(self):
        preview = self.preview()
        self.now += timedelta(days=1)
        with self.assertRaises(board.Conflict):
            self.resolve(preview)

    def test_cannot_approve_in_another_space_or_replace_plan(self):
        token = self.preview()["token"]
        req = dict(token=token, approve=True, tasks=[{"action": "changed"}])
        with self.assertRaises(board.Bad):
            self.pool.resolve("mine", req, self.rev)
        saved = self.pool.resolve("demo", req, self.rev)
        self.assertEqual(board.find(saved, self.item["id"])["plan"][0]["action"], check.MOCK[0]["action"])
        cleared = self.db.action("demo", "clear_plan", {"id":self.item["id"]}, saved["rev"], self.now)
        self.assertNotIn("plan", board.find(cleared, self.item["id"]))

    def test_schedule_rejection_keeps_approved_work(self):
        saved = self.resolve(self.preview())
        db = self.db
        rejected = db.action("demo", "reject", self.data, saved["rev"], self.now)
        again = db.action("demo", "reopen", self.data, rejected["rev"], self.now)
        for state in (rejected, again):
            self.assertEqual(board.find(state, self.item["id"])["plan"], board.find(saved, self.item["id"])["plan"])

    def test_finished_items(self):
        doc = self.item["docs"][0]
        state = self.db.action("demo", "check", dict(id=self.item["id"], doc=doc), self.rev, self.now)
        self.rev = state["rev"]
        tasks = self.preview([dict(check.MOCK[1], document=1)])["tasks"]
        self.assertEqual([r["doc"] for r in tasks], [self.item["docs"][1]])
        self.assertEqual(tasks[0]["day"], "2026-12-21")

    def test_preconfigured_busy_days_and_settings_invalidation(self):
        db = self.db
        state = db.action("mine", now=self.now)
        settings = dict(enabled=False, sites=["af"], interval=6, busyDays=["2026-12-21"])
        state = db.action("mine", "settings", settings, state["rev"], self.now)
        db.collector = lambda *_: (scout.scenario(self.now, "start"), [])
        state = db.scan(now=self.now)
        a = next(i for i in state["items"] if i["decision"]=="RECOMMEND")
        data = dict(self.data, id=a["id"], stamp=a["stamp"])
        with patch.object(agent,"available",return_value="mock"), patch.object(
                plans.plan_agent,"propose",return_value=(check.MOCK, [])):
            draft = self.pool.preview("mine", data, state["rev"])
        self.assertEqual(draft["tasks"][0]["day"], "2026-12-23")
        saved = self.pool.resolve("mine", dict(token=draft["token"], approve=True), state["rev"])
        settings["busyDays"].append("2026-12-23")
        updated = db.action("mine","settings",settings,saved["rev"],self.now)
        self.assertNotIn("plan", board.find(updated, a["id"]))

    def test_skips_closed_or_inactive(self):
        self.now += timedelta(days=8)
        with self.assertRaises(board.Bad):
            self.preview()

    def test_no_hallucinated_reference(self):
        self.data["experience"] = ""
        with self.assertRaises(board.Bad):
            self.preview()
        self.data["experience"] = "j@example.com"
        with self.assertRaises(board.Bad):
            self.preview()
        self.data["experience"] = check.EXPERIENCE
        with self.assertRaises(board.Bad):
            self.preview(check.MOCK[::-1])

    def test_zero_evidence_and_busy_days(self):
        self.data.update(experience="", days=[(self.now.date()+timedelta(days=i)).isoformat() for i in range(7)])
        tasks = self.preview([dict(t, experience=0, action=t["action"].split("에")[0]+"에 쓸 소재를 확인하세요.")
                              for t in check.MOCK])["tasks"]
        self.assertEqual([(r["day"], r["experience"]) for r in tasks], [("", 0), ("", 0)])

    def test_duplicate_and_cross_document_guard(self):
        tasks = self.preview([dict(t, action="프로젝트 기획서를 작성하세요.") for t in check.MOCK])["tasks"]
        self.assertFalse(any(t["ai"] for t in tasks))
        self.assertNotEqual(tasks[0]["action"], tasks[1]["action"])
        tasks = self.preview([dict(check.MOCK[0], action="프로젝트 기획서를 작성하세요."), check.MOCK[1]])["tasks"]
        self.assertEqual([t["ai"] for t in tasks], [False, True])
