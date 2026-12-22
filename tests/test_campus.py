import json
import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path

from service import scout, sources


class CampusTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / "test.sqlite"
        self.calls = []
        self.db = scout.WatchBoard(self.path, lambda sites, *_: (self.calls.append(sites) or [], []))

    def change(self, op, **values):
        s = self.db.action("mine")
        data = dict(s["profile"], name="테스트", **values) if op == "profile" else values
        return self.db.action("mine", op, data, s["rev"])["radar"]

    def test_recognition(self):
        for name in ("단국대", "단국대학교 (죽전캠퍼스)", "단국대 천안", "DKU"):
            self.assertEqual(scout.campus_site(name), "dku")
        for name in ("경희대", "경희대학교 국제캠퍼스", "경희대(서울)", "KHU"):
            self.assertEqual(scout.campus_site(name), "khu")
        for name in ("", "단국대학교사범대학부속고등학교", "경희사이버대학교", "서울대"):
            self.assertFalse(scout.campus_site(name))

    def test_profile_and_schedule(self):
        r = self.db.action("mine")["radar"]
        self.assertTrue(r["followSchool"])
        self.assertEqual(set(r["sites"]), {"af", "dev"})
        self.assertFalse(self.change("profile", school="단국대학교")["enabled"])
        self.change("settings", enabled=True, interval=6, sites=["dev"], followSchool=True)
        self.db.scan(scheduled=True)
        self.db.wake.clear()
        self.change("profile", school="경희대학교")
        self.assertTrue(self.db.wake.is_set())
        self.db.scan(scheduled=True)
        self.assertEqual(self.calls, [["dev", "dku", "dkuNotice"], ["dev", "khu"]])
        for name in ("", "미연결대"):
            self.assertEqual(self.change("profile", school=name)["sites"], ["dev"])

    def test_manual(self):
        self.change("settings", enabled=False, interval=3, sites=["af", "khu"], followSchool=False)
        r = self.change("profile", school="단국대학교")
        self.assertEqual(r["sites"], ["af", "khu"])
        self.assertEqual(r["campusSite"], "dku")
        r = self.change("settings", enabled=False, interval=3, sites=r["sites"], followSchool=True)
        self.assertEqual(r["sites"], ["af", "dku", "dkuNotice"])

    def test_legacy(self):
        for custom in (False, True):
            self.change("profile", school="단국대학교")
            with closing(sqlite3.connect(self.path)) as db, db:
                s = json.loads(db.execute("SELECT data FROM spaces WHERE id='mine'").fetchone()[0])
                s["radar"] = scout.initial()
                if custom:
                    s["radar"]["sites"] = ["khu"]
                db.execute("UPDATE spaces SET data=? WHERE id='mine'", (json.dumps(s),))
            r = self.db.action("mine")["radar"]
            self.assertEqual(r["followSchool"], not custom)
            self.assertEqual(r["sites"], ["khu"] if custom else ["af", "dev", "dku", "dkuNotice"])

    def test_six_source_default_gains_second_board(self):
        for follow, expected in ((True, ["af", "dev", "dku", "dkuNotice"]), (False, list(sources.FIRST_SIX))):
            radar = dict(scout.initial(), sites=list(sources.FIRST_SIX))
            if not follow:
                radar["followSchool"] = False
            scout.sync_sources(radar, dict(school="단국대학교"))
            self.assertEqual(radar["sites"], expected)
        saved = dict(scout.initial(), sites=["af", "dev", "dku"], followSchool=True)
        scout.sync_sources(saved, dict(school="단국대"))
        self.assertEqual(saved["sites"], ["af", "dev", "dku", "dkuNotice"])

    def test_school_only_and_inflight(self):
        self.change("profile", school="단국대")
        self.change("settings", enabled=True, interval=6, sites=["dku"], followSchool=True)

        def switch(*_):
            self.change("profile", school="")
            return [], [{"site": "dku", "status": "ok"}]

        self.db.collector = switch
        r = self.db.scan()["radar"]
        self.assertFalse(r["enabled"])
        self.assertEqual((r["sites"], r["reports"]), ([], []))
        self.assertEqual(self.db.scan(scheduled=True)["radar"]["sites"], [])
        self.assertEqual(self.change("profile", school="경희대")["sites"], ["khu"])
