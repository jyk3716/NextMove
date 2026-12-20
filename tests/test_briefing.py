"""Provisional preparation must never promote a discovery or approve a calendar."""
from datetime import datetime, timedelta
from pathlib import Path
import tempfile
import unittest

from service import board, briefing, notice, scout, sources

NOW = datetime(2026, 12, 20, 13, tzinfo=board.KST)
SOURCE = """기회 탐색 비서 — 지원 자격: 마감이 임박해도 자동 추천하지 않음
참가 신청은 이 페이지와 Luma 두 곳에서 모두 완료해야 합니다.
📦 제출물
10쪽 설명서 — 작품과 사용 전후
3분 이내 영상 — 작동 사례
소스 저장소, README, 예제 데이터
핵심 실행 기록 5건 이상
기존 자산과 새 구현 범위
📆 대회 일정
시상
참가 접수
2026.12.01 23:17 ~ 2026.12.22 20:00
대회 기간
2026.12.07 20:00 ~ 2027.01.12 20:00
참가 자격
평가 방법
시상 정보"""


def record(source=SOURCE, **changes):
    row = dict(title="AI 에이전트 해커톤", url="https://example.org/1", site="af",
               official=True, org="AIFactory", source=source)
    return dict(row, **changes)


def show(row, now=NOW):
    s = board.starter("mine", now)
    s.update(radar=scout.initial(), now=now.isoformat())
    scout.ingest(s, [row], [], now)
    briefing.present(s)
    return next(iter(s["radar"]["cards"].values()))["brief"]


