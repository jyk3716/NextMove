import unittest
from nextmove.policy import assess, InvalidAssessment
from nextmove.runtime import read_fixture
from nextmove.store import Store
from tests.samples import EVENTS, PROFILE, sample


def evaluate(index, profile=None, prior=None, edit=None, event=None):
    e = event or EVENTS[index]
    a = sample(e)
    if edit:
        edit(a)
    return assess(
        profile or PROFILE,
        e,
        read_fixture("notices", e["file"]),
        read_fixture("faqs", e["faq"]) if e.get("faq") else "",
        prior,
        a,
    )


class PolicyTests(unittest.TestCase):
    def test_01_recommend(self):
        self.assertEqual(evaluate(0)["decision"], "RECOMMEND")
        self.assertEqual(evaluate(0)["artifacts"], 1)

    def test_02_cosmetic_duplicate(self):
        self.assertEqual(
            evaluate(1, prior=evaluate(0))["reason"], "ALREADY_RECOMMENDED"
        )

    def test_03_regular_excluded(self):
        self.assertEqual(evaluate(2)["eligibility"], "INELIGIBLE")
        self.assertEqual(evaluate(2)["decision"], "SILENT")

    def test_04_advanced_allowed(self):
        self.assertEqual(evaluate(3)["decision"], "RECOMMEND")

    def test_05_card_unknown(self):
        self.assertEqual(evaluate(4)["decision"], "DEFER")

    def test_regular_counterfactual(self):
        p = {**PROFILE, "regular_kdt_completed": False}
        self.assertEqual(evaluate(2, p)["decision"], "RECOMMEND")

    def test_advanced_counterfactual(self):
        p = {**PROFILE, "advanced_kdt_used": True}
        self.assertEqual(evaluate(3, p)["decision"], "SILENT")

    def test_advanced_unknown(self):
        p = {**PROFILE, "advanced_kdt_used": None}
        self.assertEqual(evaluate(3, p)["decision"], "DEFER")

    def test_goal_counterfactual(self):
        p = {**PROFILE, "goals": ["backend"]}
        self.assertEqual(evaluate(0, p)["reason"], "GOAL_MISMATCH")

    def test_card_course_confirmed_eligible(self):
        event = EVENTS[4]
        raw = read_fixture("notices", event["file"]).replace(
            "기존 KDT 수강자의 참여 가능 여부는 명시하지 않음.",
            "기존 KDT 수강자도 참여할 수 있습니다.",
        )
        a = sample(event)
        qualifier = raw.splitlines()[2]
        a["rules"] = [
            {"kind": "card_holder", "quote": qualifier},
            {"kind": "no_training_restriction", "quote": qualifier},
        ]
        profile = {**PROFILE, "card_holder": True}
        self.assertEqual(
            assess(profile, event, raw, "", None, a)["decision"], "RECOMMEND"
        )

    def test_missing_advanced_rule(self):
        self.assertEqual(
            evaluate(3, edit=lambda a: a["rules"].pop())["decision"], "DEFER"
        )

    def test_unsupported_quote(self):
        with self.assertRaises(InvalidAssessment):
            evaluate(0, edit=lambda a: a.update(type_quote="실제로 없는 내용"))

    def test_deadline_mismatch(self):
        with self.assertRaises(InvalidAssessment):
            evaluate(0, edit=lambda a: a.update(deadline="2026-12-30 00:00 KST"))

    def test_closed(self):
        self.assertEqual(
            evaluate(0, event={**EVENTS[0], "at": "2026-12-23T16:00:00+09:00"})[
                "reason"
            ],
            "CLOSED",
        )

    def test_version_change(self):
        self.assertEqual(
            evaluate(1, {**PROFILE, "version": 2}, prior=evaluate(0))["decision"],
            "RECOMMEND",
        )

    def test_persist_history_through_duplicate(self):
        s = Store(":memory:")
        try:
            s.record(evaluate(0))
            s.record(evaluate(1, prior=s.latest("hackathon")))
            self.assertEqual(s.latest("hackathon")["event_id"], "evt-01")
            self.assertEqual(s.count(), 2)
        finally:
            s.close()


if __name__ == "__main__":
    unittest.main()
