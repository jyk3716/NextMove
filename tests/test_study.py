import unittest
from datetime import datetime

from service import board
from service.eligibility import study_match
from service.extraction import classify


class StudyTests(unittest.TestCase):
    def setUp(self):
        self.now = datetime.fromisoformat("2026-12-19T10:00:00+09:00")
        self.state = board.starter("mine", self.now)
        self.form = dict(board.starter("demo", self.now)["items"][0], id=None)

    def save(self, src):
        f = dict(self.form, source=src, **classify(src))
        board.mutate(self.state, "save", f, self.now, "mine")
        return self.state["items"][0]

    def update(self, **kw):
        p = dict(self.state["profile"], **kw)
        board.mutate(self.state, "profile", p, self.now, "mine")

    def test_overlap(self):
        self.update(education="student", graduation_month="2027-08")
        item = self.save("웹 백엔드 졸업예정자만 지원 가능")
        self.assertEqual(item["decision"], "DEFER")
        self.update(expected_graduation="yes")
        self.assertEqual(item["decision"], "RECOMMEND")
        self.assertTrue(
            board.policy_profile(self.state["profile"], ["undergraduate"])[
                "undergraduate"
            ]
        )
        self.update(education="graduate")
        self.assertEqual(item["decision"], "RETRACT")
        self.assertFalse(self.state["profile"]["expected_graduation"])

    def test_leave_and_legacy(self):
        self.update(education="other")
        item = self.save("재학생 또는 휴학생 대상 백엔드 실습")
        self.assertEqual(item["decision"], "DEFER")
        self.update(education="leave")
        self.assertEqual(item["decision"], "RECOMMEND")
        self.update(education="graduate")
        self.assertEqual(item["decision"], "RETRACT")

    def test_or_with_graduation_month(self):
        self.update(
            education="student", expected_graduation="yes", graduation_month="2027-08"
        )
        item = self.save("웹 개발 2026년 8월부터 2027년 2월 졸업자 또는 졸업예정자")
        self.assertEqual(item["checks"]["study_options"], "충족")
        self.assertEqual(item["decision"], "SILENT")
        self.update(education="graduate", graduation_month="2027-02")
        self.assertEqual(item["decision"], "RECOMMEND")

    def test_terms(self):
        for term in [
            "재·휴학생",
            "재학생(휴학생 포함)",
            "재(휴)학생",
            "재학생 및 휴학생",
        ]:
            self.assertEqual(
                set(classify(term)["study_options"].split(",")), {"student", "leave"}
            )
        self.assertEqual(classify("졸업(예정)자")["study_options"], "expected,graduate")
        self.assertEqual(classify("휴학생")["study_options"], "leave")
        for term in [
            "재학생 중 졸업예정자",
            "졸업예정자 제외",
            "휴학생 우대",
            "재학생 또는 직장인",
        ]:
            result = classify(term)
            self.assertEqual(result["study_options"], "")
            self.assertEqual(result["rules"], ["other_unknown"])
        self.assertIn(
            "other_unknown", classify("재학생 또는 졸업자. 전일 근무")["rules"]
        )

    def test_explicit_leave_exclusion(self):
        item = classify("학부 재학생 모집. 휴학생은 제외한다.")
        self.assertEqual(item["study_options"], "")
        self.assertEqual(set(item["rules"]), {"undergraduate", "other_unknown"})

    def test_keep_other_restrictions(self):
        for src in (
            "한빛대 재학생 또는 휴학생",
            "한빛대 재·휴학생",
            "한빛대 재학생(휴학생 포함)",
        ):
            self.assertEqual(classify(src)["schools"], "한빛대")
        self.update(
            education="student", expected_graduation="yes", graduation_month="2027-08"
        )
        item = self.save("웹 개발 2027년 2월 졸업예정자 대상")
        self.assertEqual((item["grad_from"], item["grad_to"]), ("2027-02", "2027-02"))
        self.assertEqual(item["decision"], "SILENT")

    def test_unknown_or_denied(self):
        self.assertEqual(
            study_match(
                {"education": "unknown", "expected_graduation": "no"},
                {"student", "expected"},
            ),
            "미확인",
        )
        self.assertEqual(
            study_match(
                {"education": "student", "expected_graduation": "no"},
                {"graduate", "expected"},
            ),
            "불충족",
        )
        self.assertEqual(
            study_match({"education": "leave"}, {"student", "graduate"}), "불충족"
        )
        for k in ["expected", "auto"]:
            with self.assertRaises(board.Bad):
                board.validate(dict(self.form, study_options=k))
        with self.assertRaises(board.Bad):
            self.update(expected_graduation="automatic")
