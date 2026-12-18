import unittest
from datetime import datetime

from service import agent
from service import board
from service.extraction import classify


class PersonalTest(unittest.TestCase):
    def setUp(self):
        self.now = datetime.fromisoformat("2026-12-19T12:00+09:00")
        self.state = board.starter("mine", self.now)
        self.form = dict(board.starter("demo", self.now)["items"][0], id=None)

    def save(self, src, **updates):
        data = dict(self.form, source=src, **classify(src))
        data.update(updates)
        board.mutate(self.state, "save", data, self.now, "mine")
        return self.state["items"][0]

    def update(self, **kw):
        p = dict(self.state["profile"], **kw)
        board.mutate(self.state, "profile", p, self.now, "mine")

    def test_age_and_attendance(self):
        src = "20~29세 한국 청년의 웹 교육. 행사 참가가 가능해야 합니다."
        self.update(citizen="yes", adult="yes")
        item = self.save(src)
        self.assertEqual(item["decision"], "DEFER")
        self.assertEqual(item["checks"]["age_range"], "미확인")
        self.assertIn("일정", item["message"])
        self.save(src, id=item["id"], age_range="yes", attendance="yes")
        self.assertEqual(item["decision"], "RECOMMEND")
        item["approval"] = "approved"
        self.save(src, id=item["id"], age_range="yes", attendance="no")
        self.assertEqual((item["decision"], item["approval"]), ("RETRACT", "none"))

    def test_adult_and_submission(self):
        src = "성인 대상 웹 개발, 미출품작만 허용"
        item = self.save(src, unpublished="yes")
        self.assertEqual(item["decision"], "DEFER")
        self.update(adult="yes", citizen="no")
        self.assertEqual(item["decision"], "RECOMMEND")
        self.assertNotIn(
            "citizen", str(agent.review_input(item, self.state["profile"], self.now))
        )
        self.update(adult="no")
        self.assertEqual(item["decision"], "RETRACT")

    def test_citizenship(self):
        item = self.save("대한민국 국민 대상 백엔드 공모전")
        self.assertEqual(item["decision"], "DEFER")
        self.update(citizen="yes")
        self.assertEqual(item["decision"], "RECOMMEND")

    def test_unrelated_unknown_and_bad_values(self):
        self.update(adult="yes")
        item = self.save("성인 백엔드 과정, 전일 근무 가능자")
        self.assertEqual(item["decision"], "DEFER")
        self.assertIn("other_unknown", item["rules"])
        for key in ["adult_only", "unpublished", "attendance"]:
            with self.assertRaises(board.Bad):
                board.validate(dict(self.form, **{key: "automatic"}))
        with self.assertRaises(board.Bad):
            self.update(citizen="required")

    def test_no_implicit_citizenship(self):
        fields = classify("20~30세 한국 청년")
        self.assertEqual(fields["citizen_only"], "")
        self.assertEqual(fields["age_range"], "unknown")
        self.assertIn("other_unknown", classify("성인 중 소득 기준 충족자")["rules"])

    def test_no_defaults_or_unrelated_cancellations(self):
        unrelated = self.save("웹 개발 누구나 지원 가능")
        unrelated["approval"] = "approved"
        before = dict(unrelated)
        adult = self.save("성인 웹 개발", title="성인 한정")
        citizen = self.save("대한민국 국민 대상 백엔드 공모전", title="국민 한정")
        self.assertEqual((adult["decision"], citizen["decision"]), ("DEFER", "DEFER"))
        self.update(adult="no", citizen="no")
        self.assertEqual((adult["decision"], citizen["decision"]), ("SILENT", "SILENT"))
        self.update(citizen="yes")
        self.assertEqual(citizen["decision"], "RECOMMEND")
        again = self.save("국민 대상 백엔드 실습", title="다음 공고")
        self.assertEqual(again["decision"], "RECOMMEND")
        self.update(citizen="")
        self.assertEqual(again["decision"], "DEFER")
        self.assertEqual(unrelated, before)

    def test_exceptions(self):
        for src in [
            "국민내일배움카드 보유자",
            "국민대 학생",
            "국민 또는 외국인",
            "국민 우대",
        ]:
            self.assertFalse(classify(src)["citizen_only"])
        self.assertFalse(classify("미성년자도 참가 가능")["adult_only"])
        self.assertIn(
            "other_unknown", classify("성인 KDT 참여 조건 별도 확인")["rules"]
        )
