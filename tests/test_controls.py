import unittest
from tempfile import TemporaryDirectory
from pathlib import Path
from nextmove.approval import Calendar
from nextmove.store import Store
from nextmove.runtime import execute
from tests.samples import EVENTS, PROFILE


class Controls(unittest.TestCase):
    def setUp(self):
        self.temp = TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.path = Path(self.temp.name) / "test.db"
        self.s = Store(self.path)
        self.addCleanup(self.s.close)
        self.cal = Calendar(self.s.db)
        self.when = "2026-12-18T16:00:00+09:00"
        self.args = ("abc", "v1", "2026-12-20 18:00 KST")

    def test_rejection_suppresses_repeat(self):
        key, _ = self.cal.request(*self.args)
        self.assertEqual(
            self.cal.respond(key, "reject", "v1", self.when), ("REJECTED", 0)
        )
        self.assertEqual(self.cal.request(*self.args), (key, 0))
        self.assertEqual(
            self.cal.respond(key, "approve", "v1", self.when), ("REJECTED", 0)
        )

    def test_restart(self):
        key, _ = self.cal.request(*self.args)
        other = Store(self.path)
        try:
            self.assertEqual(
                Calendar(other.db).respond(key, "approve", "v1", self.when),
                ("EXECUTED", 1),
            )
            self.assertEqual(
                self.cal.respond(key, "approve", "v1", self.when), ("EXECUTED", 0)
            )
        finally:
            other.close()

    def test_expired_without_notice(self):
        key, _ = self.cal.request(*self.args)
        self.assertEqual(
            self.cal.respond(key, "approve", "v1", "2026-12-20T18:00:00+09:00"),
            ("INVALIDATED", 0),
        )

    def test_stale_without_invalidate(self):
        key, _ = self.cal.request(*self.args)
        self.assertEqual(
            self.cal.respond(key, "approve", "v2", self.when), ("INVALIDATED", 0)
        )

    def test_cancel(self):
        key, _ = self.cal.request(*self.args)
        self.assertEqual(
            self.cal.respond(key, "cancel", "v1", self.when), ("CANCELLED", 0)
        )
        self.assertEqual(
            self.cal.respond(key, "approve", "v1", self.when), ("CANCELLED", 0)
        )

    def test_repeated_event(self):
        a = execute(EVENTS[9], PROFILE, self.s)
        b = execute(EVENTS[9], PROFILE, self.s)
        self.assertEqual(
            (a["mock_writes"], b["mock_writes"], b["notifications"], self.s.count()),
            (1, 0, 0, 1),
        )

    def test_invalid_consent(self):
        key, _ = self.cal.request(*self.args)
        with self.assertRaises(ValueError):
            self.cal.respond(key, "auto", "v1", self.when)
        self.assertEqual(self.cal.status(key), "PENDING")
