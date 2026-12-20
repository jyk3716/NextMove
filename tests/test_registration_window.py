"""Registration windows advance on a board read, even with automatic scans off."""
from datetime import datetime, timedelta
from pathlib import Path
import tempfile
import unittest

from service import board, briefing, scout, notice


class WindowTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.db = scout.WatchBoard(Path(folder.name)/"test.db")
        self.now = datetime(2026, 12, 20, 13, tzinfo=board.KST)
        self.start = self.now + timedelta(days=1)
        self.end = "2026.12.24 18:00"

    def row(self, period):
        return dict(site="dev", org="예시", official=True, title="AI 에이전트 해커톤",
                    url="https://example.org/entry",
                    source="참가자격: 재학생\n접수 기간: "+period+"\n제출서류: 지원서")

    def load(self, when, period=""):
        s = self.db.action("mine", now=when)
        if period:
            payload = dict(rows=[self.row(period)], sites=s["radar"]["sites"], scheduled=False, reports=[])
            s = self.db.action("mine", "collected", payload, s["rev"], when)
        briefing.present(s)
        c, = s["radar"]["cards"].values()
        return s, c

    def test_not_early_or_twice(self):
        period = "2026.12.21(월) 오후 1시 ~ " + self.end
        for when in [self.now, self.start - timedelta(minutes=1)]:
            state, card = self.load(when, period)
            self.assertTrue(card["waitingForStart"])
            self.assertFalse(state["items"] or state["radar"]["history"])
            self.assertFalse(card["brief"]["ready"] or card["brief"]["conditional"])
        for when, body in [(self.start, ""), (self.start, period), (self.start+timedelta(hours=1), "")]:
            state, card = self.load(when, body)
            self.assertEqual(card["decision"], "RECOMMEND")
            self.assertEqual(len(state["radar"]["history"]), 1)
            self.assertEqual(len(state["items"]), 1)
        _, card = self.load(datetime(2026,12,24,18,tzinfo=board.KST))
        self.assertTrue(card["brief"]["ended"])

    def test_postponement_releases_old_schedule(self):
        s, c = self.load(self.now, "2026.12.19 13:00 ~ " + self.end)
        self.db.action("mine", "approve", dict(id=c["item"], stamp=s["items"][0]["stamp"]), s["rev"], self.now)
        s, c = self.load(self.now, "2026.12.21 13:00 ~ " + self.end)
        self.assertTrue(c["waitingForStart"])
        self.assertIsNone(s["items"][0]["artifact"])
        self.assertTrue(any("접수 시작" in x for x in c["changes"]))
        s, c = self.load(self.start)
        self.assertEqual(s["items"][0]["approval"], "pending")
        self.assertFalse(c["waitingForStart"])

    def test_date_only_no_invented_clock(self):
        s, c = self.load(self.now, "2026.12.21 ~ 2026.12.24")
        self.assertEqual(c["opens"], "2026-12-21")
        self.assertNotIn("startsAt", c)
        self.assertTrue(c["waitingForStart"])
        s, c = self.load(self.start)
        self.assertFalse(c["waitingForStart"] or s["items"])
        self.assertEqual(c["brief"]["deadline"], "2026-12-24")

    def test_unrelated_ambiguous_or_partial_start(self):
        for period in ["~ " + self.end, self.end, "2026.12.21(화) ~ " + self.end,
                       "2026.12.21 12:00 PST ~ "+self.end, "공고일 ~ "+self.end,
                       "2026.12.26 ~ "+self.end, "12.21 ~ "+self.end,
                       self.end+"\n행사 일정: 2026.12.25 ~ 2026.12.26"]:
            row = self.row(period)
            card = dict(row, **notice.extract(row))
            self.assertEqual(briefing.registration_start(card), "", period)

    def test_old_snapshot_and_cross_year(self):
        row = self.row("2026.12.29 14:00 ~ 2027.01.02 18:00")
        card = dict(row, **notice.extract(row))
        scout.set_registration_start(card)
        self.assertEqual(card["startsAt"], "2026-12-29T14:00")
        for key in ["verified", "poster", "manual", "truncated"]:
            self.assertFalse(briefing.registration_start(dict(card, **{key:True})))

    def test_legacy_record_at_rescan(self):
        row = self.row("2026.12.21 13:00 ~ " + self.end)
        s = board.starter("mine", self.now)
        s.update(radar=scout.initial())
        scout.ingest(s, [row], [], self.now)
        card, = s["radar"]["cards"].values()
        for key in ("registrationStart", "opens", "startsAt", "waitingForStart"):
            card.pop(key)
        card["decision"] = "DEFER"
        scout.ingest(s, [row], [], self.now)
        card, = s["radar"]["cards"].values()
        self.assertTrue(card["waitingForStart"])
        self.assertEqual(card["decision"], "SILENT")