class Briefing(unittest.TestCase):
    def test_midnight_repeated_in_organizer_timeline_and_cached_card(self):
        quote = "신청 마감: 2026년 11월 3일 (화) 밤 12시"
        text = ("해커톤에서 직접 서비스를 만듭니다.\n행사 일시: 2026년 11월 14일 (토) 09:00 ~ 21:30\n"
                "[주최 측 공식 안내]\n아이디어만 있다면 환영합니다.\n개발 시작\n" + quote +
                "\n신청 마감\n11.03\n신청 마감\n11.3 (화) 밤 12시")
        row = record(text, title="가을 해커톤", organizerRead=True, organizerUrl="https://example.org/")
        self.assertEqual(notice.resolve(text)["value"], "2026-11-04T00:00")
        before = datetime(2026, 11, 3, 23, 59, tzinfo=board.KST)
        s = board.starter("mine", before)
        s.update(radar=scout.initial(), now=before.isoformat())
        scout.ingest(s, [row], [], before)
        c = next(iter(s["radar"]["cards"].values()))
        self.assertEqual(c["fields"]["topics"], ["software"])
        self.assertEqual((c["fields"]["deadline"], c["proof"]), ("2026-11-04T00:00", quote))
        c["fields"].update(deadline="", topics=["other"])
        c.update(proof="", timeReview={"quote": quote})
        briefing.present(s)
        self.assertEqual(c["fields"]["topics"], ["software"])
        self.assertEqual(c["brief"]["closingDay"], "2026-11-03")
        self.assertEqual(c["brief"]["deadline"], "2026-11-04T00:00")
        self.assertFalse(c["brief"]["ended"] or c["brief"]["reviewTime"])
        self.assertIn("11월 14일", c["brief"]["scheduleText"])
        s["now"] = (before + timedelta(minutes=1)).isoformat()
        briefing.present(s)
        self.assertTrue(c["brief"]["ended"])
        self.assertFalse(s["items"])
        self.assertEqual(show(row, before - timedelta(days=2))["target"], "2026-11-02")

    def test_application_midnight_boundaries(self):
        for label, body, expected in [
            ("신청마감", "2026.12.31 (목) 밤 12시까지", "2027-01-01T00:00"),
            ("참가 신청 마감일", "2028년 2월 29일 24시", "2028-03-01T00:00"),
            ("접수 기간", "2026.11.03 22:00 ~ 11.03 24:00", "2026-11-04T00:00"),
            ("신청 마감", "2026.11.03 오후 12시", "2026-11-03T12:00"),
            ("신청 마감", "2026.11.03 오전 12시", "2026-11-03T00:00"),
        ]:
            line = label + ": " + body
            self.assertEqual(notice.application_deadline(line), (expected, line))
        for body in ["11.03 밤 12시", "2026.11.03 (수) 밤 12시", "2026.11.31 밤 12시",
                     "2026.11.03 밤 12시 30분", "2026.11.03 24:01", "2026.11.03 밤 12시 PST",
                     "2026.11.04 ~ 11.03 밤 12시", "2026.11.03 밤 12시\n신청 마감: 11.04",
                     "2026.11.03 밤 12시\n접수 마감: 2026.11.03 18:00",
                     "2026.11.03 밤 12시\n마감 변경 예정"]:
            line = "신청 마감: " + body
            self.assertFalse(notice.application_deadline(line)[0], body)
            self.assertFalse(show(record(line))["deadline"], body)
        self.assertFalse(show(record("행사 일시: 2026.11.03 밤 12시"))["deadline"])

    def test_event_display_is_separate_from_deadline_and_preparation(self):
        b = show(record())
        self.assertEqual(b["scheduleText"], "2026년 12월 7일 20:00 ~ 2027년 1월 12일 20:00")
        self.assertEqual((b["deadline"], b["target"]), ("2026-12-22T20:00", "2026-12-21"))
        day = show(record("일시: 12. 21(월) 16:00 ~ 12. 21(월) 20:00", site="dev", official=False))
        self.assertEqual(day["scheduleText"], "12월 21일(월) 16:00 ~ 20:00")
        self.assertFalse(day["target"] or day["deadline"])
        for text in ("신청 마감: 2027.01.02 20:00", "행사일: 추후 공지",
                     "행사 일정: 2027.01.02 접수 마감", "행사 일정: 2027.01.02 연기"):
            self.assertFalse(show(record(text))["scheduleText"])

    def test_item_event_display_uses_the_user_source(self):
        state = board.starter("demo", NOW)
        state.update(now=NOW.isoformat())
        item = state["items"][0]
        item["source"] = "행사 기간: 2027.01.04 ~ 2027.01.08"
        original = item["deadline"]
        briefing.present(state)
        self.assertEqual(item["scheduleText"], "2027년 1월 4일 ~ 1월 8일")
        self.assertEqual(item["deadline"], original)

    def test_joint_registration_in_old_new_and_pasted_notices(self):
        period = "25년 12월 10일(수) 13:00 ~ 26년 1월 31일(토) 18:00"
        for label in ("참가신청 및 팀빌딩 기간: ", "참가 신청 · 팀 빌딩 기간\n", "[참가 접수 및 팀 구성 기간] "):
            text = label + period
            end = "2026-01-31T18:00"
            self.assertEqual(notice.application_deadline(text), (end, text))
            self.assertEqual(notice.resolve(text + "\n제출 마감: 2026.03.01 15:00")["value"], end)
            self.assertTrue(show(record(text))["ended"])
            card = dict(notice.extract(record(text)), official=True, title="가상 대회", timeReview={"quote": text})
            card["fields"]["deadline"] = ""
            card["proof"] = ""
            before = NOW.replace(month=1, day=31, hour=17, minute=59)
            b = briefing.describe(card, board.starter("mine", NOW)["profile"], before)
            self.assertEqual(b["deadline"], end)
            self.assertFalse(b["ended"])
            self.assertTrue(briefing.describe(card, board.starter("mine", NOW)["profile"],
                                              before+timedelta(minutes=1))["ended"])

    def test_team_building_alone_and_conflicts_do_not_hide_cards(self):
        prefix = "참가 신청 및 팀 빌딩 기간: "
        valid = prefix + "25년 12월 10일(수) 13:00 ~ 26년 1월 31일(토) 18:00"
        for text in (valid.replace("참가 신청 및 ", ""), "예시 " + valid, "이전글\n" + valid,
                     valid.replace("(토)", "(일)"), valid.replace("(수)", "(월)"),
                     valid.replace("26년", "24년"), valid + " UTC", valid + "\n마감 연장 예정",
                     valid + "\n참가 접수: 2027.01.07 18:00"):
            b = show(record(text))
            self.assertFalse(b["ended"] or b["deadline"], text)
            self.assertFalse(notice.resolve(text)["value"], text)
        day = show(record(valid.removesuffix(" 18:00")))
        self.assertEqual(day["deadline"], "2026-01-31")
        self.assertTrue(day["ended"])

    def test_directory_without_heading_reconciles_both_weekdays_on_read(self):
        text = "접수: 12. 05(토) 09:30 ~ 12. 19(토) 09:30"
        row = record(text, site="dev", official=False)
        close = NOW.replace(day=19, hour=9, minute=30)
        self.assertFalse(show(row, close-timedelta(minutes=1))["ended"])
        b = show(row, close)
        self.assertEqual((b["deadline"], b["source"]), ("2026-12-19T09:30", "목록 · 수집월 대조"))
        self.assertTrue(b["ended"])
        self.assertFalse(any("마감 시각" in x["label"] for x in b["tasks"]))
        for uncertain in (text.replace("(토)", "(월)", 1), text.replace("(토)", ""), text+"\n"+text):
            self.assertFalse(show(dict(row, source=uncertain))["deadline"])
        self.assertFalse(show(row, NOW.replace(year=2027, month=1))["deadline"])

    def test_refresh_recovers_past_heading_without_adding_leads(self):
        markdown = """## `26년 12월`
- __[가상 대회](https://example.org/a)__
  - 주최: 테스트
  - 접수: 12. 05 ~ 12. 19 09:30
"""
        row = next(sources.developer_events(markdown, NOW.date().replace(day=10)))
        row.pop("listingMonth")
        state = board.starter("mine", NOW)
        state.update(radar=scout.initial(), now=NOW.isoformat())
        scout.ingest(state, [row], [], NOW)
        old = next(iter(state["radar"]["cards"].values()))
        old["saved"] = True
        self.assertFalse(sources.previous_months(markdown.replace("09:30", "09:31"), NOW.date(), [old]))
        later = NOW.replace(year=2028, month=1)
        for page, expected in ((markdown + markdown.replace("26년", "27년"), False), (markdown, True)):
            rows, report = sources.collect_site("dev", later.date(), [old],
                fetch=lambda url: "" if url.endswith("robots.txt") else page)
            self.assertEqual(rows, [])
            scout.ingest(state, rows, [report], later)
            self.assertEqual(briefing.describe(old, state["profile"], later)["ended"], expected)
            self.assertTrue(old["saved"])
            self.assertEqual(state["radar"]["alerts"], 0)
            self.assertNotIn("monthRepairs", report)
        self.assertEqual(old["listingMonth"], "2026-12")

    def test_eligibility_disclosure_neither_guesses_nor_auto_approves(self):
        full = "\n신청 마감: 2026.12.22 20:00\n신청 방법: 홈페이지에서 신청\n제출물: 기획서"
        for phrase in ("", "누구나 참여 가능", "참가 자격: 제한 없음", "참가 대상: 누구나", "참가 자격\n누구나"):
            state = board.starter("mine", NOW)
            state.update(radar=scout.initial(), now=NOW.isoformat())
            scout.ingest(state, [record(phrase + full)], [], NOW)
            briefing.present(state)
            b = next(iter(state["radar"]["cards"].values()))["brief"]
            self.assertEqual(b["disclosure"], "제한 없음" if phrase else "기재 없음", phrase)
            self.assertTrue(b["conditional"])
            self.assertNotIn("미확인", [v["status"] for v in b["facts"]])
            self.assertFalse(any("자격" in t["label"] or "제한" in t["label"] for t in b["tasks"]))
            self.assertFalse(state["items"] or state["radar"]["alerts"])
        for phrase in ("대학생 누구나", "누구나 참여 가능\n단, 기존 참가자 제외", "초대받은 사용자만",
                       "지원 자격\n평가 방법", "만 18세 이상", "첨부파일 참고", "팀 대표 요건 별도 확인",
                       "only for residents", "신청은 재학생만 가능"):
            self.assertFalse(show(record(phrase+full))["disclosure"], phrase)
        for change in (dict(official=False), dict(truncated=True), dict(poster="image", ocr="참가 대상: 누구나")):
            self.assertFalse(show(record(full, **change))["disclosure"])
        self.assertFalse(show(record("신청 마감: 2026.12.22 20:00"))["disclosure"])

    def test_narrative_english_and_false_targets(self):
        for quote in ("영상 제작에 관심 있는 학생이라면 누구나!", "초대받은 사용자만 참여할 수 있습니다."):
            self.assertEqual(show(record(quote))["quotes"], [quote])
        english = "Undergraduate and graduate students worldwide, including those on leave"
        self.assertEqual(show(record("Eligibility\n"+english+"\nChoose a track\nVision"))["quotes"], [english])
        self.assertEqual(show(record("대상: 교원 17층 라운지\n대상: 100만원\n이전글\n참가 대상: 재학생"))["quotes"], [])
        self.assertFalse(show(record("학생이라면 누구나!", official=False))["quotes"])
        self.assertFalse(show(record("안내\n[포스터 OCR]\n대상: 재학생"))["quotes"])

    def test_clock_alone_is_not_an_unknown_qualification(self):
        brief = show(record("참가 대상: 재학생 및 휴학생"))
        self.assertEqual(brief["facts"], [dict(label="허용 학적", status="충족")])
        self.assertFalse(brief["conditional"])
        self.assertTrue(any("마감 시각" in t["label"] for t in brief["tasks"]))
        self.assertTrue(any(f["status"] == "미확인" for f in show(record("참가 대상: 재학생\n참가제한 있음"))["facts"]))

    def test_team_and_personal_requirements_are_separate(self):
        text = "참가 대상: 가상대학교 재학생 및 휴학생 누구나(팀 지원 시 AI융합대학 소속 학생이 최소 한 명 포함돼야 합니다.)"
        state = board.starter("mine", NOW)
        state.update(radar=scout.initial(), now=NOW.isoformat())
        scout.ingest(state, [record(text + "\n신청 마감: 2026.12.22 20:00")], [], NOW)
        card = next(iter(state["radar"]["cards"].values()))
        for school, expected in (("가상대","충족"), ("예시대","불충족"), ("","미확인")):
            brief = briefing.describe(card, dict(state["profile"], school=school), NOW)
            facts = {x["label"]:x["status"] for x in brief["facts"]}
            self.assertEqual(facts["소속 대학"], expected)
            self.assertEqual(facts["팀 지원 시 소속 요건"], "미확인")
            self.assertEqual(brief["conditional"], expected != "불충족")
        self.assertNotIn("소속 대학", show(record(text+"\n타 대학도 지원 가능"))["missing"])
        self.assertNotIn("소속 대학", show(record("주최: 가상대학교\n참가 대상: AI융합대학 재학생 및 휴학생"))["missing"])

    def test_job_requirement_does_not_infer_graduation_or_skill(self):
        text = "4. 자격 요건\n- 컴퓨터공학 등 관련 학과 졸업예정자 (또는 기졸업자)\n- 개발 역량 보유자\n5. 우대 사항\n- 경력자"
        brief = show(record(text))
        self.assertEqual(len(brief["quotes"]), 2)
        self.assertEqual(brief["missing"], ["학적·졸업예정 여부"])
        self.assertIn(dict(label="직무 역량", status="미확인"), brief["facts"])
        self.assertFalse(show(record(text + "\n비전공자도 지원 가능"))["missing"])

    def test_conditional_discovery_never_overrides_conflicts(self):
        s = board.starter("mine", NOW)
        s.update(radar=scout.initial(), now=NOW.isoformat())
        scout.ingest(s, [record()], [], NOW)
        card = next(iter(s["radar"]["cards"].values()))
        profile = s["profile"]
        def match(c, **changes):
            return briefing.describe(c, dict(profile, **changes), NOW)["conditional"]
        self.assertTrue(match(card))
        self.assertFalse(match(card, goals=["backend"]))
        self.assertFalse(show(record("참가 자격: 추가 확인 필요"))["conditional"])
        self.assertFalse(show(record(), NOW.replace(day=23))["conditional"])
        for change in (dict(conflict=["2026-12-22"]), dict(inviteOnly=True), dict(answer="no"),
                       dict(review=True), dict(startsAt="2026-12-21"), dict(official=False),
                       dict(decision="RETRACT"), dict(decision="SILENT")):
            with self.subTest(change=change):
                self.assertFalse(match(dict(card, **change)))
        card["fields"]["rules"] = ["undergraduate", "other_unknown"]
        self.assertTrue(match(card))
        self.assertFalse(match(card, education="graduate"))
        self.assertFalse(match(dict(card, fields=dict(card["fields"], kind="advanced_kdt")),
                               preferences={"advanced_kdt":"exclude"}))
        self.assertEqual(s["items"], [])
        self.assertEqual(s["radar"]["alerts"], 0)

    def test_manual_qualification_only_changes_board_visibility(self):
        s = board.starter("mine", NOW)
        s.update(radar=scout.initial(), now=NOW.isoformat())
        fields = dict(title="실습", org="학교", kind="non_kdt", topics=["ai_agent"],
                      rules=["undergraduate","other_unknown"], docs=["신청서"],
                      deadline="2026-12-21T18:00")
        for extra, expected in [({},True), (dict(topics=["backend"]),True),
                                (dict(rules=["graduated","other_unknown"]),False),
                                (dict(rules=["undergraduate"]),False)]:
            item = scout.preview(s, dict(fields, **extra), NOW)
            s["items"] = [item]
            briefing.present(s)
            self.assertEqual(item["conditional"], expected)
            if expected:
                self.assertEqual(item["decision"], "DEFER")
                self.assertEqual(item["approval"], "none")
                self.assertIsNone(item["artifact"])
                item["applied"] = True
                briefing.present(s)
                self.assertFalse(item["conditional"])

    def test_headings_and_registration(self):
        b = show(record())
        self.assertEqual(b["deadline"], "2026-12-22T20:00")
        self.assertEqual(b["target"], "2026-12-21")
        self.assertEqual(b["quotes"], [])
        self.assertEqual([t["kind"] for t in b["tasks"]], ["등록"]*2 + ["제출"]*5 + ["확인"])
        self.assertEqual(b["tasks"][2]["label"], "10쪽 설명서")

    def test_exact_boundary_and_date_only(self):
        close = NOW.replace(day=22, hour=20)
        self.assertFalse(show(record(), close-timedelta(minutes=1))["ended"])
        self.assertTrue(show(record(), close)["ended"])
        row = record("접수 기간: ~ 2026년 12월 20일(일)까지")
        self.assertEqual(show(row)["deadline"], "2026-12-20")
        self.assertFalse(show(row, NOW.replace(hour=23, minute=59))["ended"])
        self.assertTrue(show(row, NOW+timedelta(days=1))["ended"])

    def test_closed_and_extended(self):
        self.assertTrue(show(record("모집 종료"))["ended"])
        self.assertTrue(show(record("", title="[접수 마감] AI 프로젝트"))["ended"])
        self.assertFalse(show(record("선착순 조기 마감 가능"))["ended"])
        b = show(record("❍ 신청기간: 2026. 10. 15.(목) ~ 10. 30.(금) → 11.06(금)까지"))
        self.assertTrue(b["ended"])
        self.assertEqual(b["deadline"], "2026-11-06")

    def test_split_period_and_conflicting_time_zone(self):
        row = record("[신청 기간]\n2026. 12. 1.\n~ 2026. 12. 24.")
        self.assertEqual(show(row)["deadline"], "2026-12-24")
        self.assertFalse(show(dict(row, source=row["source"]+"\n모든 시간은 PST 기준"))["deadline"])

    def test_no_guessing(self):
        for source in ("행사 일시: 2026년 12월 24일 (목) 09:00 ~ 21:30", "접수 기간: ~12.20(일)",
                       "신청기간: 2026.02.30", "신청 마감: 2026.12.18(일)",
                       "접수기간: 2026.12.10 PST", "공지기간2020-10-08 ~ 2026-01-01",
                       "신청 기한: 2026.12.01\n신청 기한: 2026.12.21",
                       "[포스터 OCR · 확인 필요]\n신청 마감: 2026.10.10"):
            with self.subTest(source=source):
                b = show(record(source))
                self.assertFalse(b["ended"])
                self.assertFalse(b["deadline"])
                self.assertTrue(all(t["kind"] == "확인" for t in b["tasks"]))

    def test_past_event_is_not_a_registration_deadline(self):
        line = "행사 일시: 2026년 11월 14일 (토) 09:00 ~ 21:30"
        b = show(record(line))
        self.assertTrue(b["ended"] and b["pastEvent"])
        self.assertFalse(b["deadline"])
        self.assertFalse(b["conditional"])
        for other in ("일정 변경 예정", "접수 기한: 2026.12.24", "상시 모집",
                      "행사 일시: 2027년 1월 2일", "결선 일정: 12월 23일"):
            self.assertFalse(show(record(line + "\n" + other))["ended"], other)
        self.assertFalse(show(record(line.replace("(토)", "(월)")))["ended"])
        self.assertFalse(show(record(line, truncated=True))["ended"])

    def test_early_registration_needs_a_unique_year_and_consistent_deadlines(self):
        date = "일시: 2026. 11. 25(수) ~ 11. 26(목)\n"
        early = "페스티벌 사전등록 (~ 11/24(화) 18시까지)"
        b = show(record(date+early))
        self.assertEqual(b["deadline"], "2026-11-24T18:00")
        self.assertEqual(show(record(date+"신청 마감: 11/24(화) 18시"))["deadline"], "2026-11-24T18:00")
        self.assertTrue(b["ended"])
        self.assertEqual(show(record(date+early+"\n특강 사전신청 (~11/24(화)까지)"))["deadline"], "2026-11-24")
        for text in (early, date+early.replace("(화)", "(토)"), date+early+"\n특강 사전신청 (~11/23까지)",
                     date+early.replace("11/24", "12/24"), date+early+"\n마감일 변경 예정"):
            self.assertFalse(show(record(text))["deadline"], text)

    def test_rolling_and_form_are_distinct(self):
        self.assertEqual(show(record("신청 기간: 상시 접수"))["source"], "상시 모집")
        self.assertNotEqual(show(record("상시 모집 아님"))["source"], "상시 모집")
        b = show(record("신청 페이지 참고", applicationProof="신청 마감: 2026.12.25 13:00"))
        self.assertEqual((b["deadline"], b["source"]), ("2026-12-25T13:00","신청 페이지"))
        self.assertFalse(b["conditional"])
        self.assertFalse(show(record("기간 미정", applicationProof="접수 기간: 2025.01.01"))["ended"])

    def test_poster_candidates_never_close_or_confirm(self):
        for text, expected in (("8.21.금~9.30.수", "2026-08-21 ~ 2026-09-30"),
                               ("26.0921 -09.28 2611.11 WED", "2026-09-21 ~ 2026-09-28"),
                               ("2.30~3.03", ""), ("8.21.월~9.30.수", ""), ("학점 2.0 이상", "")):
            b = show(record("신청 안내", title="2026 가상 대회", poster="https://example.org/image.png",
                            ocr="모집기간\n"+text))
            self.assertEqual(b["posterRange"], expected, text)
            self.assertFalse(b["ended"] or b["deadline"] or b["conditional"])

    def test_month_header_and_cross_year(self):
        markdown = """## \x6027년 01월\x60
- __[서울 개발 행사](https://example.org/event)__
  - 주최: 테스트
  - 접수: 12. 10(목) ~ 01. 14(목) 18:00
"""
        row = next(sources.developer_events(markdown, NOW.date()))
        detail = show(row)
        self.assertEqual(detail["deadline"], "2027-01-14T18:00")
        self.assertEqual(detail["source"], "목록 기준")
        self.assertFalse(show(dict(row, listingMonth="2027-02"))["deadline"])
        self.assertFalse(show(dict(row, source=row["source"].replace("접수:", "일시:")))["deadline"])

    def test_multiline_qualification_and_materials(self):
        b = show(record("Ο 대상\n- 프로그래밍 수강생 중 결선 통과 팀\nΟ 일시\n- 2026년 12월 23일(수)\n"
                        "제출 서류: 이력서, 자기소개서 (팀 활동 및 개인 기여도)\n다음글 신청 기한: 2026.01.01"))
        self.assertEqual(b["quotes"], ["프로그래밍 수강생 중 결선 통과 팀"])
        self.assertIn("12월 23일", b["activity"])
        self.assertEqual([t["label"] for t in b["tasks"] if t["kind"]=="제출"],
                         ["이력서", "자기소개서 (팀 활동 및 개인 기여도)"])
        self.assertFalse(b["deadline"])

    def test_checklist_lifetime_and_no_policy_side_effects(self):
        rows = [record()]
        with tempfile.TemporaryDirectory() as tmp:
            db = scout.WatchBoard(Path(tmp)/"watch.db", lambda *_: (rows, []))
            def view():
                state = db.scan(NOW)
                briefing.present(state)
                self.assertFalse(state["items"])
                self.assertEqual(state["radar"]["alerts"], 0)
                card = next(iter(state["radar"]["cards"].values()))
                self.assertEqual(card["decision"], "DEFER")
                return state["rev"], card
            rev, card = view()
            req = dict(key=card["key"], token=card["brief"]["token"], index=0)
            db.action("mine", "watch_check", req, rev, NOW)
            self.assertEqual(view()[1]["brief"]["done"], [0])
            rows[0]["source"] = SOURCE.replace("10쪽", "9쪽")
            rev, card = view()
            self.assertEqual(card["brief"]["done"], [])
            with self.assertRaises(board.Bad):
                db.action("mine", "watch_check", req, rev, NOW)
            with self.assertRaises(board.Bad):
                db.action("mine", "watch_check", dict(req, token=card["brief"]["token"]),
                          rev, NOW.replace(day=23))
