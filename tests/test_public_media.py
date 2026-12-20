import unittest
from datetime import datetime
from unittest.mock import patch, Mock
from service import board, linked, public_media, scout, sources, url_input
from scripts.checks.coverage import score

NOW = datetime(2026, 12, 19, 13, 21, tzinfo=board.KST)
DKU = sources.SITES["dku"][1]
POSTER = "/documents/portlet_file_entry/100148/banner.jpg/11111111-1111-1111-1111-111111111111?imagePreview=1"
DAKER = "https://daker.ai/public/hackathons/demo"
SPEED = "https://speeddemon.dev/2027/kr/"
RACE = """Hackathon Raptors
팀 등록
참가 무료, 만 18세 이상
1~4명이 한 팀입니다
AI 에이전트 GitHub 저장소 언어 선택
접수 마감: 2027년 1월 29일(금) 23:59 (한국 시간)"""
DYNAMIC = """모집중
공유
AI 프로젝트 시연
주최
운영사
참가하려면 로그인이 필요합니다
참가 신청 기간
12/2 10:00 ~ 1/4 10:00
[참가 자격]
데이커라면 누구나
1인 팀으로만 참가합니다.
오프라인 발표
제출 기한: 2027년 1월 4일 10:00
필수 제출물: 서비스 기획서 PDF
UX/UI 설계서 및 프로토타입
""" + "참가자들이 서비스를 개발합니다. " * 5


def make(url, body, listing=""):
    row = dict(site="dev", url=url, title="AI 프로젝트 시연", org="개발학교",
               source=body, listing=listing, links=linked.routes(url), official=True)
    return row


def process(rows, adult="yes"):
    state = board.starter("mine", NOW)
    state["profile"]["adult"] = adult
    state["radar"] = scout.initial()
    scout.ingest(state, rows, [], NOW)
    return state, next(iter(state["radar"]["cards"].values()))


