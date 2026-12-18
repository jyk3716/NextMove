import unittest
from nextmove.evidence import local_context, parse_notice
from nextmove.feedback import checklist_for, verified_message
from nextmove.runtime import context, read_fixture
from tests.samples import PROFILE, EVENTS


class FeedbackTests(unittest.TestCase):
    def inputs(self, n):
        event = EVENTS[n - 1]
        raw, prev, profile = context(event, PROFILE, None)
        faq = read_fixture("faqs", event["faq"]) if event.get("faq") else ""
        return local_context(raw, faq, parse_notice(raw), profile, prev, event)

    def test_explicit_failure_cannot_be_unknown(self):
        a = self.inputs(3)
        self.assertEqual(a["확정된 불충족 항목"], ["regular_unused"])
        self.assertEqual(a["정보 부족으로 미확인인 항목"], [])
        b = self.inputs(5)
        self.assertEqual(b["확정된 불충족 항목"], [])
        self.assertEqual(
            b["정보 부족으로 미확인인 항목"], ["card_holder", "prior_training_unknown"]
        )

    def test_summary_independent_of_incorrect_model_rationale(self):
        a = verified_message(
            dict(
                reason="ELIGIBILITY_CONFLICT",
                assessment={"rationale": "미확인이므로 보류"},
                condition_checks=self.inputs(3)["지원 요건 대조"],
            )
        )
        self.assertIn("이미 수료", a)
        self.assertNotIn("보류", a)
        b = verified_message(
            dict(
                reason="ELIGIBILITY_UNCONFIRMED",
                condition_checks=self.inputs(5)["지원 요건 대조"],
            )
        )
        self.assertIn("카드 보유", b)
        self.assertIn("재참여", b)
        self.assertNotIn("불충족", b)

    def test_changed_deadline_not_overdue(self):
        a = self.inputs(6)
        self.assertEqual(a["모집 상태"], "마감 전")
        self.assertEqual(a["제출물 명칭"], ["참가 신청서", "프로젝트 아이디어 1쪽"])
        msg = verified_message(
            dict(
                reason="DEADLINE_CHANGED",
                artifact=dict(
                    deadline=a["현재 마감"],
                    previous_deadline=a["이력"]["이전 마감"],
                    prepare_by="2026-12-19 18:00 KST",
                ),
            )
        )
        self.assertIn("12-19", msg)
        self.assertNotIn("지났", msg)

    def test_advanced_preference_message(self):
        r = verified_message(
            dict(
                reason="PREFERENCE_CHANGED",
                condition_checks=self.inputs(11)["지원 요건 대조"],
            )
        )
        self.assertIn("심화", r)
        self.assertIn("선호", r)

    def test_unsupported_tasks_not_shown_even_if_document_named(self):
        for tasks in (
            [],
            ["신청서 제출하고 10만원 결제", "기존 개발 포트폴리오 준비"],
            ["신청서 준비"] * 2,
            ["이전 추천 확인"],
        ):
            self.assertEqual(
                checklist_for("신청서와 기존 개발 포트폴리오", tasks),
                (["신청서 준비", "기존 개발 포트폴리오 준비"], "notice"),
            )
        self.assertEqual(
            checklist_for(
                "신청서와 기존 개발 포트폴리오",
                ["신청서 작성", "기존 개발 포트폴리오 준비"],
            )[1],
            "model_draft",
        )
