import json
import unittest
from datetime import date
from service import board, notice, sources


class Acquisition(unittest.TestCase):
    def test_public_registration_examples(self):
        for raw, expected in [
            ("참가 접수\n2026.12.11 13:00 ~ 2027.01.07 18:00\n대회 기간\n2026.12.11 13:00 ~ 2027.02.22 18:00", "2027-01-07T18:00"),
            ("참가 접수\n2026.11.27 14:00 ~ 2026.12.01 21:00\n대회 기간\n2026.11.27 14:00 ~ 2026.12.23 18:00", "2026-12-01T21:00"),
            ("신청 마감: 2026. 12. 4.(금) 18:00\n행사 일시: 2026.12.19 14:00", "2026-12-04T18:00"),
            ("행사 일시: 2026년 11월 14일 (토) 09:00 ~ 21:30", ""),
            ("참가 접수\n2026.12.01 23:17 ~\n2026.12.21 20:00\n제출 마감: 2026.12.22 21:00", "2026-12-21T20:00"),
        ]:
            self.assertEqual(notice.application_deadline(raw)[0], expected)
            self.assertEqual(notice.resolve(raw)["value"], expected)

    def test_ambiguous(self):
        for text in ("접수 마감: 2026.12.26", "신청 마감: 2026.12.26 12:00 UTC",
                     "신청 마감: 2026.12.26 12:00\n참가 접수: 2026.12.27 12:00",
                     "참가 접수: 2026.12.26 18:00 ~ 2026.12.25 16:00"):
            self.assertEqual(notice.application_deadline(text)[0], "")

    def test_independent_schedule(self):
        text = ("지원 자격: 누구나 참가 가능\n신청 마감: 2027.01.07 18:00\n"
                "행사 종료일: 2027.02.22 18:00\n제출 마감: 2027.01.15 16:00")
        r = notice.extract(dict(title="AI 에이전트 해커톤", source=text, org="학교", url="", official=True))
        self.assertEqual(r["activity"], ["행사 종료일: 2027.02.22 18:00"])
        self.assertEqual(r["flags"], [])
        self.assertEqual(board.validate(r["fields"])["deadline"], "2027-01-07T18:00")

    def test_routes_and_network_failure(self):
        self.assertIsNone(sources.detail_url("af", "https://bad.example/ko/competitions/111"))
        self.assertIsNone(sources.detail_url("af", "//localhost/"))
        self.assertIsNone(sources.detail_url("khu", "?bo_table=other&wr_id=9"))
        for site, path in [("af", "/ko/competitions/9326"), ("khu", "?bo_table=07_01&wr_id=2617"),
                           ("dku", "?_dku_bbs_web_BbsPortlet_bbsMessageId=186862")]:
            url = sources.detail_url(site, path)
            self.assertEqual(sources.detail_url(site, url), url)
            base = sources.SITES[site][1]
            def fetch(link):
                if link.endswith("robots.txt"):
                    return ""
                if link == base:
                    return f'<a href="{path}">해커톤</a><a href="{path}">링크</a>'
                self.assertEqual(link, url)
                return ("<h1>AI 에이전트 해커톤</h1><div>참가 접수<br>2026.12.21 20:00</div>"
                        "<p>지원 자격: 누구나 참가 가능</p><script>숨김</script>")
            rows, report = sources.collect_site(site, date.today(), [], fetch, lambda _: None)
            self.assertEqual(report["read"], 1)
            self.assertNotIn("숨김", rows[0]["source"])
            self.assertEqual(notice.extract(rows[0])["fields"]["deadline"], "2026-12-21T20:00")
        for fetch in (lambda _: "User-agent: *\nDisallow: /", lambda _: self.fail_net()):
            self.assertEqual(sources.collect_site("af", date.today(), [], fetch)[1]["status"], "error")

    @staticmethod
    def fail_net():
        raise TimeoutError()

    def test_quotes(self):
        def rows(topic, text, quote):
            content = json.dumps({"candidates": [{"topic": topic, "quote": quote}]})
            reply = dict(model="qwen3:4b", done=True, message=dict(content=content))
            return notice.checked_candidates(text, reply)["candidates"]
        self.assertFalse(rows("school_scope", "전국 대학·전문대 재학생", "대학·전문대 재학생"))
        self.assertFalse(rows("repeat", "2회까지 참여 가능", "3회까지 참여 가능"))
        self.assertTrue(rows("repeat", "2회까지 참여 가능", "2회까지 참여 가능"))
        text = "다음 중 하나\n경기도민\n경기도 소재 대학교 재학생"
        self.assertEqual(rows("residence", text, "경기도민")[0]["quote"], text)
