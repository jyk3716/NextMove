import unittest

from service import clarify, conditions, eligibility


class Intake(unittest.TestCase):
    def test_named_school_is_a_profile_check_not_a_model_answer(self):
        for src in [
            "지원자격: 한빛대학교 학부 재학생",
            "학과 제한 없이 한빛대학교 재학생이라면 누구나 지원 가능",
        ]:
            for draft in [
                None,
                {
                    "rules": ["undergraduate"],
                    "topics": ["other"],
                    "kind": "non_kdt",
                    "eligibility_quote": src,
                },
            ]:
                fields = conditions.classify(src, draft)
                self.assertEqual(fields["schools"], "한빛대학교")
                for school, status in [
                    ("", "미확인"),
                    ("한빛대", "충족"),
                    ("다온대", "불충족"),
                ]:
                    self.assertEqual(
                        eligibility.compare({"school": school}, fields)["school_only"],
                        status,
                    )

    def test_school_exceptions_and_group(self):
        for src in [
            "주최: 한빛대학교\n지원대상: 전국 대학생",
            "신청 대상: 한빛대학교 재학생 또는 다른 대학 재학생",
            "우대사항\n한빛대학교 재학생",
            "참가 자격: 한빛대학교 재학생 제외",
            "지원대상: 한빛대학교 재학생\n타 대학도 가능",
        ]:
            self.assertFalse(conditions.classify(src)["schools"], src)
        src = "지역 협약교 재학생"
        self.assertIn("other_unknown", conditions.classify(src)["rules"])
        self.assertIn("school_scope", conditions.matches(src))

    def test_enrolment_list_and_independent_constraints(self):
        fields = conditions.classify("대상: 전국 대학(원)생과 휴학생")
        self.assertEqual(set(fields["study_options"].split(",")), {"leave", "student"})
        self.assertNotIn("undergraduate", fields["rules"])
        self.assertIn(
            "other_unknown", conditions.classify("전국 대학생 중 제주 거주자")["rules"]
        )
        self.assertIn("other_unknown", conditions.classify("전국 대학생 제외")["rules"])
        self.assertIn(
            "undergraduate",
            conditions.classify("참가 대상: 전국 대학생 누구나")["rules"],
        )

    def test_preference_boundary(self):
        src = "음성 처리에 관심 있는 분\n우대 사항\nPython 개발 경험\n자격요건\n기초 수업 이수 경험\n4개월 이상 근무 (7개월 이상 우대)"
        self.assertEqual(set(conditions.matches(src)), {"course", "schedule"})
        self.assertIn("other_unknown", conditions.classify(src)["rules"])
        self.assertIn(
            "other_unknown", conditions.classify("우대사항\n백엔드 개발 경험")["rules"]
        )
        self.assertIn(
            "other_unknown",
            conditions.classify(
                "서울 거주자이며 기술에 관심 있는 분\n우대사항\n개발 경험"
            )["rules"],
        )
        self.assertEqual(
            set(conditions.matches("과목 이수 경험 및 프로젝트 경험")),
            {"course", "experience"},
        )

    def test_saved_answer_contract_and_reopening(self):
        src = "최소 4개월 이상 참여 가능\n우대사항\n강의 이수"
        item = dict(conditions.classify(src), source=src)
        self.assertEqual(item["attendance"], "unknown")
        rows = conditions.questions(item)
        self.assertEqual([q["key"] for q in rows], ["attendance", "remaining"])
        self.assertEqual(rows[-1]["covers"], ["course"])
        for ans in ("unknown", "yes", "no"):
            answers = {k: ans for r in rows for k in (r["key"], *r.get("covers", []))}
            clarify.update(item, answers)
            self.assertEqual(conditions.questions(item)[-1]["value"], ans)
        item["answers"]["course"] = "yes"
        self.assertIn("course", [q["key"] for q in conditions.questions(item)])
        src = "앞 기수 수강자는 중복 참여 불가"
        item = dict(conditions.classify(src), source=src)
        self.assertIn("prior_training_unknown", item["rules"])
        self.assertEqual(conditions.questions(item)[0]["quote"], src)