class Media(unittest.TestCase):
    def test_daegu_poster_and_application_boundaries(self):
        image = "https://aisw.daegu.ac.kr/cmmn/fileView?path=/ckeditor//notice25&physical=1791779004083.png&contentType=image"
        self.assertTrue(public_media.allowed_image(image))
        for invalid in (image+"#test", image+"&url=a", image.replace("notice25", "other"), image.replace(".png", ".html")):
            self.assertFalse(public_media.allowed_image(invalid))
        form = "https://docs.google.com/forms/d/e/" + "a"*40 + "/viewform"
        def candidate():
            return dict(title="[모집] 여름 개발자 해커톤", source="접수 바로가기", applicationUrl=form)
        for policy, title, expected in (("", "여름 개발자 해커톤", True), ("", "다른 공고", False),
                                        ("User-agent: *\nDisallow: /", "여름 개발자 해커톤", False)):
            def fetch(url):
                if url.endswith("robots.txt"):
                    return policy
                self.assertEqual(url, form)
                self.assertFalse(policy)
                return "<h1>"+title+"</h1><p>신청 마감: 2027.08.01 18:00</p><p>이름</p>"
            item = candidate()
            sources.application_proofs([item], fetch, lambda _: None)
            self.assertEqual("applicationProof" in item, expected)
        sources.application_proofs([dict(candidate(), applicationUrl=form+"?send=1")], self.fail, self.fail)

    def test_external_images_and_traversal(self):
        good = "https://cms.dankook.ac.kr" + POSTER
        self.assertTrue(public_media.allowed_image(good))
        for u in [good.replace("https", "http"), good.replace("banner", "%2e%2e%2fa"),
                  good.replace("cms.", "other."), good + "&go=other", good.replace("jpg", "svg")]:
            self.assertFalse(public_media.allowed_image(u))
        self.assertFalse(public_media.Posters(DKU, '<img src="https://swedu.khu.ac.kr/data/editor/2612/test.jpg">').urls)

    def campus(self, extra, policy=""):
        def fetch(url):
            if url.endswith("robots.txt"):
                return policy
            if url == DKU:
                return '<a href="?_dku_bbs_web_BbsPortlet_bbsMessageId=12">AI 개발 대회</a>'
            return '<p>조회수 3</p><img src="' + POSTER + '"><p>[안내 페이지 바로가기]</p><p>댓글</p>'
        return sources.collect_site("dku", NOW.date(), [], fetch, lambda _: None, extra=extra)

    def test_ocr_is_evidence_only(self):
        text = "참가 대상 누구나\nAI 프로젝트 접수 마감 2027.01.03 11:30"
        rows, report = self.campus(lambda kind, url: text)
        self.assertEqual(report["posters"], 1)
        state, card = process(rows)
        self.assertEqual(card["decision"], "DEFER")
        self.assertIn("OCR", card["fields"]["source"])
        self.assertFalse(card["fields"]["deadline"])
        self.assertFalse(state["items"])
        self.assertTrue(card["posterLines"])

    def test_image_policy_and_unreadable(self):
        rows, report = self.campus(lambda *_: self.fail(), "User-agent: *\nDisallow: /documents/")
        self.assertFalse(rows)
        self.assertEqual(report["issues"][0]["kind"], "policy")
        rows, report = self.campus(lambda *_: "x")
        self.assertFalse(rows)
        self.assertEqual(report["issues"][0]["kind"], "ocr")

    def test_dynamic_guard_and_import(self):
        lead = dict(make(DAKER, "접수: 12. 02(수) 10:00 ~ 01. 04(월) 10:00"), official=False)
        html = "<p>" + DYNAMIC.replace("\n", "</p><p>") + "</p>"
        with patch.object(sources, "download", return_value=""), patch.object(url_input, "sleep"), \
                patch.object(public_media, "extra", return_value=html) as renderer:
            rows, stats = linked.enrich([lead], [], lambda _: "", lambda _: None, extra=renderer)
            self.assertEqual(stats["dynamic"], 1)
            state, card = process(rows)
            self.assertEqual(card["decision"], "DEFER")
            self.assertEqual(card["fields"]["deadline"], "2027-01-04T10:00")
            card["answer"] = "yes"
            scout.evaluate(state, card, NOW)
            self.assertEqual(card["decision"], "RECOMMEND")
            self.assertEqual(state["items"][0]["approval"], "pending")
            self.assertEqual(url_input.public_draft(DAKER, "")["fields"]["title"], lead["title"])
            before = renderer.call_count
            linked.enrich([lead], [], lambda _: "User-agent: *\nDisallow: /", extra=renderer)
            self.assertEqual(renderer.call_count, before)
            url_input.public_draft("https://example.org/", html.replace("참가하려면 로그인이 필요합니다", ""))
            self.assertEqual(renderer.call_count, before)

    def test_invite_and_date_conflict(self):
        for text in [DYNAMIC + "초대 코드", DYNAMIC.replace("1/4", "1/5"), DYNAMIC + "모집 종료"]:
            _, card = process([make(DAKER, text)])
            self.assertNotIn(card["decision"], board.ACTIVE)
            self.assertFalse(card.get("verified"))

    def test_race_age_and_end_time(self):
        row = make(SPEED, RACE, "접수: 12. 14(월) ~ 01. 29(금) 23:59")
        self.assertEqual(process([row])[1]["decision"], "RECOMMEND")
        for adult in ["no", "unknown"]:
            self.assertNotIn(process([row], adult)[1]["decision"], board.ACTIVE)
        for body in [RACE + " 참가 불가", RACE.replace("1~4", "2~4"), RACE.replace("23:59","23:55"),
                     RACE + "\n조기 마감되었습니다.", RACE.replace("18세", "20세")]:
            self.assertNotIn(process([dict(row, source=body)])[1]["decision"], board.ACTIVE)

    def test_korean_campus_requires_confirmation(self):
        u = "https://openapi.kiwoom.com/m/hackathon/hackathonIntro"
        row = make(u, """국내 대학(원) 재학생·휴학생 개인 또는 팀
        1차 서류(기획서) 에이전트 설계서 모의투자
        참가 신청 26.12.17 ~ 27.01.22
        본선 진출 시 키움증권 REST API, 팀원 전원 대학(원) 재학·휴학생""")
        s, c = process([row])
        self.assertEqual(c["decision"], "DEFER")
        c["answer"] = "yes"
        scout.evaluate(s, c, NOW)
        self.assertEqual(c["decision"], "RECOMMEND")
        self.assertEqual(c["until"], "2027-01-22")
        self.assertFalse(s["items"])
        c.pop("answer")
        s["profile"]["school"] = "단국대학교"
        scout.evaluate(s, c, NOW, profile=True)
        self.assertEqual(c["decision"], "RECOMMEND")
        s["profile"]["education"] = "graduate"
        scout.evaluate(s, c, NOW, profile=True)
        self.assertNotIn(c["decision"], board.ACTIVE)

    def test_development_track_window(self):
        url = "https://www.genrank.com/ko-kr/contest"
        text = """GenRank.com 개발·영상 공모전 2027
        접수 시작 12.21 (월) 00:00
        접수 마감 01.11 (월) 23:59
        개발 트랙 참가 자격 만 14세 이상 국내 거주자 개인 또는 2~4인 팀
        트랙마다 1작품 운영사 임직원과 가족 제외
        제출물 배포한 주소 GitHub 공개 저장소의 커밋 주소 작품 이름과 설명 GenRank.com API"""
        row = make(url, text)
        s, c = process([row])
        self.assertEqual(c["decision"], "SILENT")
        self.assertEqual(c["fields"]["deadline"], "2027-01-11T23:59")
        start = NOW.replace(day=21, hour=0, minute=0)
        scout.ingest(s, [row], [], start)
        c = next(iter(s["radar"]["cards"].values()))
        self.assertEqual(c["decision"], "DEFER")
        c["answer"] = "yes"
        scout.evaluate(s, c, start, profile=True)
        self.assertEqual(c["decision"], "RECOMMEND")
        for body in (text.replace("월", "화"), text.replace("14세", "19세"), text.replace("개인 또는", "")):
            self.assertFalse(process([make(url, body)])[1].get("verified"))

    def test_policy_redirect(self):
        first, second = Mock(status=302), Mock(status=200)
        first.getheader.return_value = "/robots.txt?v=1"
        second.headers.get_content_type.return_value = "text/plain"
        second.read.return_value = b"User-agent: *\nDisallow: /"
        with patch.object(sources, "HTTPSConnection") as conn:
            conn.return_value.getresponse.side_effect = [first, second, first]
            self.assertIn("Disallow", sources.download("https://daker.ai/robots.txt"))
            first.getheader.return_value = "https://example.org/robots.txt"
            with self.assertRaises(ValueError):
                sources.download("https://daker.ai/robots.txt")
            self.assertEqual(conn.call_count, 3)

    def test_coverage_denominators(self):
        labels = [dict(key=str(i), label=v, title="t") for i,v in enumerate(["yes","no","unknown"])]
        rows = [dict(key="2", official=True, decision="RECOMMEND")]
        result = score(labels, rows)
        self.assertEqual((result["fn"], result["unverified_alert"], result["missing"]), (1,1,2))
        self.assertIsNone(result["precision"])
        with self.assertRaises(ValueError):
            score(labels, rows * 2)
