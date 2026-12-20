"""Preparation tasks belong in the checklist. They cannot grant calendar permissions."""
import json
import tempfile
import unittest
from datetime import datetime, timedelta
from pathlib import Path
from unittest.mock import patch

from scripts.checks import readiness_audit as audit
from service import agent, board, briefing, preparation, readiness, scout

MENTOR = "모집 대상: 국내 대학(원)생 (지도교수 포함 팀당 6명 이내)"
PROTOTYPE = ("참가자격: 제한없음\n대한민국 국민 누구나\n아이디어 기획, 제품 및 서비스 개발\n"
             "신청접수 마감일까지 시제품이 완료된 상태이어야 함")


class ReadinessTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.now = datetime.fromisoformat("2026-12-20T12:00:00+09:00")
        self.db = scout.WatchBoard(Path(tmp.name)/"test.db")
        self.pool = preparation.Plans(self.db, lambda: self.now)
        self.s = self.db.action("mine", now=self.now)
        self.change("profile", dict(self.s["profile"], school="단국대학교", goals=["software", "embedded"],
                                    citizen="yes", name="예시"))
        self.url = "https://example.org/contest"
        self.key = scout.identity(self.url)

    def change(self, op, data):
        self.s = self.db.action("mine", op, data, self.s["rev"], self.now)
        briefing.present(self.s)

    def collect(self, body, end="2026. 12. 27.", **kw):
        row = dict(site="dev", org="가상 기관", title="소프트웨어 개발 해커톤", official=True,
                   url=self.url, source=body + "\n접수 마감: " + end + "\n제출서류: 참가 신청서")
        row.update(kw)
        self.change("collected", dict(sites=self.s["radar"]["sites"], scheduled=False, rows=[row], reports=[]))
        return self.brief()

    def brief(self):
        return self.s["radar"]["cards"][self.key]["brief"]

    def test_frozen_evaluation_and_new_restrictions(self):
        d = audit.run()
        self.assertEqual([r["group"] for r in d["cases"]], ["good","good","check","conditional","conditional"])
        self.assertFalse(any(r["missing"] or r["repeat"] for r in d["cases"]))
        self.assertEqual(d["policies"]["E58"]["after"]["hits"], 7)
        self.assertEqual(d["policies"]["E63"]["after"]["hits"], 9)
        baseline = json.loads(audit.EXTRA.with_name("e63-results.json").read_bytes())
        self.assertEqual(d["dataset"], baseline["dataset"])
        self.assertEqual(baseline["policies"]["E63"]["after"]["exact"], 10)
        self.assertEqual(d["policies"]["E63"]["after"]["exact"], 14)
        self.assertEqual(d["policies"]["E63"]["after"]["ordinary"], 8)
        self.assertEqual(d["regression"]["wrong_school"], 0)
        self.assertEqual(d["regression"]["repeated"], 0)
        self.assertTrue(all(r["facts"][-1]["status"] == "미확인" for r in d["cases"][2:]))

    def test_individual_route_and_remaining_requirements(self):
        text = "참가대상: 대한민국 국민 누구나 (개인 또는 최대 4인 팀)"
        b = self.collect(text)
        self.assertTrue(b["ready"])
        self.assertIn("4명", b["prepReason"])
        self.assertFalse(b["conditional"])
        self.assertFalse(self.s["items"])
        draft = self.pool.preview("mine", dict(id="found-"+self.key, stamp=b["token"], mode="dates"), self.s["rev"])
        self.assertTrue(draft["tasks"])
        self.change("profile", dict(self.s["profile"], citizen="unknown"))
        self.assertFalse(self.brief()["ready"])
        self.assertTrue(self.brief()["conditional"])
        self.change("profile", dict(self.s["profile"], citizen="no"))
        self.assertFalse(self.brief()["ready"] or self.brief()["conditional"])

    def test_keep_exceptions_and_upper_age_bounds(self):
        base = "참가대상: 만 18세 이상 누구나 (개인 또는 최대 3인 팀)"
        self.assertFalse(self.collect(base)["ready"])
        self.change("profile", dict(self.s["profile"], adult="yes"))
        self.assertTrue(self.brief()["ready"])
        for text in (base.replace("18세 이상", "18세 이상 34세 이하"), base.replace("18세", "21세"),
                     base.replace("개인 또는 ", ""), base + "\n수상 이력 보유자 제외",
                     base + "\n단, 서울 거주자만", base + "\n추가 자격은 첨부파일 참조",
                     base + "\n참가 대상: 개발자", base + "\n팀원은 대학생 필수"):
            with self.subTest(text=text):
                self.assertFalse(self.collect(text)["ready"])
        self.assertFalse(self.collect(base, truncated=True)["ready"])

    def test_school_acronym_needs_corroboration(self):
        from service.criteria import campus_mismatch
        card = dict(url="https://events.su.edu/entry", official=True)
        lines = ["Sample University only", "Who can join | SU students only"]
        def compare(rows, school="단국대학교", **kw):
            return campus_mismatch(dict(card, **kw), rows, school)
        self.assertEqual(compare(lines), "Sample University")
        for rows in (lines[:1], lines[1:], lines+["Guests welcome"], lines+["Other schools accepted"],
                     [lines[0], "Who can join | DU students only"]):
            self.assertFalse(compare(rows))
        self.assertFalse(compare(lines, ""))
        self.assertFalse(compare(lines, "Sample University"))
        self.assertFalse(compare(lines, official=False))
        self.assertFalse(compare(lines, url="https://su.edu.example.org/"))

    def test_restrictions_and_closing_date(self):
        team = self.collect("참가대상: 대학생\n팀 구성 필수")
        self.assertTrue(team["ready"])
        self.assertIn(readiness.TEAM, [t["label"] for t in team["tasks"]])
        self.assertTrue(self.collect(MENTOR)["ready"])
        self.assertFalse(self.collect(MENTOR, truncated=True)["ready"])
        self.assertFalse(self.collect(MENTOR, official=False)["ready"])
        self.assertFalse(self.collect(MENTOR+"\n서울 거주자만 가능")["ready"])
        self.assertFalse(self.collect(MENTOR, "2026. 12. 19.")["ready"])
        self.change("profile", dict(self.s["profile"], education="graduate"))
        b = self.collect(MENTOR)
        self.assertFalse(b["ready"] or b["conditional"])
        self.assertIn("불충족", [f["status"] for f in b["facts"]])
        self.change("profile", dict(self.s["profile"], citizen="unknown"))
        self.assertTrue(self.collect(PROTOTYPE)["conditional"])
        self.change("profile", dict(self.s["profile"], citizen="no"))
        self.assertFalse(self.brief()["conditional"] or self.brief()["ready"])

    def test_precise_deadline_and_preexisting_requirements(self):
        self.collect(PROTOTYPE, "2026. 12. 27. 18:00")
        item, = self.s["items"]
        self.assertIn("참가 신청서", item["docs"])
        self.assertTrue(any("시제품" in d for d in item["docs"]))
        self.assertEqual(item["approval"], "pending")
        self.change("watch_track", dict(key=self.key, token=self.brief()["token"], track="idea"))
        after = board.find(self.s, item["id"])
        self.assertEqual(after["stamp"], item["stamp"])
        self.assertEqual(after["approval"], "pending")
        selected = preparation.planning_item(self.s, item["id"], self.now)
        self.assertEqual(after["visibleDocs"], selected["docs"])
        self.assertFalse(any("시제품" in d for d in selected["docs"]))
        self.assertTrue(any("기획안" in d for d in selected["docs"]))
        for text in ["마감일까지 시제품 완성 불필요", "본선 추천 마감일까지 시제품 완료",
                     "이미 시제품을 보유한 업체만 지원 가능", "팀당 지도교수 포함하지 않음", "팀당 지도교수 포함 불가"]:
            self.assertFalse(readiness.actions([text]), text)

    def test_track_choice_preserves_common_checks(self):
        b = self.collect(PROTOTYPE)
        self.assertTrue(b["trackChoice"])
        i = next(i for i, t in enumerate(b["tasks"]) if "신청서" in t["label"])
        self.change("watch_check", dict(key=self.key, token=b["token"], index=i))
        self.change("watch_track", dict(key=self.key, token=b["token"], track="idea"))
        new = self.brief()
        self.assertFalse(any("시제품" in t["label"] for t in new["tasks"]))
        self.assertIn("참가 신청서", [new["tasks"][i]["label"] for i in new["done"]])
        with self.assertRaises(board.Bad):
            self.change("watch_track", dict(key=self.key, token=b["token"], track="product"))
        self.change("watch_track", dict(key=self.key, token=new["token"], track="product"))
        self.assertIn(readiness.BUILD, [t["label"] for t in self.brief()["tasks"]])
        self.collect(PROTOTYPE)
        self.assertIn(readiness.TEST, [t["label"] for t in self.brief()["tasks"]])

    def preview(self):
        from nextmove import local_model
        uid = "found-" + self.key
        data = dict(id=uid, stamp=self.brief()["token"], days=["2026-12-21"], experience="차량 제어기를 설계했다.")

        def reply(endpoint, body):
            brief = json.loads(body["messages"][1]["content"])
            self.assertEqual(brief["준비 가능 일수"], 6)
            self.assertIn("지도교수 섭외", brief["준비 과제"][0]["name"])
            steps = [dict(document=i+1, experience=1, action=t["name"]+" 차량 제어기를 설계한 역할을 정리하세요.")
                     for i,t in enumerate(brief["제출물"])]
            return dict(model=local_model.MODEL, done=True, done_reason="stop",
                        message=dict(content=json.dumps(dict(steps=steps), ensure_ascii=False)))

        with patch.object(agent, "available", return_value="mock"), patch.object(local_model, "request", reply):
            draft = self.pool.preview("mine", data, self.s["rev"])
        self.assertEqual([t["tool"] for t in draft["trace"]], ["read_application", "submit_plan"])
        self.assertTrue(draft["tasks"][0]["ai"])
        self.assertEqual(draft["tasks"][1]["day"], "2026-12-22")
        self.assertNotIn("prepPlan", self.db.action("mine", now=self.now)["radar"]["cards"][self.key])
        return draft

    def test_local_tools_and_approval(self):
        self.collect(MENTOR)
        for approve in (False, True):
            draft = self.preview()
            self.s = self.pool.resolve("mine", dict(token=draft["token"], approve=approve), self.s["rev"])
            briefing.present(self.s)
            self.assertEqual(bool(self.brief()["plan"]), approve)
            self.assertFalse(self.s["items"])
        self.assertEqual(self.collect(MENTOR)["plan"], draft["tasks"])
        self.change("clear_plan", dict(id="found-"+self.key))
        self.assertIsNone(self.brief()["plan"])
        draft = self.preview()
        self.collect(MENTOR, "2026. 12. 25.")
        with self.assertRaises(board.Conflict):
            self.pool.resolve("mine", dict(token=draft["token"], approve=True), self.s["rev"]-1)

    def test_unavailable_and_too_late(self):
        self.collect(MENTOR, "2026. 12. 21.")
        uid = "found-"+self.key
        item = preparation.planning_item(self.s, uid, self.now)
        docs = item["docs"]
        brief = preparation.context(item, docs, "")
        steps = [dict(document=i+1, action="근거 없는 목표 90%", experience=0)
                 for i in range(len(brief["제출물"]))]
        tasks = preparation.arrange(item, docs, brief, steps, ["2026-12-20"], self.now.date())
        self.assertTrue(all(not t["day"] for t in tasks))
        self.assertIn("교수님", tasks[0]["action"])
        with self.assertRaises(board.Bad):
            preparation.planning_item(self.s, uid, self.now+timedelta(days=2))

    def test_busy_days_invalidate_personalized_actions(self):
        self.collect(MENTOR)
        draft = self.preview()
        self.s = self.pool.resolve("mine", dict(token=draft["token"], approve=True), self.s["rev"])
        self.change("settings", dict(enabled=False, interval=6, sites=["dev"], followSchool=False,
                                     busyDays=["2026-12-22"]))
        self.assertIsNone(self.brief()["plan"])
        self.assertNotIn("prepPlan", self.s["radar"]["cards"][self.key])
