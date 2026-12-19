from datetime import date, datetime
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from service import linked, scout, board


class RegistrationDayTests(unittest.TestCase):
    def test_local_day_changes_without_new_html(self):
        start = datetime(2026, 12, 19, 13, 59, tzinfo=board.KST)
        row = dict(official=True, title="AI 개발 대회", org="대회", source="대학생 모집",
                   url="https://example.org/event", links=["rules"], site="dev")
        def inspect(_, card):
            card.update(until="2026-12-19", zone="ET", verified=True,
                        condition="international_student", proof="참가 등록")
            card["fields"].update(deadline="", topics=["ai_agent"])
            return card
        with tempfile.TemporaryDirectory() as directory, patch.object(linked, "inspect", inspect):
            db = scout.WatchBoard(Path(directory)/"test.db", lambda *_: ([row], []))
            initial = db.action("mine", now=start)
            p = dict(initial["profile"], education="student", adult="yes", goals=["ai_agent"])
            db.action("mine", "profile", p, initial["rev"], now=start)
            key = scout.identity(row["url"])
            first = db.scan(start)["radar"]["cards"][key]
            self.assertEqual(first["decision"], "RECOMMEND")
            at = start.replace(hour=14, minute=0)
            same_day = db.action("mine", now=at)["radar"]["cards"][key]
            self.assertEqual(same_day["decision"], "RETRACT")
            self.assertIn("오늘이 마감일", same_day["reason"])
            self.assertFalse(same_day["expired"])
            self.assertEqual(db.action("mine", now=at)["radar"]["cards"][key], same_day)
            last = db.scan(at.replace(day=20))["radar"]["cards"][key]
            self.assertEqual(last["decision"], "SILENT")
            self.assertTrue(last["expired"])

    def test_registration_wins_over_later_deliverable(self):
        page = "Schedule (all times ET) Now to Dec 19: Registration open"
        rules = ("Kickoff: December 19, 2026, 12:00 PM ET Open to current students including undergraduate "
                 "worldwide. Teams of 1 to 4 participants. Submission deadline: December 27, 2026.")
        until, proof = linked._registration_day(page, rules, False)
        self.assertEqual(until, date(2026,12,19))
        self.assertNotIn("27", proof)
        for invalid in [page.replace("19", "20"), page + page, page.replace("ET", "IST")]:
            self.assertIsNone(linked._registration_day(invalid, rules, False))
        self.assertIsNone(linked._registration_day(page, rules.replace("1 to 4", "2 to 4"), False))

    def test_ambiguous_time_never_makes_a_timestamp(self):
        page = "Deadline: Dec 31, 2026 @ 8:45pm IST Build until December 31, 2026"
        rules = "submission window ending December 31, 2026. Participants may enter individually"
        self.assertIsNone(linked.devpost_deadline(page))
        until, proof = linked._registration_day(page, rules, True)
        self.assertIn("IST", proof)
        self.assertEqual(until, date(2026,12,31))
        self.assertIsNone(linked._registration_day(page, rules.replace("31", "30"), True))
        self.assertIsNone(linked._registration_day(page + " Registration closes", rules, True))

    def test_profile_and_expiry(self):
        card = dict(fields=dict(topics=["ai_agent"]), condition="international_student", proof="현지 마감일",
                    until="2026-12-19", zone="ET")
        p = dict(goals=["ai_agent"], education="student", adult="yes")
        now = datetime(2026,12,19,13)
        self.assertEqual(linked.day_decision(card,p,now)[0], "RECOMMEND")
        self.assertEqual(linked.day_decision(card,p,now.replace(hour=14))[0], "DEFER")
        self.assertEqual(linked.day_decision(card,p,now.replace(day=20,hour=14))[0], "SILENT")
        for other in (dict(p,education="graduate"), dict(p,adult="unknown")):
            self.assertEqual(linked.day_decision(card,other,now)[0],"DEFER")
