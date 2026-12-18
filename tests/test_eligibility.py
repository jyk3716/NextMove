import unittest
from datetime import datetime
from service import agent
from service import board
from service.eligibility import compare, OFFER, PROFILE

NOW = datetime.fromisoformat("2026-12-19T10:00:00+09:00")


class EligibilityTests(unittest.TestCase):
    def setUp(self):
        self.s = board.starter("mine", NOW)
        self.d = dict(board.starter("demo", NOW)["items"][0], id=None)

    def act(self, **kwargs):
        board.mutate(self.s, "save", dict(self.d, **kwargs), NOW, "mine")
        return self.s["items"][0]

    def profile(self, **kwargs):
        board.mutate(self.s, "profile", dict(self.s["profile"], **kwargs), NOW, "mine")

    def test_month_bounds_and_missing(self):
        for value, result in [
            ("", "미확인"),
            ("2026-02", "충족"),
            ("2026-08", "충족"),
            ("2026-09", "불충족"),
            ("2025-12", "불충족"),
        ]:
            self.assertEqual(
                compare(
                    dict(graduation_month=value),
                    dict(grad_from="2026-02", grad_to="2026-08"),
                )["graduation_range"],
                result,
            )
        self.assertEqual(self.act(grad_to="2026-12")["decision"], "DEFER")

    def test_conflict_overrides_unknown_and_no_profile_in_prompt(self):
        self.profile(school="소속대학교")
        a = self.act(schools="별빛대·해솔대", rules=["other_unknown"])
        self.assertEqual(a["decision"], "SILENT")
        facts = agent.review_input(a, self.s["profile"], NOW)
        self.assertEqual(facts["확정된 불충족 항목"], ["school_only"])
        self.assertNotIn("소속대학교", str(facts))

    def test_retract_approval_and_reset(self):
        self.profile(school="한빛대학교")
        a = self.act(schools="새봄대, 한빛대", department="yes", nomination="yes")
        self.assertEqual(a["decision"], "RECOMMEND")
        a["approval"] = "approved"
        self.profile(school="한대")
        self.assertEqual(
            (a["decision"], a["approval"], a["nomination"]),
            ("RETRACT", "none", "unknown"),
        )
        self.assertIsNone(a["artifact"])

    def test_legacy_and_edit(self):
        a = self.act()
        for k in OFFER:
            a.pop(k, None)
        for k in PROFILE:
            self.s["profile"].pop(k, None)
        self.profile(name="테스트")
        self.assertEqual(a["decision"], "RECOMMEND")
        self.act(id=a["id"], nomination="no")
        self.assertEqual(a["decision"], "RETRACT")
        self.assertIn("학교 추천", a["message"])

    def test_invalid(self):
        for kw in [
            dict(grad_from="2027-13"),
            dict(grad_to="2026-01", grad_from="2026-10"),
            dict(department="x"),
            dict(schools="가대,,나대"),
        ]:
            with self.assertRaises(board.Bad):
                self.act(**kw)
