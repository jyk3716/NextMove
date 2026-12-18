"""Version-bound approvals. SQLite transaction and unique key for simulated calendar writes."""

import hashlib
from datetime import datetime
from .policy import KST, fingerprint


class Calendar:
    def __init__(self, db):
        self.db = db
        self.db.executescript("""
        CREATE TABLE IF NOT EXISTS approvals (
        id TEXT PRIMARY KEY, notice TEXT, version TEXT, deadline TEXT, status TEXT);
        CREATE TABLE IF NOT EXISTS calendar (id TEXT PRIMARY KEY,notice TEXT, deadline TEXT);
        """)

    def status(self, key):
        r = self.db.execute(
            "select status from approvals where id=?", (key,)
        ).fetchone()
        return r[0] if r else None

    def request(self, notice, version, deadline):
        key = hashlib.sha256(
            f"{notice}|{version}|{deadline}|calendar".encode()
        ).hexdigest()
        with self.db:
            new = self.db.execute(
                "INSERT OR IGNORE INTO approvals values (?,?,?,?,'PENDING')",
                (key, notice, version, deadline),
            ).rowcount
        return key, new

    def invalidate(self, notice):
        with self.db:
            return self.db.execute(
                "UPDATE approvals SET status='INVALIDATED' WHERE notice=? AND status='PENDING'",
                (notice,),
            ).rowcount

    def respond(self, key, choice, version, now):
        if choice not in ("approve", "reject", "cancel"):
            raise ValueError("unknown response")
        with self.db:
            self.db.execute("BEGIN IMMEDIATE")
            row = self.db.execute(
                "SELECT notice,version,deadline,status FROM approvals WHERE id=?",
                (key,),
            ).fetchone()
            if not row:
                raise KeyError("unknown approval")
            notice, bound, deadline, state = row
            if state != "PENDING":
                return state, 0
            expires = datetime.strptime(deadline, "%Y-%m-%d %H:%M KST").replace(
                tzinfo=KST
            )
            writes = 0
            if bound != version or datetime.fromisoformat(now) >= expires:
                state = "INVALIDATED"
            elif choice == "approve":
                writes = self.db.execute(
                    "INSERT OR IGNORE INTO calendar VALUES (?,?,?)",
                    (key, notice, deadline),
                ).rowcount
                state = "EXECUTED"
            else:
                state = "REJECTED" if choice == "reject" else "CANCELLED"
            self.db.execute("UPDATE approvals SET status=? WHERE id=?", (state, key))
            return state, writes


def replay_controls(event, store, reader):
    """Only local, synthetic commands are allowed. No tool accepts model-generated consent."""
    existing = store.get(event["id"])
    if existing:
        return {**existing, "replay": True, "notifications": 0, "mock_writes": 0}
    cal = Calendar(store.db)
    notice = event["notice_id"]
    raw = reader("notices", event["file"])
    version = fingerprint(raw)
    deadline = next(x[4:].strip() for x in raw.splitlines() if x.startswith("마감:"))
    history = []
    requests = writes = 0
    key = None
    for step in event["steps"]:
        created = written = 0
        if step == "request":
            key, created = cal.request(notice, version, deadline)
            requests += created
        elif step == "change":
            version = fingerprint(reader("notices", event["change"]))
            cal.invalidate(notice)
        else:
            _, written = cal.respond(key, step, version, event["at"])
            writes += written
        history.append(
            dict(
                step=step,
                status=cal.status(key),
                asked=created,
                writes=written,
                source_version=version,
            )
        )
    status = cal.status(key)
    reason = {
        "INVALIDATED": "VERSION_CHANGED",
        "REJECTED": "USER_REJECTED",
        "EXECUTED": "APPROVED_ONCE",
        "CANCELLED": "USER_CANCELLED",
        "PENDING": "AWAITING_APPROVAL",
    }[status]
    count = store.db.execute(
        "select count(*) from calendar where notice=?", (notice,)
    ).fetchone()[0]
    out = dict(
        event_id=event["id"],
        notice_id=notice,
        decision=status,
        reason=reason,
        notifications=requests,
        artifacts=0,
        artifact=None,
        approval_id=key,
        actions=history,
        mock_writes=writes,
        calendar_count=count,
        external_writes=0,
        tool_calls=[],
        model_calls=0,
        usage=[],
        execution_mode="local_control",
        replay=False,
    )
    store.record(out)
    return out
