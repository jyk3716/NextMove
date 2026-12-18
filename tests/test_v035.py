import unittest
from nextmove.evidence import compare_history, parse_notice
from nextmove.runtime import context, materialize
from nextmove.policy import assess
from tests.samples import EVENTS, PROFILE


class Changes(unittest.TestCase):
    def setUp(self):
        self.event = EVENTS[5]
        self.raw, self.prior, self.p = context(self.event, PROFILE, None)

    def evaluate(self, raw, ev=None, prev=True):
        prior = self.prior if prev else None
        history = compare_history(raw, parse_notice(raw), self.p, prior)
        draft = materialize(
            raw,
            "",
            dict(proposed_action="SILENT", rationale="변경 오판 재현", checklist=[]),
            local=True,
        )
        return history, assess(self.p, ev or self.event, raw, "", prior, draft)

    def test_deadline_shortened(self):
        h, r = self.evaluate(self.raw)
        self.assertEqual(
            (
                h["마감 변동"],
                h["프로필 비교"],
                h["본문 비교"],
                h["지원 자격 문구 비교"],
            ),
            ("앞당김", "동일", "변경됨", "동일"),
        )
        self.assertEqual(
            (r["decision"], r["artifact"]["prepare_by"]),
            ("UPDATE", "2026-12-19 18:00 KST"),
        )
        self.assertNotIn("UPDATE", str(h))

    def test_extension(self):
        h, r = self.evaluate(self.raw.replace("12-20", "12-27"))
        self.assertEqual((h["마감 변동"], r["decision"]), ("연장", "UPDATE"))

    def test_no_change(self):
        h, r = self.evaluate(self.raw.replace("12-20 18", "12-22 20"))
        self.assertEqual(
            (h["마감 변동"], h["본문 비교"], r["decision"]), ("동일", "동일", "SILENT")
        )

    def test_new_record(self):
        h, r = self.evaluate(self.raw, prev=False)
        self.assertNotIn("마감 변동", h)
        self.assertEqual(r["decision"], "RECOMMEND")

    def test_concurrent_disqualification_precedes_update(self):
        h, r = self.evaluate(
            self.raw.replace("현재 대학 재학생", "대학교 기졸업자만 지원 가능")
        )
        self.assertEqual(
            (h["지원 자격 문구 비교"], h["마감 변동"], r["decision"]),
            ("변경됨", "앞당김", "RETRACT"),
        )

    def test_closed_and_already_applied(self):
        for ev, reason in [
            (dict(self.event, at="2026-12-20T18:00:00+09:00"), "CLOSED"),
            (dict(self.event, applied=True), "ALREADY_APPLIED"),
        ]:
            self.assertEqual(self.evaluate(self.raw, ev)[1]["reason"], reason)

    def test_preference_change(self):
        raw, prev, p = context(EVENTS[10], PROFILE, None)
        h = compare_history(raw, parse_notice(raw), p, prev)
        self.assertEqual(
            (h["마감 변동"], h["프로필 비교"], h["본문 비교"]),
            ("이전 마감 기록 없음", "변경됨", "동일"),
        )
