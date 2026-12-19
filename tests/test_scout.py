import tempfile
import unittest
from unittest.mock import patch
from datetime import datetime, timedelta
from pathlib import Path

from service import board, scout

NOW = datetime(2026, 12, 19, 11, 0, tzinfo=board.KST)


class Watch(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / "test.db"
        self.rows = scout.scenario(NOW, "start")
        self.calls = 0
        self.db = scout.WatchBoard(self.path, self.collect)

    def collect(self, sites, now, previous):
        self.calls += 1
        return self.rows, []

    def act(self, op, **data):
        return self.db.action("mine", op, data, self.db.action("mine", now=NOW)["rev"], NOW)

    def scan(self):
        self.s = self.db.scan(NOW)
        self.r = self.s["radar"]
        self.cards = list(self.r["cards"].values())
        return self.s["items"][0] if self.s["items"] else {}

    def test_cycle(self):
        item = self.scan()
        self.assertEqual([c["decision"] for c in self.cards], ["SILENT", "DEFER", "RECOMMEND"])
        self.assertEqual(self.r["alerts"], 1)
        self.assertEqual(len(self.s["items"]), 1)
        self.act("approve", id=item["id"], stamp=item["stamp"])
        self.act("read")
        self.rows[2]["source"] += "\n문의처 안내"
        self.assertEqual(self.scan()["approval"], "approved")
        self.assertFalse(any(c.get("unread") for c in self.cards))
        self.assertEqual(self.r["alerts"], 0)
        self.rows = scout.scenario(NOW, "earlier")
        new = self.scan()
        self.assertEqual((new["decision"], new["approval"]), ("UPDATE", "pending"))
        with self.assertRaises(board.Bad):
            self.act("approve", id=item["id"], stamp=item["stamp"])
        self.rows = scout.scenario(NOW, "lost")
        self.assertEqual(self.scan()["decision"], "RETRACT")
        self.assertEqual(self.cards[2]["decision"], "RETRACT")
        self.assertIsNone(self.s["items"][0]["artifact"])
        self.scan()
        self.assertEqual(self.r["alerts"], 0)
        self.assertEqual(len(scout.WatchBoard(self.path).action("mine", now=NOW)["radar"]["history"]), 3)

    def test_scheduler_and_overlap(self):
        self.db.scan(NOW, True)
        self.assertEqual(self.calls, 0)
        self.act("settings", enabled=True, interval=3, sites=["af"])
        for h in (0, 1, 3):
            self.db.scan(NOW + timedelta(hours=h), True)
        self.assertEqual(self.calls, 2)
        with self.db.scanning, self.assertRaises(board.Bad):
            self.db.scan(NOW)
        self.act("settings", enabled=False, interval=3, sites=["af"])
        self.db.scan(NOW + timedelta(days=1), True)
        self.assertEqual(self.calls, 2)

    def test_calendar_and_profile(self):
        item = self.scan()
        self.assertEqual(item["decision"], "RECOMMEND")
        r = self.act("settings", enabled=False, interval=6, sites=["af"], busyDays=["2027-01-09"])
        self.assertFalse(r["items"][0]["artifact"])
        self.assertEqual(r["radar"]["history"][0]["decision"], "RETRACT")
        r = self.act("settings", enabled=False, interval=6, sites=["af"], busyDays=["2026-12-26"])
        self.assertEqual(r["items"][0]["decision"], "RECOMMEND")
        profile = self.s["profile"]
        r = self.act("profile", **dict(profile, advanced_kdt_used=True))
        self.assertEqual(r["items"][0]["decision"], "RETRACT")
        self.assertEqual(r["radar"]["history"][0]["decision"], "RETRACT")

    def test_closed_missing_failure(self):
        saved = self.scan()
        self.rows = []
        self.assertEqual(self.scan()["stamp"], saved["stamp"])
        self.rows = scout.scenario(NOW, "start")
        self.rows[2]["source"] += "\n접수 종료"
        self.assertFalse(self.scan()["artifact"])
        self.rows[2]["source"] = self.rows[2]["source"].split("접수 마감")[0]
        self.assertFalse(self.scan()["artifact"])
        self.rows = scout.scenario(NOW, "start")
        self.assertEqual(self.scan()["decision"], "RECOMMEND")

    def test_feedback_and_applied(self):
        item = self.scan()
        key = self.cards[0]["key"]
        s = self.act("feedback", key=key, value="more")
        self.assertEqual(s["radar"]["cards"][key]["decision"], "SILENT")
        self.assertEqual(s["radar"]["cards"][self.cards[2]["key"]]["weight"], 1)
        self.act("apply", id=item["id"])
        self.rows = scout.scenario(NOW, "earlier")
        self.assertTrue(self.scan()["applied"])
        self.assertEqual(self.r["alerts"], 0)
        self.act("delete", id=item["id"])
        self.rows = scout.scenario(NOW, "start")
        self.assertFalse(self.scan())
        self.assertEqual(self.r["alerts"], 0)

    def test_manual_and_source_precedence(self):
        row = self.rows[2]
        fields = scout.notice.extract(row)["fields"]
        self.act("save", **dict(fields, title="수동 제목", url=row["url"]+"?utm_source=test"))
        self.rows.insert(0, dict(row, official=False, site="dev"))
        item = self.scan()
        self.assertEqual(len(self.cards), 3)
        self.assertTrue(self.cards[2]["official"])
        self.assertEqual(self.r["alerts"], 0)
        self.rows = scout.scenario(NOW, "earlier")
        self.assertEqual(self.scan()["title"], "수동 제목")
        self.assertIsNone(self.s["items"][0]["artifact"])

    def test_hidden_and_rejected(self):
        item = self.scan()
        self.act("reject", id=item["id"], stamp=item["stamp"])
        self.act("feedback", key=self.cards[2]["key"], value="hide")
        self.rows = scout.scenario(NOW, "earlier")
        self.assertEqual(self.scan()["approval"], "rejected")
        self.assertEqual(self.r["alerts"], 0)

    def test_public_snapshot(self):
        s = self.db.action("demo", "scenario", {"step":"public"}, 0, NOW)
        rows = list(s["radar"]["cards"].values())
        self.assertEqual(len(rows), 5)
        self.assertEqual(s["radar"]["alerts"], 0)
        self.assertEqual(rows[0]["fields"]["deadline"], "2027-01-07T18:00")
        self.assertIn("2027.02.22", rows[0]["activity"][0])
        self.assertTrue(rows[2]["closed"])
        self.assertFalse(rows[4]["fields"]["deadline"])

    def test_optional_review_is_once(self):
        self.act("settings", enabled=False, interval=6, sites=["af"], autoReview=True)
        with patch.object(scout.agent, "available", return_value="local"), patch.object(
                scout.context_review, "review", return_value={"tasks":["지원서 준비"],"action":"RECOMMEND"}) as model:
            with patch.object(board, "clock", return_value=NOW):
                self.assertEqual(self.scan()["approval"], "pending")
                self.assertTrue(self.scan()["ai"])
                model.assert_called_once()

    def test_recheck_expired(self):
        initial = self.scan()
        later = self.db.action("mine", now=NOW + timedelta(days=9))
        self.assertEqual(later["items"][0]["reason"], "CLOSED")
        self.assertFalse(later["items"][0]["artifact"])
        self.assertEqual(later["radar"]["history"][0]["decision"], "RETRACT")
        self.assertEqual(initial["decision"], "RECOMMEND")

    def test_approval_restricted(self):
        self.rows = [dict(self.rows[2], official=False)]
        self.assertFalse(self.scan())
        self.assertEqual(self.cards[0]["decision"], "DEFER")
        with self.assertRaises(board.Bad):
            self.act("scenario", step="start")
        with self.assertRaises(board.Bad):
            self.db.action("demo", "scan")
        s = self.db.action("demo", "scenario", {"step":"start"}, 0, NOW)
        self.assertEqual(s["radar"]["alerts"], 1)
        self.assertNotIn("radar", self.db.action("demo", "reset", {}, s["rev"], NOW))
