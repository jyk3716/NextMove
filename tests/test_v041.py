import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch
from datetime import datetime
from service.agent import extract, finalize
from service.board import Board, Bad, starter, KST
from scripts.checks.check_dates import public_cases
from scripts.checks.check_previous import replay
from service.deadlines import resolve
from scripts.checks.form_checks import report
from scripts.migrations.import_040 import migrate

NOW = datetime(2026, 12, 18, 23, 53, 47, tzinfo=KST)
SOURCE = "공고명: AI 에이전트 빌더 해커톤\n주최: 빌더스 랩\n지원 자격: 대학 재학생\n마감: 2026-12-21 18:00 KST\n제출물: 참가 신청서, 프로젝트 기획서 1쪽"
BASE = dict(
    title="AI 에이전트 빌더 해커톤",
    org="빌더스 랩",
    deadline_quote="",
    eligibility_quote="대학 재학생",
    docs=["참가 신청서", "프로젝트 기획서 1쪽"],
    kind="non_kdt",
    topics=["ai_agent"],
    rules=["undergraduate"],
)
END = "2026-12-21T18:00"


class DeadlineTests(TestCase):
    def test_v040_replay(self):
        result = replay(
            dict(
                version="0.4.0",
                started=NOW.isoformat(),
                form=dict(
                    source=SOURCE,
                    draft=BASE,
                    checks=dict(
                        title=True,
                        org=True,
                        deadline=False,
                        eligibility=True,
                        docs=True,
                        topic=True,
                    ),
                ),
            )
        )
        self.assertEqual(sum(result["before"].values()), 5)
        self.assertEqual(sum(result["after"].values()), 6)
        self.assertEqual(result["new_model_calls"], 0)
        self.assertEqual(result["deadline_after"]["model_status"], "unavailable_in_040")

    def test_quotes_and_diagnostics(self):
        for raw, reason in [
            ("", "empty"),
            (None, "invalid_type"),
            ("2026년 12월 21일 18시", "not_in_source"),
            ("가" * 170, "too_long"),
            ("2026-12-21", "partial_or_unrelated"),
            ("대학 재학생", "partial_or_unrelated"),
        ]:
            with self.subTest(raw=raw):
                item = finalize(
                    SOURCE, dict(BASE, deadline_quote=raw), diagnostics=True
                )
                d = item["deadline_info"]
                self.assertEqual(d["model_status"], reason)
                self.assertEqual((d["method"], d["value"]), ("source", END))
                self.assertEqual(item["diagnostics"]["raw"]["deadline_quote"], raw)
                self.assertIn(item["deadline_quote"], SOURCE)

    @patch("nextmove.local_model.request")
    def test_one_request_and_separate_scores(self, request):
        request.return_value = {
            "model": "qwen3:4b",
            "done": True,
            "message": {"content": json.dumps(BASE)},
        }
        form = report(
            SOURCE, extract(SOURCE, diagnostics=True), starter("demo", NOW)["items"][0]
        )
        self.assertEqual(request.call_count, 1)
        self.assertEqual(sum(form["model_checks"].values()), 5)
        self.assertEqual(sum(form["checks"].values()), 6)
        self.assertEqual(form["model_raw"]["deadline_quote"], "")
        self.assertNotIn("diagnostics", form["draft"])

    def test_quote_accepted(self):
        for raw in [
            "마감: 2026-12-21 18:00 KST",
            "2026-12-21 18:00 KST",
            "2026-12-21 18:00",
        ]:
            item = finalize(SOURCE, dict(BASE, deadline_quote=raw))
            self.assertEqual(item["deadline_info"]["method"], "model")
            self.assertNotIn("diagnostics", item)

    def test_conflicts_and_duplicates(self):
        for addition in [
            "지원 마감: 2026-12-22 17:00",
            "2차 접수 마감: 2026-12-25 11:00",
            "마감: 추후 공지",
            "마감 연장 예정",
        ]:
            self.assertEqual(
                resolve(SOURCE + "\n" + addition, "2026-12-21 18:00", model=True)[
                    "value"
                ],
                "",
            )
        self.assertEqual(resolve(SOURCE + "\n" + SOURCE)["value"], END)

    def test_block_unsupported_context(self):
        for x in (
            "모든 시각은 UTC입니다.\n" + SOURCE,
            "신청 일시: 2026-12-21 18:00",
            SOURCE + "\n2차 마감: 2026-12-23 11:00",
        ):
            self.assertEqual(resolve(x)["value"], "")

    def test_missing_partial_invalid(self):
        for v in [
            "2026-12-21",
            "18:00",
            "12.21 18:00",
            "2026-02-29 18:00",
            "2026-12-21 24:00",
            "2026-12-21 18:75",
            "2026-12-21 오후 13시",
            "2026-12-21(화) 18:00",
            "2026-12-21 18:00 PST",
            "2026-12-21 18:00 UTC+0",
            "2026-12-21 18:00 +0900",
            "2026-12-21 18:00 ~ 12.22",
            "2026-12-21 18:00 ~ 01.03 15:00",
            "2026-12-21 18:00 ~ 19:00",
            "2026-12-21 18:00:55",
        ]:
            with self.subTest(value=v):
                d = resolve("접수 마감: " + v, v, model=True)
                self.assertEqual(
                    (d["method"], d["value"], d["quote"]), ("manual", "", "")
                )

    def test_unrelated_date_is_never_used(self):
        src = "행사 일시: 2026-12-28 12:00\n발표: 2026-12-24 11:00"
        self.assertEqual(resolve(src, "2026-12-24 11:00", model=True)["value"], "")
        d = resolve(src + "\n" + SOURCE, "2026-12-24 11:00", model=True)
        self.assertEqual((d["method"], d["value"]), ("source", END))

    def test_dates_and_ranges(self):
        for v, end in [
            ("신청 마감：2026년 12월 21일(월) 오후 6시", END),
            ("신청기간: 2026-12-09 09:00 ~ 2026-12-21 18:00", END),
            ("접수기간: 2026. 12. 10. ~ 12. 21.(월) 18:00", END),
            ("접수 마감: 2026/12/21 오전 12시 03분", "2026-12-21T00:03"),
            ("마감: 2026년 12월 21일 오후 12시", "2026-12-21T12:00"),
            ("신청 기한: 2028.02.29 09:00", "2028-02-29T09:00"),
        ]:
            with self.subTest(v=v):
                self.assertEqual(resolve(v)["value"], end)

    def test_public_notices(self):
        for case in public_cases():
            with self.subTest(title=case["title"]):
                d = resolve(case["excerpt"])
                self.assertEqual(d["value"], case["expected"])
                self.assertIn(d["quote"], case["excerpt"])
                self.assertEqual(bool(d["warning"]), case["warning"])

    def test_restore_personal_database_once(self):
        with TemporaryDirectory() as tmp:
            source = Path(tmp) / "이전 공간, 프로필.db"
            target = Path(tmp) / "new.db"
            old = Board(source)
            first = starter("demo", NOW)["items"][0]
            record = old.action("mine", "save", {**first, "id": None}, 0, NOW)
            before = source.read_bytes()
            new = Board(target)
            new.action("mine", now=NOW)
            demo = new.action("demo", now=NOW)
            self.assertEqual(migrate(source, target), 1)
            self.assertEqual(new.action("mine", now=NOW)["items"], record["items"])
            self.assertEqual(new.action("demo", now=NOW), demo)
            with self.assertRaises(Bad):
                migrate(source, target)
            self.assertEqual(source.read_bytes(), before)
