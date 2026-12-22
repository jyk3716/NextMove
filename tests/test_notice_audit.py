"""Counterexamples for multi-school eligibility, form instructions and printed dates."""
import unittest
from service import criteria, notice, timing


class NoticeAuditTests(unittest.TestCase):
    def test_student_limit_not_a_host(self):
        for line in ["주최: 가상대학교 공과대학 재학생", "장소: 가상대학교", "지원자격: 가상대학교 학생 우대",
                     "참가대상: 가상대학교 공과대학 재학생 또는 외부인",
                     "참가자격: 가상대학교, 예시대학교 소속 재학생\n타 대학 학생도 참가 가능",
                     "지원대상: 가상대학교 학생 외에 누구나"]:
            self.assertFalse(criteria.campus_limit(criteria.lines_of(line)))
        self.assertEqual(criteria.campus_limit(["대상: 가상대학교, 예시대학교 소속 재학생"]),
                         "가상대학교, 예시대학교")
        self.assertEqual(criteria.campus_limit(["신청 자격: 가상대학교 컴퓨터학부 재학생"]), "가상대학교")

    def test_extended_academic_audience_does_not_open_school_scope(self):
        cases = [
            "지원대상: 가상대학교 학부·대학원 재학생 및 미취업 졸업생",
            "신청 대상: 가상대학교 전자공학부 2~4학년 중 교육 기간에 재학 중인 학생",
        ]
        for raw in cases:
            self.assertEqual(criteria.campus_limit([raw]), "가상대학교")
            self.assertFalse(criteria.campus_limit([raw, "타 대학 학생도 신청 가능"]))
            self.assertFalse(criteria.campus_limit([raw, "외부 참가자 포함"]))
        fields = notice.extract(dict(title="개발 프로젝트", source=cases[0],
                                     official=True, org="예시", url="https://example.org"))["fields"]
        self.assertEqual(fields["schools"], "가상대학교")
        self.assertEqual(set(fields["study_options"].split(",")), {"student", "graduate"})

    def test_nonexclusive_leave_and_explicit_prior_training(self):
        def fields(source):
            return notice.extract(dict(title="개발 프로젝트", source=source,
                                       official=True, org="예시", url="https://example.org"))["fields"]
        raw = "참여대상: 대학생, 대학원생\n신청자격: 휴학생 가능, 졸업생 불가"
        self.assertEqual(fields(raw)["study_options"], "leave,student")
        self.assertNotEqual(fields(raw + "\n재학생 제외")["study_options"], "leave,student")
        raw = "내일배움카드 사용\n지원자격: KDT 수강 이력이 없는 사람"
        self.assertIn("regular_unused", fields(raw)["rules"])
        self.assertNotIn("regular_unused", fields(raw + "\n예외: 기수강자 허용")["rules"])

    def test_confirmed_extension_only(self):
        line = "신청기간: 2026.11.10 09:00 ~ 2026.12.01 17:00 (연장)"
        self.assertEqual(notice.application_deadline(line), ("2026-12-01T17:00", line))
        self.assertFalse(notice.application_deadline(line + "\n마감 연장 예정")[0])
        self.assertFalse(notice.application_deadline(line + "\n신청마감: 2026.12.02 17:00")[0])

    def test_quota_needs_both_evidence_lines(self):
        lines = criteria.lines_of("✔참가대상: 사업 참여학과 소속 재학생\n✔모집인원: 가상대학교 학생 10명 내외")
        self.assertEqual(criteria.campus_limit(lines), "가상대학교")
        self.assertIn(lines[1], criteria.quotations(lines))
        self.assertFalse(criteria.campus_limit(lines[1:]))
        self.assertFalse(criteria.campus_limit(lines + ["모집인원: 예시대학교 학생 4명"]))

    def test_registration_forms(self):
        self.assertEqual(criteria.application_forms(["접수방법: 참가신청서 작성 후 이메일 접수"]), ["참가신청서"])
        self.assertEqual(criteria.application_forms(["신청방법 & 제출서류", "1부문", "분석보고서 및 분석요약서"]),
                         ["분석보고서", "분석요약서"])
        for lines in [["신청방법: 기획서 제출 불필요"], ["접수방법: 신청서 또는 제안서 제출"],
                      ["제출서류", "1부문", "기획서", "2부문", "사업계획서"]]:
            self.assertFalse(criteria.application_forms(lines))

    def test_no_unverified_edition_or_wrong_weekday(self):
        body = "9.23.(수) 18:00까지"
        self.assertEqual(timing.printed_period(body, "2026 공모전"), "2026년 " + body)
        for title in ("공모전", "2026~2027년 공모전"):
            self.assertEqual(timing.printed_period(body, title), body)
        with self.assertRaises(ValueError):
            timing.printed_period(body, "2025 공모전")
        self.assertFalse(notice.application_deadline("접수기간 " + body)[0])
        quote = "신청기간 | 2026. 9. 23.(수) 10:00"
        self.assertEqual(notice.application_deadline(quote), ("2026-09-23T10:00", quote))
