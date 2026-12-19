"""E43. Scheduled scans of fixed public-style fixtures, never personal data."""
import argparse
import http.client
from copy import deepcopy
from datetime import datetime, timedelta
from hashlib import sha256
from importlib.metadata import version
import json
from pathlib import Path
import tempfile
from time import perf_counter
from unittest.mock import patch

from service import board, scout, agent
from service.evaluation import save

NOW = datetime(2026, 12, 19, 10, tzinfo=board.KST)
MODEL = "qwen3:4b"
LIMIT = 2


def exercise(enabled, calls):
    now = NOW
    events = []
    records = []
    rows = scout.scenario(NOW, "start")

    def collect(sites, moment, previous):
        board.ensure(sites == ["af"], "예시 출처 오류")
        return deepcopy(rows), [dict(site="af", read=3, status="ok")]

    def action(op, **data):
        return db.action("mine", op, data, db.action("mine", now=now)["rev"], now)

    def scan(step):
        before = len(calls)
        start = perf_counter()
        with patch.object(board, "clock", return_value=now), patch.object(
                scout.context_review, "clock", return_value=now):
            state = db.scan(now, scheduled=True)
        radar = state["radar"]
        item, = state["items"]
        events.append(dict(step=step, at=now.isoformat(), alerts=radar["alerts"],
                           calls=len(calls)-before, final=item["decision"], approval=item["approval"],
                           deadline=item["deadline"], tasks=item["artifact"]["checklist"],
                           cards=[x["decision"] for x in radar["cards"].values()],
                           seconds=round(perf_counter()-start, 3)))
        return state, item

    with tempfile.TemporaryDirectory() as tmp:
        db = scout.WatchBoard(Path(tmp)/"e43.db", collect)
        action("settings", enabled=True, interval=1, sites=["af"], autoReview=enabled)
        state, original = scan("new")
        data = dict(id=original["id"], stamp=original["stamp"])
        approved = action("approve", **data)
        board.ensure(approved["items"][0]["approval"] == "approved", "승인 실패")
        now += timedelta(hours=1)
        scan("repeat")
        rows = scout.scenario(NOW, "earlier")
        now += timedelta(hours=1)
        state, updated = scan("earlier")
        try:
            action("approve", **data)
        except board.Bad:
            pass
        else:
            raise ValueError("이전 승인 재사용")
        state = action("reject", id=updated["id"], stamp=updated["stamp"])
        board.ensure(state["items"][0]["approval"] == "rejected" and
                     state["items"][0]["artifact"], "거절 후 준비물 오류")
        after = action("profile", **dict(state["profile"], advanced_kdt_used=True))
        item = after["items"][0]
        board.ensure(item["decision"] == "RETRACT" and item["approval"] == "none"
                     and not item["artifact"], "수강 이력 반영 실패")
        records = [entry for entry in reversed(after["radar"]["history"])
                   if entry["decision"] in board.ACTIVE]
        board.ensure([x["approval"] for x in records] == ["approved", "rejected"], "일정 이력 오류")
        board.ensure([x["alerts"] for x in events] == [1, 0, 1]
                     and [x["approval"] for x in events] == ["pending", "approved", "pending"]
                     and events[0]["cards"] == ["SILENT", "DEFER", "RECOMMEND"]
                     and updated["decision"] == "UPDATE" and updated["deadline"] < original["deadline"],
                     "알림·정정 검증 실패")
        return dict(scans=events, history=records, after_profile=item["decision"],
                    stale_approval_refused=True, personal_db=False)


def validate(report):
    for arm in ("control", "agent"):
        run = report[arm]
        for i, entry in enumerate(run["history"]):
            row = run["scans"][i*2]
            if arm == "control":
                board.ensure("assessment" not in entry, "대조군에 검토 존재")
                continue
            ai = entry["assessment"]
            board.ensure([x["tool"] for x in ai["steps"]] == ["read_context", "submit_assessment"]
                         and ai["tasks"] == row["tasks"] and ai["final"] == row["final"]
                         and ai["context"] == report["requests"][i]["input_sha256"],
                         "조회·제안·최종 결과 불일치")
        board.ensure([v["calls"] for v in run["scans"]] == ([1,0,1] if arm == "agent" else [0]*3),
                     "호출 횟수 오류")
    board.ensure(len(report["requests"]) == 2 and report["agent"]["history"][1]["assessment"]["previous"]["마감 변경"],
                 "마감 변경 확인 실패")


def live(folder, port):
    from nextmove import local_model
    from service.evaluation import signature
    digest = json.loads((board.ROOT/"evaluation/engine-052.json").read_bytes())["models"][MODEL]
    board.ensure(agent.available() == digest == local_model.installed_digest(), "Qwen3 4B 해시 확인 필요")
    folder.mkdir(exist_ok=True, parents=True)
    path = folder/"E43.json"
    board.ensure(not path.exists(), "기존 E43 확인 필요")
    report = dict(experiment="E43", synthetic=True, complete=False, requests=[], limit=LIMIT, port=port,
                  digest=digest, model=MODEL, sdk=version("deepagents"), started=board.clock().isoformat(),
                  files={p: sha256((board.ROOT/p).read_bytes()).hexdigest() for p in
                         ("service/scout.py", "service/board.py", "service/context_review.py",
                          "service/review_guard.py", "scripts/checks/auto_review.py")})
    original = local_model.request

    def request(endpoint, body=None):
        if body is None:
            board.ensure(endpoint == "/api/tags", "허용되지 않은 요청")
            return original(endpoint)
        board.ensure(endpoint == "/api/chat" and body["model"] == MODEL
                     and len(report["requests"]) < LIMIT and agent.available() == digest, "한도 또는 모델 오류")
        record = dict(input_sha256=signature(json.loads(body["messages"][-1]["content"])),
                      request_sha256=signature(body))
        report["requests"].append(record)
        save(path, report)
        print("E43", len(report["requests"]), record["input_sha256"], flush=True)
        response = original(endpoint, body)
        record.update(done=response.get("done"), response_sha256=signature(response))
        save(path, report)
        return response

    with (folder/".E43.run").open("x") as marker:
        marker.write(report["started"])
    try:
        with patch.object(local_model, "request", request):
            for key in ("control", "agent"):
                report[key] = exercise(key == "agent", report["requests"])
                save(path, report)
        validate(report)
        board.ensure(agent.available() == digest, "모델 변경")
        report["complete"] = True
    finally:
        report["finished"] = board.clock().isoformat()
        save(path, report)
        print(path, report["complete"], len(report["requests"]), flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--live", action="store_true")
    parser.add_argument("--port", type=int, choices=(11434, 21443), default=11434)
    args = parser.parse_args()
    if args.live:
        from types import SimpleNamespace
        from nextmove import local_model
        connection = http.client.HTTPConnection

        def loopback(host, port, **kw):
            board.ensure((host, port) == ("127.0.0.1", 11434), "로컬 Ollama 전용")
            return connection(host, args.port, **kw)

        proxy = SimpleNamespace(client=SimpleNamespace(HTTPConnection=loopback))
        with patch.object(agent, "http", proxy), patch.object(local_model, "http", proxy):
            live(board.ROOT/"evaluation/results", args.port)
    else:
        print(json.dumps(exercise(False, []), ensure_ascii=False, indent=2))
