"""E27. Exercise the web review function on synthetic events, never a personal DB."""

import argparse
from datetime import datetime
from hashlib import sha256
import http.client
from importlib.metadata import version
import json
from pathlib import Path
import tempfile
from unittest.mock import patch

from service import board, context_review
from service.evaluation import save
from nextmove import local_model

NOW = datetime(2026, 12, 19, 10, tzinfo=board.KST)
LIMIT = 5
CASES = (
    ("심화 과정 추천", 2, "RECOMMEND", "pending"),
    ("동일 공고 재저장", 2, "RECOMMEND", "pending"),
    ("카드 조건 미확인", 1, "DEFER", "none"),
    ("기존 추천 마감 변경", 3, "UPDATE", "pending"),
    ("심화 수강 이력 변경", 2, "RETRACT", "none"),
    ("일정 등록 거절", 0, "RECOMMEND", "rejected"),
)


def exercise(db, digest, record):
    state = db.action("demo", now=NOW)
    for name, index, expected, approval in CASES:
        item = state["items"][index]
        uid = item["id"]
        if expected == "RETRACT":
            state = db.action("demo", "profile", {**state["profile"], "advanced_kdt_used": True},
                              state["rev"], NOW)
            item = board.find(state, uid)
        row = dict(event=name, title=item["title"], checks=item["checks"],
                   deadline=item["end"], docs=item["docs"], policy=item["decision"],
                   reason=item["reason"], before=item["approval"], steps=[])
        if name == "동일 공고 재저장":
            previous = state
            state = db.action("demo", "save", item, state["rev"], NOW)
            board.ensure(state["logs"] == previous["logs"] and state["items"] == previous["items"],
                         "중복 입력이 결과를 변경했습니다.")
            row["new_notifications"] = 0
        else:
            result = context_review.review(item, state["profile"], digest, instant=NOW)
            trace = dict(result["trace"])
            row["event_id"] = trace.pop("event")
            row.update(trace, proposed=result["action"], guard=result["guard"],
                       task_source=result["source"], reference=board.build(item)[0])
            args = dict(id=uid, stamp=item["stamp"])
            state = db.action("demo", "ai_result", dict(**args, result=result), now=NOW)
            board.ensure(board.find(state, uid)["approval"] == row["before"], "자동 승인 발생")
            if approval == "rejected":
                state = db.action("demo", "reject", args, state["rev"], NOW)
        final = board.find(state, uid)
        row.update(approval=final["approval"], final=final["decision"],
                   result=final["message"], checklist=(final["artifact"] or {}).get("checklist", []))
        record(row)
        board.ensure((row["policy"], row["final"], row["approval"]) == (expected, expected, approval),
                     "정책 또는 승인 상태 불일치")


def run(port=11434):
    folder = board.ROOT / "evaluation/results"
    folder.mkdir(exist_ok=True, parents=True)
    path = folder / "E27_TRACE.json"
    engine = json.loads((board.ROOT / "evaluation/engine-052.json").read_bytes())
    digest = engine["models"]["qwen3:4b"]
    report = dict(experiment="E27", mode="live", synthetic=True, complete=False, calls=0,
                  model="qwen3:4b", digest=digest, limit=LIMIT, rows=[], at=NOW.isoformat(),
                  sdk=version("deepagents"), port=port, started=board.clock().isoformat(),
                  files={p: sha256((board.ROOT / p).read_bytes()).hexdigest() for p in (
                      "service/context_review.py", "service/agent.py", "service/review_guard.py",
                      "service/board.py", "engine/nextmove/local_model.py", "scripts/trace_054.py")})

    def request(endpoint, body=None):
        board.ensure(endpoint in ("/api/tags", "/api/chat"), "허용되지 않은 요청")
        if body is not None:
            board.ensure(body["model"] == report["model"] and report["calls"] < LIMIT,
                         "모델 또는 호출 한도 오류")
            report["calls"] += 1
            save(path, report)
        conn = http.client.HTTPConnection("127.0.0.1", port, timeout=120 if body else 4)
        try:
            conn.request("POST" if body else "GET", endpoint,
                         body=json.dumps(body, ensure_ascii=False).encode() if body else None,
                         headers={"Content-Type": "application/json"})
            response = conn.getresponse()
            board.ensure(response.status == 200, "로컬 Ollama 응답 오류")
            return json.load(response)
        finally:
            conn.close()

    def record(row):
        report["rows"].append(row)
        save(path, report)
        print(row["event"], row.get("proposed"), row["final"], row["approval"], flush=True)

    with patch.object(local_model, "request", request), tempfile.TemporaryDirectory() as tmp:
        board.ensure(local_model.installed_digest() == digest, "로컬 모델 해시 불일치")
        board.ensure(not path.exists(), "기존 E27 결과를 먼저 확인하세요.")
        with (folder / ".E27.run").open("x", encoding="utf8") as marker:
            marker.write(report["started"])
        try:
            exercise(board.Board(Path(tmp) / "demo.db"), digest, record)
            board.ensure(report["calls"] == LIMIT and len(report["rows"]) == len(CASES),
                         "실행 건수 불일치")
            board.ensure(local_model.installed_digest() == digest, "실측 중 모델 변경")
            report["complete"] = True
        finally:
            report["finished"] = board.clock().isoformat()
            save(path, report)
            print(path, report["complete"], report["calls"], flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--live", action="store_true", required=True)
    parser.add_argument("--port", type=int, choices=(11434, 21435), default=11434)
    run(parser.parse_args().port)
