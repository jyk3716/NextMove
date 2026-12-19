import tempfile
import unittest
from pathlib import Path

from service import sources, scout
from scripts.checks.auto_review import NOW


class SourceEvidence(unittest.TestCase):
    def test_daegu_article_after_download_links(self):
        page = "<p>조회수 41</p><p>첨부파일 신청 안내.hwp</p><p>첨부파일 일정.PDF</p>"
        def article(html):
            return sources.detail("daegu", "https://example.org/", "교육", page + html)["source"]
        with self.assertRaises(ValueError):
            article("<p>목록</p>")
        body = "첨부파일 작성은 필수입니다. 대학 소속 재학생의 신청은 오전에만 가능하며 정원에 따라 조기 마감될 수 있습니다."
        self.assertEqual(article("<p>"+body+"</p><p>첨부파일 기타.zip</p><p>이전글 2025</p>"), body)

    def test_notice_order_preserves_all_urls_and_legacy_replay(self):
        def row(i):
            tag = ' class="tr-notice"' if i < 10 else ""
            path = f"/board.es?act=view&bid=0105&list_no={i}&mid=b10601000000"
            return f'<tr{tag}><td><a href="{path}">{i}</a></td></tr>'
        html = "".join(map(row, range(30)))
        old = sources.listing("koreatech", html, balance=False)
        new = sources.listing("koreatech", html)
        self.assertEqual(old, new)
        self.assertEqual(list(map(int, old.values()))[:10], list(range(10)))
        self.assertEqual(list(map(int, new.values()))[:10], [10,11,12,13,0,14,15,16,17,1])
        self.assertEqual(list(sources.listing("koreatech", row(3)+row(10)).values()), ["10","3"])

    def test_source_access_is_not_eligibility(self):
        for issue, reason in ((dict(code=429), "요청을 제한"), (dict(code=302, redirect="other_path"), "이동")):
            with tempfile.TemporaryDirectory() as tmp:
                row = dict(site="dev", title="AI 교육", org="일정", source="목록", url="https://example.org/a",
                           official=False)
                report = dict(site="dev", read=1, found=1, status="partial", issues=[dict(issue, host="example.org")])
                db = scout.WatchBoard(Path(tmp)/"tmp.db", lambda *_: ([row], [report]))
                s = db.action("mine", now=NOW)
                scout.ingest(s, [row], [report], NOW)
                card = s["radar"]["cards"][scout.identity(row["url"])]
                self.assertIn(reason, card["accessNote"])
                self.assertEqual(card["decision"], "DEFER")
                self.assertFalse(s["radar"]["alerts"])
