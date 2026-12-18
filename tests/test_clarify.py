import copy
import tempfile
import unittest
from datetime import datetime, timedelta
from pathlib import Path

from service import board, clarify


class Confirm(unittest.TestCase):
    def setUp(self):
        self.now = datetime.fromisoformat("2026-12-19T12:00:00+09:00")
        self.db = board.Board(
            Path(self.enterContext(tempfile.TemporaryDirectory())) / "test.db"
        )
        self.state = self.db.action("demo", now=self.now)
        self.form = {
            "title": "AI 실습",
            "org": "기관",
            "source": "평일 10시 출석 필수. 프로젝트 경험 필요.",
            "docs": ["신청서"],
            "deadline": "2026-12-20T18:00",
            "topics": ["nlp"],
            "kind": "non_kdt",
            "rules": ["other_unknown"],
        }
        self.act("save", self.form)

    def act(self, op, data):
        self.state = self.db.action("demo", op, data, self.state["rev"], self.now)
        self.a = self.state["items"][0]

    def answer(self, **kw):
        return {
            "id": self.a["id"],
            "stamp": self.a["stamp"],
            "answers": {
                q["key"]: kw.get(q["key"], "yes") for q in clarify.questions(self.a)
            },
        }

    def test_partial_then_all_and_revoke(self):
        self.assertEqual(self.a["decision"], "DEFER")
        old = self.answer()
        self.assertEqual(set(old["answers"]), {"schedule", "experience", "remaining"})
        self.act("clarify", self.answer(schedule="unknown"))
        self.assertEqual(self.a["decision"], "DEFER")
        self.assertEqual(self.a["answers"]["experience"], "yes")
        with self.assertRaises(board.Conflict):
            self.act("clarify", old)
        self.act("clarify", self.answer())
        self.assertEqual(
            (self.a["decision"], self.a["approval"]), ("RECOMMEND", "pending")
        )
        self.act("approve", self.answer())
        self.act("clarify", self.answer())
        self.assertEqual(self.a["approval"], "approved")
        self.act("clarify", self.answer(experience="no"))
        self.assertEqual((self.a["decision"], self.a["approval"]), ("RETRACT", "none"))
        self.assertIsNone(self.a["artifact"])

    def test_no_and_unsure(self):
        self.act("clarify", self.answer(experience="no", remaining="unknown"))
        self.assertEqual(self.a["decision"], "SILENT")
        self.act("clarify", self.answer(remaining="unknown"))
        self.assertEqual(self.a["decision"], "DEFER")

    def test_invalid_and_stale(self):
        for bad in (
            {"remaining": "yes"},
            dict(self.answer()["answers"], fake="yes"),
            self.answer(schedule="true")["answers"],
        ):
            with self.assertRaises(board.Bad):
                self.act("clarify", dict(self.answer(), answers=bad))
        stale = self.answer()
        rev = self.state["rev"]
        self.act("star", stale)
        with self.assertRaises(board.Conflict):
            self.db.action("demo", "clarify", stale, rev, self.now)
        self.now += timedelta(days=2)
        with self.assertRaises(board.Conflict):
            self.act("clarify", stale)

    def test_restrict_to_notice_and_drop_on_source_edit(self):
        unaffected = copy.deepcopy(self.state["items"][1:])
        self.act("clarify", self.answer())
        self.assertEqual(self.state["items"][1:], unaffected)
        self.act(
            "save",
            dict(
                self.form,
                id=self.a["id"],
                source="주말 출석 필요",
                answers={"remaining": "yes"},
            ),
        )
        self.assertNotIn("answers", self.a)
        self.assertEqual(self.a["decision"], "DEFER")

    def test_kdt_and_card_are_separate(self):
        self.act(
            "save",
            dict(
                self.form,
                id=self.a["id"],
                kind="card_other",
                rules=["prior_training_unknown", "card_holder"],
            ),
        )
        self.act("clarify", self.answer())
        self.assertEqual(self.a["checks"]["card_holder"], "미확인")
        self.assertEqual(self.a["decision"], "DEFER")
        self.act("profile", dict(self.state["profile"], card_holder=True))
        self.assertEqual(self.a["checks"]["prior_training_unknown"], "미확인")
        self.act("clarify", self.answer())
        self.assertEqual(self.a["decision"], "RECOMMEND")
        self.act("save", dict(self.form, id=self.a["id"], kind="regular_kdt"))
        self.act("clarify", self.answer())
        self.assertEqual(self.a["checks"]["regular_eligibility_missing"], "미확인")
        self.assertEqual(self.a["decision"], "DEFER")

    def test_personal_fields_and_profile_gate(self):
        self.act(
            "save",
            dict(
                self.form, id=self.a["id"], attendance="unknown", adult_only="required"
            ),
        )
        self.act("clarify", self.answer())
        self.assertEqual(self.a["attendance"], "yes")
        self.assertEqual(self.a["decision"], "DEFER")
        self.act("profile", dict(self.state["profile"], adult="yes"))
        self.assertEqual(self.a["decision"], "RECOMMEND")

    def test_generic_yes_never_clears_funding_rule(self):
        for kind in ("regular_kdt", "advanced_kdt", "card_other"):
            self.act("save", dict(self.form, id=self.a["id"], kind=kind))
            self.act("clarify", self.answer())
            self.assertEqual(self.a["decision"], "DEFER")
            self.assertTrue(any(k.endswith("_missing") for k in self.a["checks"]))
