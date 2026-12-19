import unittest
from datetime import date
from service import scout, sources


class AdditionalCampuses(unittest.TestCase):
    def test_recognition_and_legacy(self):
        self.assertEqual(scout.campus_site("대구대 경산캠퍼스"), "daegu")
        self.assertEqual(scout.campus_site("대구교육대학교"), "")
        for name in ("한기대", "한국기술교육대학교", "코리아텍"):
            self.assertEqual(scout.campus_site(name), "koreatech")
        old = dict(scout.initial(), sites=list(sources.LEGACY_SITES))
        scout.sync_sources(old, dict(school="한국기술교육대"))
        self.assertEqual(old["sites"], ["af", "dev", "koreatech"])
        old = dict(scout.initial(), sites=list(sources.LEGACY_SITES), followSchool=False)
        scout.sync_sources(old, dict(school="대구대"))
        self.assertEqual(old["sites"], list(sources.LEGACY_SITES))

    def test_fixed_routes(self):
        for site, link in [
                ("daegu", "/article/notice25/detail/999?pageIndex=1"),
                ("koreatech", "/board.es?act=view&list_no=654&mid=b10601000000&bid=0105")]:
            base = sources.SITES[site][1]
            url = sources.detail_url(site, link)
            self.assertTrue(url)
            self.assertEqual(sources.detail_url(site, url), url)
            self.assertNotIn("pageIndex", url)
            self.assertIsNone(sources.detail_url(site, "https://elsewhere.example" + link))

            def fetch(path):
                if path.endswith("robots.txt"):
                    return ""
                if path == base:
                    return f'<a href="{link}">AI 해커톤 모집 2026-10-06</a>'
                self.assertEqual(path, url)
                return ("<title>AI 해커톤 모집 | 알림마당</title><p>등록일 2026-10-06</p><p>조회수 42</p>"
                        "<p>재학생을 위한 개발 해커톤입니다. 신청 마감은 2026.11.10 오후 5시입니다.</p>"
                        "<p>이전글 다른 프로그램 참가자 모집</p>")

            records, report = sources.collect_site(site, date(2026,10,8), [], fetch, lambda _:None)
            self.assertEqual(report["status"], "ok")
            self.assertEqual(records[0]["title"], "AI 해커톤 모집")
            self.assertNotIn("등록일", records[0]["source"])
            self.assertNotIn("다른 프로그램", records[0]["source"])

    def test_wrong_section(self):
        self.assertIsNone(sources.detail_url("daegu", "/article/other/detail/999"))
        self.assertIsNone(sources.detail_url("koreatech", "/board.es?act=view&list_no=123&mid=other&bid=0105"))
        with self.assertRaises(ValueError):
            sources.detail("daegu", "", "기타", "<p>메뉴</p>" * 50)
