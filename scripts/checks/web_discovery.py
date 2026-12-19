"""E31/E32. Read-only discovery or replay, temporary SQLite, never the personal board."""
import argparse
from collections import Counter
from copy import deepcopy
from datetime import datetime
from hashlib import sha256
import json
from pathlib import Path
import tempfile

from service import board, linked, scout, sources


def run(args, *, collector=None, sites=None):
    selected = list(sites if sites is not None else sources.SITES)
    instant = datetime.fromisoformat(args.at).astimezone(board.KST) if args.at else board.clock()
    mode = "direct"
    hashes = {}
    leads = []
    pages = {}
    extra = []
    if args.directory:
        mode = "reader-replay"
        for name in ("directory", "pages", "previous"):
            path = getattr(args, name)
            if path:
                hashes[name] = sha256(path.read_bytes()).hexdigest()
        leads = list(sources.developer_events(args.directory.read_text(encoding="utf-8-sig"), instant.date()))[:100]
        if args.pages:
            pages = json.loads(args.pages.read_text(encoding="utf-8-sig"))
        if args.previous:
            extra = json.loads(args.previous.read_text(encoding="utf-8-sig"))
        if args.plan:
            groups = linked.plan(leads, [])
            return dict(listed=len(leads), urls=[url for jobs in groups.values() for _, urls in jobs for url in urls])
    elif args.plan or args.pages or args.previous:
        raise ValueError("공개 목록 파일이 필요합니다.")

    observations = None

    def collect(sites, now, previous):
        nonlocal observations
        if mode == "direct":
            if observations is None:
                observations = (collector or sources.collect)(sites, now, previous)
            return deepcopy(observations)
        rows, info = linked.enrich(leads, previous, rendered=pages)
        return rows + extra, [dict(site="dev", found=len(leads), **info)]

    def counts(state):
        return dict(Counter(c["decision"] for c in state["radar"]["cards"].values()))

    with tempfile.TemporaryDirectory() as tmp:
        db = scout.WatchBoard(Path(tmp)/"check.db", collect)
        init = db.action("mine", now=instant)
        profile = dict(init["profile"], name="검증용", graduation_month=args.graduation, adult=args.adult)
        configured = db.action("mine", "profile", profile, init["rev"], instant)
        # Health checks cover each connector, independently of a user's campus.
        db.action("mine", "settings", dict(enabled=False, interval=6, sites=selected,
                                           followSchool=False), configured["rev"], instant)
        result = db.scan(instant)
        initial = counts(result)
        first = result["radar"]["reports"]
        for url in args.confirm:
            c = result["radar"]["cards"].get(scout.identity(url))
            if not c or c["url"] != url or not c.get("question"):
                raise ValueError("이 주소에 확인할 조건이 없습니다.")
            result = db.action("mine", "confirm_condition", dict(
                key=c["key"], version=c["version"], answer="yes"), result["rev"], instant)
        after = counts(result)
        cards = list(result["radar"]["cards"].values())
        if len(cards) != len({c["key"] for c in cards}) or len(cards) != sum(after.values()):
            raise RuntimeError("중복 또는 분모 불일치")
        alerts = []
        for c in cards:
            if c["decision"] not in board.ACTIVE:
                continue
            if not c["official"] or c["closed"] or not c["proof"]:
                raise RuntimeError("원문 근거 없는 추천")
            item = board.find(result, c["item"]) if c.get("item") else None
            if item and item["approval"] != "pending":
                raise RuntimeError("승인 상태 오류")
            if not item and not c.get("until"):
                raise RuntimeError("보드 누락")
            alerts.append(dict(url=c["url"], title=c["title"], deadline=c["fields"]["deadline"] or c["until"],
                               approval=item["approval"] if item else None, tasks=len(c["fields"]["docs"])))
        # Replay identical observations. Never hit the public sites again for a duplicate check.
        if cards:
            repeated = db.scan(instant)
            duplicate = repeated["radar"]["alerts"]
            if (duplicate or len(repeated["items"]) != len(result["items"])
                    or set(repeated["radar"]["cards"]) != set(result["radar"]["cards"])
                    or counts(repeated) != after):
                raise RuntimeError("중복 알림 또는 보드 항목")
        else:
            duplicate = None
        official = sum(bool(c["official"]) for c in cards)
        verified = bool(official and alerts and duplicate == 0)
        coverage = (len(first) == len(selected)
                    and {r["site"] for r in first} == set(selected)
                    and all(r.get("status") == "ok" for r in first))
        complete = verified and coverage if mode == "direct" else bool(cards)
        return dict(experiment="E31-E32", mode=mode, now=instant.isoformat(), hashes=hashes,
                    recommendation_verified=verified, all_sources_ok=coverage,
                    cases=[dict(key=c["key"], site=c["site"], official=c["official"],
                                dynamic=bool(c.get("dynamic")), poster=bool(c.get("poster")),
                                decision=c["decision"]) for c in cards],
                    complete=complete, official=official, reports=first, previous=len(extra), unique=len(cards),
                    initial=initial, after=after, recommended=alerts, repeat_alerts=duplicate,
                    fields_missing=dict(Counter(v for c in cards for v in c["flags"])),
                    model_calls=0, personal_db=False)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for flag in ("directory", "pages", "previous"):
        parser.add_argument("--" + flag, type=Path)
    parser.add_argument("--plan", action="store_true")
    parser.add_argument("--at", help="ISO date and time including UTC offset")
    parser.add_argument("--graduation", default="")
    parser.add_argument("--adult", default="unknown", choices=("unknown", "yes", "no"))
    parser.add_argument("--confirm", action="append", default=[], help="A confirmed eligibility answer for this exact URL")
    args = parser.parse_args()
    if args.at and (not args.directory or datetime.fromisoformat(args.at).tzinfo is None):
        parser.error("--at requires replay and a timezone")
    summary = run(args)
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    if not args.plan and not summary["complete"]:
        raise SystemExit(2)
