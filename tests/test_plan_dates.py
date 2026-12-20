"""E65: deterministic scheduling with two competing applications and no live model."""
from datetime import datetime, timedelta
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from service import board, preparation, scout


def days(draft):
    return [task["day"] for task in draft["tasks"]]


class PlanDates(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.now = datetime(2026, 12, 20, 13, tzinfo=board.KST)
        self.db = scout.WatchBoard(Path(tmp.name) / "test.db")
        self.pool = preparation.Plans(self.db, lambda: self.now)
        self.s = self.db.action("mine", now=self.now)
        self.a, self.b = [self.create(title) for title in ("가상 개발 A", "가상 개발 B")]

    def create(self, title):
        docs = ["지원서", "프로젝트 기획서"]
        self.change("save", title=title, org="가상 기관", kind="non_kdt", topics=["ai_agent"],
                    source="AI 에이전트 개발\n제출서류: " + ", ".join(docs), rules=["undergraduate"],
                    docs=docs, deadline="2026-12-23T18:00")
        return next(i["id"] for i in self.s["items"] if i["title"] == title)

    def change(self, op, **params):
        self.s = self.db.action("mine", op, params, self.s["rev"], self.now)

    def preview(self, uid, **kwargs):
        item = preparation.planning_item(self.s, uid, self.now)
        data = dict(id=uid, stamp=item["stamp"], mode="dates", days=[])
        data.update(kwargs)
        return self.pool.preview("mine", data, self.s["rev"])

    def resolve(self, draft, approve=True, space="mine"):
        self.s = self.pool.resolve(space, dict(token=draft["token"], approve=approve), self.s["rev"])

    def test_conflicts_shortage_and_release(self):
        first = self.preview(self.a)
        self.assertEqual(days(first), ["2026-12-20", "2026-12-21"])
        self.assertEqual(days(self.preview(self.b)), days(first))
        self.resolve(first)
        self.assertEqual(days(self.preview(self.a)), days(first))
        second = self.preview(self.b)
        self.assertEqual(second["capacity"]["reserved"], days(first))
        self.assertEqual(days(second), ["2026-12-22", ""])
        self.assertEqual(self.preview(self.b, days=["2026-12-20"])["capacity"]["free"], 1)
        self.assertEqual(days(self.preview(self.b, days=["2026-12-22"])), ["", ""])
        self.change("check", id=self.a, doc="지원서")
        self.assertEqual(days(self.preview(self.b)), ["2026-12-20", "2026-12-22"])
        self.change("clear_plan", id=self.a)
        self.assertEqual(days(self.preview(self.b)), days(first))

    def test_discovered_and_saved_share_capacity(self):
        row = dict(site="dev", org="가상", official=True, title="AI 에이전트 해커톤",
                   url="https://example.org/a", source="참가자격: 제한없음\n팀 구성 필수\n"
                   "접수 기간: 2026.12.19 ~ 2026.12.27\n제출서류: 지원서, 기획서")
        self.change("collected", rows=[row], sites=self.s["radar"]["sites"], scheduled=False, reports=[])
        uid = "found-" + next(iter(self.s["radar"]["cards"]))
        self.resolve(self.preview(self.a))
        other = self.preview(uid)
        self.assertEqual(days(other)[0], "2026-12-22")
        self.resolve(other)
        self.assertEqual(days(self.preview(self.b)), ["", ""])
        self.change("clear_plan", id=uid)
        self.assertEqual(days(self.preview(self.b)), ["2026-12-22", ""])

    def test_last_application_day_matches_midnight_label(self):
        row = dict(site="dev", org="가상", official=True, title="AI 에이전트 해커톤",
                   url="https://example.org/eod", source="참가자격: 재학생\n"
                   "신청 마감: 2026.12.21(월) 밤 12시\n제출서류: 지원서, 기획서")
        self.change("collected", rows=[row], sites=self.s["radar"]["sites"], scheduled=False, reports=[])
        uid = next(iter(self.s["radar"]["cards"].values()))["item"]
        self.assertEqual(board.find(self.s, uid)["deadline"], "2026-12-22T00:00")
        self.assertEqual(days(self.preview(uid)), ["2026-12-20", ""])

    def test_no_inference_or_client_supplied_edits(self):
        with patch.object(preparation, "workflow", side_effect=AssertionError), \
                patch.object(preparation.agent, "available", side_effect=AssertionError):
            draft = self.preview(self.a)
            self.assertEqual(draft["trace"], [])
            draft["tasks"][0].update(action="편집", day="2026-12-25")
            self.resolve(draft)
        saved = board.find(self.s, self.a)
        self.assertNotEqual(saved["plan"][0]["action"], "편집")
        self.assertEqual(saved["plan"][0]["day"], "2026-12-20")
        self.assertEqual(saved["approval"], "pending")

    def test_rejection_scope_and_invalid_input(self):
        draft = self.preview(self.a)
        with self.assertRaises(board.Bad):
            self.resolve(draft, space="demo")
        self.resolve(draft, False)
        self.assertFalse(board.find(self.s, self.a).get("plan"))
        with self.assertRaises(board.Bad):
            self.resolve(draft)
        for invalid in [dict(mode="unknown"), dict(days=["2026-02-30"])]:
            with self.assertRaises(board.Bad):
                self.preview(self.a, **invalid)

    def test_day_and_revision(self):
        with self.assertRaises(board.Conflict):
            self.preview(self.a, stamp="stale")
        left, right = self.preview(self.a), self.preview(self.b)
        rev = self.s["rev"]
        self.resolve(left)
        with self.assertRaises(board.Conflict):
            self.pool.resolve("mine", dict(token=right["token"], approve=True), rev)
        draft = self.preview(self.b)
        self.now += timedelta(days=1)
        with self.assertRaises(board.Bad):
            self.resolve(draft)

    def test_ai_uses_same_calendar_and_reuses_actions(self):
        self.resolve(self.preview(self.a))
        steps = [dict(document=i, experience=0, action=doc+" 양식을 확인하세요.")
                 for i, doc in enumerate(["지원서", "프로젝트 기획서"], 1)]
        with patch.object(preparation.agent, "available", return_value="mock"), \
                patch.object(preparation.plan_agent, "propose", return_value=(steps, [])):
            draft = self.preview(self.b, mode="ai", experience="")
        self.assertEqual(days(draft), ["2026-12-22", ""])
        self.assertTrue(draft["tasks"][0]["ai"])
        self.resolve(draft)
        self.change("clear_plan", id=self.a)
        revised = self.preview(self.b)
        self.assertEqual(days(revised), ["2026-12-20", "2026-12-21"])
        self.assertEqual(revised["tasks"][0]["action"], steps[0]["action"])
