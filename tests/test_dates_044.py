import unittest
from service.deadlines import resolve


class DateRegression(unittest.TestCase):
    def test_variants(self):
        for src in (
            "🔹 지원기간 : 2027년 4월 1일 ~ 4월 8일 오후 3시(15시)까지",
            "✔신청기간: 공고일 ~ 2027. 4. 8.(목) 15:00시 까지",
            "지원서 접수\n2027년 4월 1일\n- 4월 8일 오후 3시",
            "지원서 접수\n~2027년 4월 8일 오후 3시까지",
            "접수기간: 2027. 4. 8.(목), 15:00까지 제출분에 한함",
            "🗓️ 모집기간 : 2027.04.08 오후 3시까지",
            "참가 신청: 2027.4.8. 15:00",
        ):
            d = resolve(src)
            self.assertEqual(d["value"], "2027-04-08T15:00", src)
            self.assertIn(d["quote"], src)

    def test_do_not_guess(self):
        for src in (
            "지원서 접수\n공고일 ~ 4. 8. 15:00",
            "지원서 접수\n2027년 4월 8일 오후 3시(14시)까지",
            "신청기간: 2027.4.8. 오후 3시 15분(15시)까지",
            "지원서 접수\n2027년 4월 8일\n- 4월 9일",
            "참가 신청: 2027. 4. 8. 15:00 (변경 가능)",
            "마감: 2027.4.8. 15:00\n✔지원기간: 공고일 ~ 2027.4.8. 16:00",
            "✔신청기간: 공고일 ~ 2027.4.8. 15:00 PST",
        ):
            self.assertEqual(resolve(src)["value"], "", src)
