"""Live board categories, topic validation, local evidence and stale-result protection."""
from datetime import datetime
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from importlib.util import find_spec

from service import board, briefing, domains, intake, scout, time_agent, topic_agent

NOW = datetime(2026, 12, 20, 13, tzinfo=board.KST)


def row(title="실습 참가자 모집", text="플레이어가 장애물을 피하는 퍼즐을 만듭니다.", n=1):
    return dict(title=title, org="예시", site="af", official=True, url=f"https://example.org/{n}",
                source=f"{text}\n신청 마감: 2027.01.04 20:00\n제출물: 결과물")


class Domains(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.rows = [row()]
        self.db = scout.WatchBoard(Path(tmp.name)/"board.db", lambda *_: (self.rows, []))
        state = self.db.action("mine", now=NOW)
        self.rev = state["rev"]
        self.profile = dict(state["profile"], goals=["game"])

    def action(self, op, **data):
        state = self.db.action("mine", op, data, self.rev, NOW)
        self.rev = state["rev"]
        return state

    def scan(self):
        state = self.db.scan(NOW)
        self.rev = state["rev"]
        briefing.present(state)
        return list(state["radar"]["cards"].values())

    def test_hackathon_invitation_and_development_session(self):
        for activity in ["서비스를 직접 만들어 봅니다", "개발 시작", "개발 및 발표 준비"]:
            body = "초보자 해커톤\n아이디어만 있다면 환영합니다.\n" + activity
            self.assertEqual(intake.classify(body)["topics"], ["software"])
        for body in ["아이디어만 제출하는 AI 해커톤", "개발 없이 아이디어만 발표하는 해커톤",
                     "해커톤\n개발 경험 무관", "역량 개발 행사\n개발 시작", "해커톤\n아이디어만 있다면 환영"]:
            self.assertNotIn("software", intake.classify(body)["topics"])

    def test_subjects(self):
        self.assertEqual(intake.classify("Quantum Bridge Hackathon 2027")["topics"], ["quantum"])
        self.assertEqual(intake.classify("해커톤에서 직접 서비스를 만들어보세요")["topics"], ["software"])
        for neutral in ("주최: Quantum Lab", "SW중심대학사업단 현장실습", "Apple 디벨로퍼 아카데미 세미나"):
            self.assertEqual(intake.classify(neutral)["topics"], ["other"])
        for topic, source in {
            "frontend":"프론트엔드 Vue.js", "game":"Global Game Jam", "mobile":"React Native",
            "security":"정보보안", "design":"UI/UX", "data":"데이터 분석", "ml":"머신러닝",
            "cloud":"클라우드", "algorithm":"알고리즘 스터디", "embedded":"로봇 개발",
            "blockchain":"Web3",
        }.items():
            self.assertIn(topic, intake.classify(source)["topics"])
        self.assertEqual(intake.classify("React Native")["topics"], ["mobile"])
        self.assertEqual(intake.classify("프론트엔드 React")["topics"], ["frontend"])
        self.assertEqual(intake.for_save({"topics":["other","game"]})["topics"], ["game"])
        self.assertEqual(intake.classify("사이버보안학과 B103호")["topics"], ["other"])
        self.assertEqual(intake.classify("포스터\n다음글 게임 개발")["topics"], ["other"])
        js = (Path(__file__).parents[1]/"web/app.js").read_text(encoding="utf8")
        for key, label in domains.LABELS.items():
            self.assertIn(f'{key}: "{label}"', js)

    def test_choose_subject_without_deadline(self):
        self.rows[0]["source"] = "특별 강연을 진행합니다."
        card = self.scan()[0]
        key = card["key"]
        with self.assertRaises(board.Bad):
            self.action("set_topic", key=key, topic="fake")
        self.action("set_topic", key=key, topic="quantum")
        card = self.scan()[0]
        self.assertEqual(card["fields"]["topics"], ["quantum"])
        self.assertFalse(card["brief"]["conditional"])
        self.assertEqual(self.action("state")["items"], [])
        self.action("set_topic", key=key, topic="other")
        self.assertTrue(topic_agent.possible(self.scan()[0]))
        self.action("set_topic", key=key, topic="game")
        self.rows[0]["source"] += "\n새 안내"
        self.assertEqual(self.scan()[0]["fields"]["topics"], ["other"])
        self.action("settings", enabled=False, sites=["dku"], interval=6)
        with self.assertRaises(board.Bad):
            self.action("set_topic", key=key, topic="game")

    def test_applied_ai_preserves_specific_activities(self):
        for body, topic in (("AI로 게임 개발하는 대회", "game"), ("생성형 AI 활용 웹 서비스 개발 아카데미", "web_development"),
                            ("AI 도구로 MVP를 만들어 배포하는 해커톤", "software"),
                            ("AI를 활용한 React 프론트엔드 개발 실습", "frontend")):
            topics = intake.classify(body)["topics"]
            self.assertIn(topic, topics)
            self.assertNotIn("ai_development", topics)
            self.assertNotIn("ml", topics)
        mixed = intake.classify("AI 모델 학습과 앱 개발 해커톤")["topics"]
        self.assertTrue({"ml","mobile"} <= set(mixed))
        for text in ("AI 해커톤\n모델 학습 정확도 경쟁", "AI 모델 학습 아카데미"):
            self.assertEqual(intake.classify(text)["topics"], ["ml"])
        for text in ("AI 영상제", "주최: AI 해커톤 센터\n기술 세미나", "AI융합대학 행사"):
            self.assertEqual(intake.classify(text)["topics"], ["other"])
        self.assertEqual(intake.classify("AI 도구 사용 금지 게임 개발")["topics"], ["game"])
        self.assertNotIn("ai_development", domains.LABELS)
        self.assertEqual(intake.classify("개발자가 AI로 서비스를 만들어 배포하는 아카데미")["topics"], ["software"])
        self.assertNotIn("software", intake.classify("게임 분야를 위한 AI 핵심 기술을 연구·개발하는 조직")["topics"])
        self.assertEqual(intake.classify("모델 학습 없이 AI 도구로 앱 개발")["topics"], ["mobile"])

    def test_related_does_not_set_preferences_or_override_policy(self):
        self.rows[0] = row(title="AI 해커톤", text="AI 도구로 하루 만에 MVP를 만들어 배포해요.")
        card = self.scan()[0]
        self.assertTrue(card["brief"]["related"])
        self.assertFalse(card["brief"]["conditional"])
        self.assertNotIn("software", self.action("state")["profile"]["goals"])
        self.action("profile", **dict(self.profile, goals=sorted(domains.DEVELOPMENT)))
        card = self.scan()[0]
        self.assertFalse(card["brief"]["related"])
        self.assertTrue(card["brief"]["conditional"])
        self.assertEqual(self.action("state")["items"], [])

    def test_review_button_requires_evidence_and_a_reviewable_notice(self):
        text = "접수 기간: 2026.12.01 ~ 2026.12.29"
        self.rows[0]["source"] = text + "\n행사 일정: 2027.01.05"
        card = self.scan()[0]
        brief = card["brief"]
        self.assertTrue(brief["reviewTime"])
        self.assertEqual(brief["scheduleText"], "2027년 1월 5일")
        for change in (dict(item="saved"), dict(manual=True), dict(feedback="hide"),
                       dict(timeReview={"quote":""}), dict(official=False)):
            self.assertFalse(time_agent.possible(dict(card, **change), brief))
        for change in (dict(ended=True), dict(source="상시 모집"), dict(deadline="2026-12-29T20:00")):
            self.assertFalse(time_agent.possible(card, dict(brief, **change)))
        self.assertTrue(time_agent.possible(card, dict(brief, deadline="2026-12-29T20:00", source="목록 기준")))
        self.rows[0]["source"] = "행사 일정: 2027.01.05"
        self.assertFalse(self.scan()[0]["brief"]["reviewTime"])

    @patch("service.time_agent.review")
    def test_time_review_only_returns_evidence_for_an_unchanged_source(self, review):
        text = "지원하시는 분은 12월 27일까지 신청해 주세요."
        self.rows[0]["source"] = text + "\n행사 일시: 2027.01.01 13:00"
        card = self.scan()[0]
        self.assertTrue(card["brief"]["reviewTime"])
        self.assertEqual(time_agent.evidence(card), [text])
        with self.assertRaises(board.Bad):
            time_agent.checked([text], 2)
        key = card["key"]
        review.return_value = "접수 마감: 2030.01.01"
        with self.assertRaises(board.Bad):
            self.action("time_review", key=key)
        review.return_value = text
        self.action("time_review", key=key)
        updated = self.scan()[0]
        self.assertEqual(updated["timeReview"]["quote"], text)
        self.assertFalse(updated["brief"]["deadline"])
        self.assertFalse(updated["brief"]["reviewTime"])
        self.assertEqual(card["decision"], updated["decision"])
        self.assertEqual(self.action("state")["items"], [])
        self.rows[0]["source"] += "\n신청 변경"
        self.assertNotIn("timeReview", self.scan()[0])

    @unittest.skipUnless(find_spec("deepagents"), "AI runtime required")
    @patch("nextmove.local_model.request")
    def test_deadline_agent_selects_a_quote_not_a_generated_date(self, request):
        request.return_value = dict(model="qwen3:4b", done=True, done_reason="stop",
                                    message=dict(content='{"line":1}'))
        line = "신청서는 12월 27일까지 받습니다."
        self.assertEqual(time_agent.propose([line], "mock"), line)
        self.assertEqual(request.call_count, 1)
        self.assertIn(line, request.call_args.args[1]["messages"][-1]["content"])

    def test_profile_and_manual_save(self):
        legacy = sorted(board.TOPICS)
        self.action("profile", **self.profile)
        fields = dict(title="게임잼", org="센터", deadline="2027-01-01T17:00", rules=["undergraduate"],
                      topics=["game"], docs=["게임"], kind="non_kdt")
        result = self.action("save", **fields)
        self.assertEqual(result["items"][0]["decision"], "RECOMMEND")
        result = self.action("profile", **dict(self.profile, goals=["frontend"]))
        self.assertFalse(result["items"][0]["artifact"])
        self.assertEqual(sorted(board.TOPICS), legacy)
        with self.assertRaises(board.Bad):
            self.action("profile", **dict(self.profile, goals=["invalid"]))

    def test_administrative_exceptions(self):
        self.rows = [row("졸업요건 안내", n=1), row("학사 일정 안내", n=2),
                     row("졸업요건 안내 및 게임 개발 참가자 모집", n=3),
                     row("수강 신청 안내", "게임 개발 교육생을 모집합니다.", n=4)]
        cards = self.scan()
        self.assertEqual([c["administrative"] for c in cards], [True,True,False,False])
        self.assertFalse(any(c["unread"] for c in cards[:2]))

    def test_evidence_binding(self):
        brief = dict(lines=["플레이어가 장애물을 피합니다.", "장소는 본관"])
        self.assertEqual(topic_agent.checked(brief, "game", 1)["quote"], brief["lines"][0])
        self.assertEqual(topic_agent.checked(brief, "other", 0)["topic"], "other")
        for key, line in [("game",2),("game",-1),("game",3),("data",1),("x",1)]:
            with self.assertRaises(board.Bad):
                topic_agent.checked(brief, key, line)

    def test_decline_without_evidence(self):
        with patch("service.topic_agent.review", return_value={"topic":"other","quote":""}):
            card = self.scan()[0]
            result = self.action("topic_review", key=card["key"])
            self.assertEqual(result["radar"]["cards"][card["key"]]["fields"]["topics"], ["other"])
            self.assertFalse(result["items"])
            self.assertFalse(result["radar"]["alerts"])

    def test_changed_goal_reclassifies_discovery(self):
        self.rows = [row("게임 개발 해커톤")]
        self.assertFalse(self.scan()[0]["brief"]["conditional"])
        state = self.action("profile", **self.profile)
        briefing.present(state)
        self.assertTrue(next(iter(state["radar"]["cards"].values()))["brief"]["conditional"])

    @patch("service.topic_agent.review", return_value={"topic":"game","quote":"플레이어"})
    def test_auto_once_and_version(self, review):
        self.action("profile", **self.profile)
        self.scan()
        review.assert_not_called()
        self.action("settings", enabled=False, sites=["af"], interval=6, topicReview=True)
        self.assertTrue(self.scan()[0]["brief"]["conditional"])
        card = self.scan()[0]
        self.assertEqual(card["fields"]["topics"], ["game"])
        self.assertEqual(review.call_count, 1)
        self.assertEqual(self.action("state")["items"], [])
        self.action("settings", enabled=False, sites=["af"], interval=6, topicReview=False)
        self.rows[0] = row(text="새로운 분야를 공부합니다.")
        self.assertNotIn("topicReview", self.scan()[0])

    @patch("service.topic_agent.review")
    def test_stale_review(self, review):
        card = self.scan()[0]
        def delayed(_):
            self.action("settings", enabled=False, sites=["dku"], interval=6)
            return {"topic":"game", "quote":"플레이어"}
        review.side_effect = delayed
        with self.assertRaises(board.Conflict):
            self.action("topic_review", key=card["key"])
        self.assertNotIn("topicReview", self.action("state")["radar"]["cards"][card["key"]])

    @patch("service.agent.available", return_value=None)
    def test_unavailable(self, available):
        card = self.scan()[0]
        with self.assertRaises(board.Bad):
            self.action("topic_review", key=card["key"])
        self.assertEqual(self.scan()[0]["fields"]["topics"], ["other"])
