import json
import sqlite3


class Store:
    def __init__(self, path):
        self.db = sqlite3.connect(path)
        self.db.execute(
            "CREATE TABLE IF NOT EXISTS decisions (event_id TEXT PRIMARY KEY, notice_id TEXT NOT NULL, payload TEXT NOT NULL)"
        )

    def get(self, event_id):
        row = self.db.execute(
            "SELECT payload FROM decisions WHERE event_id=?", (event_id,)
        ).fetchone()
        return json.loads(row[0]) if row else None

    def latest(self, notice_id):
        # Preserve the last recommendation even through duplicate SILENT events.
        rows = self.db.execute(
            "SELECT payload FROM decisions WHERE notice_id=? ORDER BY rowid DESC",
            (notice_id,),
        ).fetchall()
        for row in rows:
            data = json.loads(row[0])
            if data["decision"] == "RETRACT":
                return None
            if data["decision"] in ("RECOMMEND", "UPDATE"):
                return data
        return None

    def record(self, result):
        with self.db:
            self.db.execute(
                "INSERT INTO decisions VALUES (?,?,?)",
                (
                    result["event_id"],
                    result["notice_id"],
                    json.dumps(result, ensure_ascii=False),
                ),
            )

    def count(self):
        return self.db.execute("SELECT count(*) FROM decisions").fetchone()[0]

    def close(self):
        self.db.close()
