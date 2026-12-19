from datetime import date, datetime
import unittest

from service import linked


class RegistrationDayTests(unittest.TestCase):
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
