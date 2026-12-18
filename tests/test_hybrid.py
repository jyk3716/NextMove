import unittest

from service import agent
from service import board
from service.extraction import classify, conflicts, selection_reason


class HybridTests(unittest.TestCase):
    def test_enum_dump(self):
        src = "인공지능 실습. 신청하려면 별도 확인 필요"
        draft = {
            "kind": "non_kdt",
            "topics": ["ai_agent"],
            "rules": list(board.LABELS),
            "docs": [],
            "title": "",
            "org": "",
            "deadline_quote": "",
            "eligibility_quote": src,
        }
        out = agent.finalize(src, draft, diagnostics=True)
        self.assertEqual(out["rules"], ["other_unknown"])
        self.assertIn("모순", str(out["notices"]))
        self.assertEqual(out["diagnostics"]["raw"], draft)
        self.assertEqual(out["topics"], ["other"])
        self.assertEqual(out["topic_suggestions"], ["ai_agent"])

    def test_unverified_topic_is_not_a_match(self):
        draft = {
            "kind": "non_kdt",
            "topics": ["ai_agent", "nlp"],
            "rules": [],
            "eligibility_quote": "",
        }
        for source, active, suggestions in [
            ("생성형 AI 아이디어", ["other"], ["ai_agent", "nlp"]),
            ("AI 에이전트", ["ai_agent"], ["nlp"]),
            ("AI 에이전트와 NLP", ["ai_agent", "nlp"], []),
        ]:
            out = classify(source, draft)
            self.assertEqual(out["topics"], active)
            self.assertEqual(out["topic_suggestions"], suggestions)

    def test_selective(self):
        for src, use in [
            ("웹 개발 미출품작", False),
            ("기획 공모전", True),
            ("일반 KDT 백엔드 교육", True),
            ("가" * 2401, False),
        ]:
            self.assertEqual(bool(selection_reason(src, classify(src))), use)

    def test_wrong_quote(self):
        d = {
            "kind": "non_kdt",
            "topics": ["other"],
            "rules": ["card_holder"],
            "eligibility_quote": "웹 서비스",
        }
        x = classify("웹 서비스", d)
        self.assertEqual(x["rules"], ["other_unknown"])
        self.assertTrue(x["notices"])

    def test_alternatives(self):
        self.assertEqual(
            classify("재학생 또는 졸업자")["study_options"], "graduate,student"
        )
        self.assertTrue(conflicts(["regular_unused", "regular_completed"]))
        self.assertFalse(conflicts(classify("재학생 및 기졸업자만")["rules"]))

    def test_negated_card(self):
        for s in ("내일배움카드는 불필요합니다", "내일배움카드가 필요 없는 교육"):
            x = classify(s)
            self.assertEqual(x["kind"], "non_kdt")
            self.assertNotIn("card_holder", x["rules"])
        self.assertIn("card_holder", classify("내일배움카드 보유자")["rules"])

    def test_academic(self):
        x = classify(
            "한빛대·해솔대의 참여학과 재학생\n2025년 8월부터 2026년 2월 졸업자\n학교 추천 필수"
        )
        self.assertEqual(
            (x["schools"], x["department"], x["nomination"]),
            ("한빛대·해솔대", "unknown", "unknown"),
        )
        self.assertEqual((x["grad_from"], x["grad_to"]), ("2025-08", "2026-02"))
        for s in [
            "한빛대 재학생 우대",
            "한빛대 재학생 또는 타 대학 재학생",
            "한빛대 주최 전국 재학생 대회",
            "한빛대 재학생\n새봄대 재학생",
        ]:
            self.assertFalse(classify(s)["schools"])
