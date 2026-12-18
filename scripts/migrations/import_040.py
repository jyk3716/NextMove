"""Opt-in SQLite snapshot. Read only the previous personal space, never overwrite a new one."""

import json
from contextlib import closing
import sqlite3
from service.board import ROOT, Board, Bad, ensure


def migrate(source, target):
    ensure(source.is_file(), "이전 데이터가 없어요. 폴더 위치를 확인하세요.")
    with closing(
        sqlite3.connect(source.resolve().as_uri() + "?mode=ro", uri=True)
    ) as src:
        row = src.execute("SELECT data FROM spaces WHERE id='mine'").fetchone()
    ensure(row, "이전 버전에 내 공고 공간이 없어요.")
    doc = json.loads(row[0])
    ensure(
        isinstance(doc.get("items"), list)
        and "training" in doc["profile"]
        and "education" in doc["profile"],
        "이전 버전의 DB 형식이 다릅니다.",
    )
    Board(target)
    with closing(sqlite3.connect(target)) as db, db:
        db.execute("BEGIN IMMEDIATE")
        old = db.execute("SELECT data FROM spaces WHERE id='mine'").fetchone()
        if old:
            current = json.loads(old[0])
            ensure(
                current.get("rev") == 0
                and not current["items"]
                and not current["logs"],
                "새 버전의 개인 기록이 있어 가져오기를 중단했어요. 덮어쓰지 않았습니다.",
            )
        doc["rev"] += 1
        db.execute(
            "INSERT OR REPLACE INTO spaces VALUES ('mine',?)",
            (json.dumps(doc, ensure_ascii=False),),
        )
    return len(doc["items"])


def main(previous="NextMove-040"):
    try:
        count = migrate(
            ROOT.parent / previous / "data" / "nextmove.db",
            ROOT / "data" / "nextmove.db",
        )
        print("이전 개인 공간을 복사했어요. 공고", count, "건 · 앱을 다시 열어 주세요.")
    except Bad as exc:
        print(exc)
        return 1
    except (OSError, sqlite3.Error, ValueError, KeyError, TypeError, AttributeError):
        print("이전 DB를 가져올 수 없어요. 경로와 설치 버전을 확인하세요.")
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
