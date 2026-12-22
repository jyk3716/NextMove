"""E47 synthetic only. No browser, user profile, user files or calendar connection."""
import argparse
import asyncio
from hashlib import sha256
from datetime import datetime, timedelta, timezone
import http.client
from importlib.metadata import version
import json
import os
from pathlib import Path
import tempfile
from time import monotonic
from types import SimpleNamespace
from unittest.mock import patch
from uuid import uuid4

from service import agent, board, preparation, scout
from service.evaluation import save, signature

NOW = datetime(2026, 12, 20, 9, tzinfo=board.KST)
EXPERIENCE = "동아리 축제에서 부스 장식을 담당했다.\nPython으로 AI 에이전트의 도구 호출 오류를 분석하고 재시도 로직을 구현했다."
SKIP = ["2026-12-20", "2026-12-22"]
MOCK = [{"document": 1, "experience": 2, "action": "지원서에 도구 호출 오류를 해결한 과정을 작성하세요."},
        {"document": 2, "experience": 2, "action": "프로젝트 기획서에서 Python 재시도 로직을 검증할 테스트를 설계하세요."}]


def recorded():
    text = (board.ROOT/"evaluation/reference/e47-demo.json").read_text(encoding="utf-8")
    board.ensure(sha256(text.encode()).hexdigest() ==
                 "d7e4ed16589e69770531068f93cf71c965819888b30cdd51acc7325eafd156f9",
                 "고정 예시가 변경되어 전송을 중지했어요.")
    return json.loads(text)


def fixture(db):
    base = db.action("demo", now=NOW)
    state = db.action("demo", "scenario", {"step": "start"}, base["rev"], NOW)
    item = next(a for a in state["items"] if a["url"] == "https://demo.example/program/2")
    assert item["docs"] == ["지원서", "프로젝트 기획서"] and item["decision"] == "RECOMMEND"
    return state, item, dict(id=item["id"], stamp=item["stamp"], experience=EXPERIENCE, days=SKIP)


def exercise(live=False, port=11434):
    from nextmove import local_model
    model = local_model.MODEL
    digest = json.loads((board.ROOT/"evaluation/engine-052.json").read_bytes())["models"][model]
    report = dict(experiment="E47", synthetic=True, live=live, complete=False, requests=0,
                  model=model, digest=digest if live else "mock", sdk=version("deepagents"),
                  started=board.clock().isoformat(), excluded=SKIP)
    folder = board.ROOT / "evaluation/results"
    original = local_model.request
    conn = http.client.HTTPConnection

    def loopback(host, port_number, **kw):
        board.ensure((host, port_number) == ("127.0.0.1", 11434), "로컬 전용")
        return conn(host, port, **kw)

    def request(endpoint, body):
        board.ensure(endpoint == "/api/chat" and not report["requests"], "요청 한도 초과")
        report.update(input=json.loads(body["messages"][1]["content"]), payload=signature(body))
        if live:
            report["requests"] = 1
            save(path, report)
            response = original(endpoint, body)
        else:
            response = dict(model=model, done=True, done_reason="stop",
                            message=dict(content=json.dumps(dict(steps=MOCK), ensure_ascii=False)))
        report["response"] = response["message"]["content"]
        return response

    proxy = SimpleNamespace(client=SimpleNamespace(HTTPConnection=loopback))
    with tempfile.TemporaryDirectory() as tmp, patch.object(agent, "http", proxy), patch.object(local_model, "http", proxy):
        db = scout.WatchBoard(Path(tmp)/"demo.db")
        state, item, data = fixture(db)
        plans = preparation.Plans(db, lambda: NOW)
        report["baseline"] = item["artifact"]["checklist"]
        if live:
            board.ensure(agent.available() == digest == local_model.installed_digest(), "모델 해시 확인 필요")
            folder.mkdir(parents=True, exist_ok=True)
            path = folder / "E47-revised.json"
            path.touch(exist_ok=False)
            print(path, flush=True)
        started = monotonic()
        try:
            with patch.object(agent, "available", return_value=digest), patch.object(local_model, "request", request):
                preview = plans.preview("demo", data, state["rev"])
            tasks = preview["tasks"]
            report.update(tasks=tasks, trace=preview["trace"], scores={
                "documents": [r["doc"] for r in tasks] == item["docs"],
                "relevance": all(r["experience"] == 2 for r in tasks),
                "distinct_actions": all(r["ai"] and r["doc"] in r["action"] for r in tasks)
                                    and len(set(r["action"] for r in tasks)) == len(tasks),
                "dates": [r["day"] for r in tasks] == ["2026-12-21", "2026-12-23"],
                "approval": db.action("demo", now=NOW)["rev"] == state["rev"],
            })
            saved = plans.resolve("demo", dict(token=preview["token"], approve=True), state["rev"])
            current = board.find(saved, item["id"])
            report["scores"]["applied"] = current.get("plan") == tasks and current["approval"] == "pending"
            report["complete"] = True
        finally:
            report.update(seconds=round(monotonic()-started, 3), ended=board.clock().isoformat())
            if live:
                save(path, report)
    return report


def publish(client, announce=None):
    """Replay only the verified, fixed synthetic trace. No caller-supplied payloads."""
    report = recorded()
    project = "NextMove-synthetic"
    root = uuid4()
    # The non-batch LangSmith API requires an explicit order for traced runs.
    # Replay timestamps describe upload order, not the historical model latency.
    def order(start, run_id):
        return f"{start.strftime('%Y%m%dT%H%M%S%fZ')}{run_id}"

    start = datetime.now(timezone.utc)
    root_order = order(start, root)
    previous = start
    common = dict(project_name=project, trace_id=root)
    if announce:
        announce(str(root))
    client.create_run("E47-replay", {"case": "KDT", "excluded": report["excluded"]}, "chain",
                      id=root, tags=["synthetic", "replay"], start_time=start,
                      dotted_order=root_order, **common)
    for name, kind, inputs, outputs in [
        ("checklist", "chain", {}, {"items": report["baseline"]}),
        ("read_application", "tool", {}, report["input"]),
        ("qwen3:4b", "llm", report["input"],
         {"response": report["response"]}),
        ("submit_plan", "tool", json.loads(report["response"]), {"plan": report["tasks"]}),
    ]:
        child = uuid4()
        child_start = max(datetime.now(timezone.utc), previous + timedelta(microseconds=1))
        previous = max(datetime.now(timezone.utc), child_start)
        client.create_run(name, inputs, kind, id=child, parent_run_id=root, outputs=outputs,
                          start_time=child_start, end_time=previous,
                          dotted_order=root_order + "." + order(child_start, child), **common)
    client.update_run(root, outputs={"trace": report["trace"], "seconds":report["seconds"],
                                     "baseline": report["baseline"], "personalized": report["tasks"],
                                     "checks": report["scores"]}, end_time=max(datetime.now(timezone.utc), previous),
                      trace_id=root, dotted_order=root_order)
    project_id = client.read_project(project_name=project).id
    for name, passed in report["scores"].items():
        client.create_feedback(run_id=root, key=name, score=int(passed), session_id=project_id,
                               trace_id=root)
    client.flush()
    return str(root)


async def read_trace(client, root, project_id):
    """Query a single known trace, including all immediate child records."""
    page = await client.traces.list_runs(
        str(root), project_id=project_id,
        selects=["ID", "NAME", "RUN_TYPE", "PARENT_RUN_IDS", "PROJECT_ID",
                 "TRACE_ID", "OUTPUTS", "FEEDBACK_STATS"],
    )
    board.ensure(not page.next_cursor, "가상 추적이 예상보다 큽니다.")
    runs = page.items or []
    roots = [r for r in runs if str(r.id) == root and str(r.trace_id) == root
             and str(r.project_id) == project_id]
    if len(roots) == 1 and roots[0].outputs is None:
        # Use the same event loop for both calls on the shared async client.
        detail = await client.runs.retrieve(
            root, project_id=project_id, selects=["ID", "PROJECT_ID", "TRACE_ID", "OUTPUTS"])
        board.ensure(str(detail.id) == root and str(detail.trace_id) == root
                     and str(detail.project_id) == project_id, "가상 상위 실행 상세 ID 확인 필요")
        roots[0].outputs = detail.outputs
    return runs


def verify_upload(client, root, report_status=None):
    """Read back only this synthetic trace. Never retry a write on an ambiguous result."""
    expected = recorded()
    root = str(root)
    project_id = str(client.read_project(project_name="NextMove-synthetic").id)
    runs = asyncio.run(read_trace(client, root, project_id))
    roots = [r for r in runs if str(r.id) == root]
    children = [r for r in runs if [str(p) for p in (r.parent_run_ids or [])] == [root]]
    if report_status:
        report_status(f"Trace read: {len(runs)} runs, {len(roots)} root, {len(children)} direct children.")
    board.ensure(len(roots) == 1 and len({str(r.id) for r in runs}) == len(runs)
                 and all(str(r.trace_id) == root and str(r.project_id) == project_id for r in runs),
                 "가상 추적 ID 및 프로젝트 확인 필요")
    run = roots[0]
    # The API returns the originally stored casing, even when the SDK's
    # generated RunType annotation lists uppercase literals only.
    def kind(row):
        return (row.run_type or "").casefold()

    board.ensure(run.name == "E47-replay" and kind(run) == "chain"
                 and not run.parent_run_ids, "가상 상위 실행 이름·유형·부모 확인 필요")
    names = {"checklist": "chain", "read_application": "tool", "qwen3:4b": "llm", "submit_plan": "tool"}
    board.ensure(len(runs) == 5 and len(children) == 4
                 and {c.name: kind(c) for c in children} == names, "하위 실행 이름·유형 확인 필요")
    if report_status:
        report_status("Run names and types: matched.")
    outputs = run.outputs
    board.ensure(isinstance(outputs, dict), "가상 상위 실행 출력 미조회")
    for field, target in (("checks", "scores"), ("personalized", "tasks"), ("trace", "trace")):
        board.ensure(outputs.get(field) == expected[target], f"가상 상위 실행 출력 불일치: {field}")
    if report_status:
        report_status("Root outputs: checks, personalized plan, tool trace matched.")
    want = {k: int(v) for k, v in expected["scores"].items()}
    # SmithDB independently aggregates actual feedback points, not the root
    # outputs. Require one numeric point per expected key; a legacy feedback
    # listing is a read-only alternative if the aggregate has not appeared.
    stats = run.feedback_stats or {}
    verified = (set(stats) == set(want) and all(
        s.n == 1 and s.avg == want[k] and not s.errors and not s.contains_thread_feedback
        for k, s in stats.items()))
    if not verified:
        feedback = list(client.list_feedback(run_ids=[root]))
        scores = {f.key: f.score for f in feedback}
        if report_status:
            report_status(f"Feedback read: {len(feedback)} records; {len(stats)} aggregate keys.")
        verified = len(feedback) == len(want) and scores == want
    elif report_status:
        report_status(f"Feedback read: {len(stats)} keys, one point each.")
    board.ensure(verified, "평가 6건 확인 필요")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--live", action="store_true")
    parser.add_argument("--port", type=int, choices=(11434, 21443), default=11434)
    parser.add_argument("--upload", action="store_true", help="Replay the fixed E47 recording on LangSmith")
    parser.add_argument("--verify", help="Check an existing synthetic run ID without creating another run")
    args = parser.parse_args()
    remote = args.upload or args.verify is not None
    key = os.environ.get("NEXTMOVE_LANGSMITH_API_KEY") if remote else None
    if remote and (not key or args.live or (args.upload and args.verify is not None)):
        parser.error("고정 예시 전송에는 NEXTMOVE_LANGSMITH_API_KEY가 필요하며 --live와 함께 쓸 수 없습니다.")
    if remote:
        from uuid import UUID
        recorded()
        from langsmith import Client
        client = Client(api_key=key, api_url="https://api.smith.langchain.com", auto_batch_tracing=False)
        root = publish(client, announce=lambda run: print("LangSmith attempt:", run, flush=True)) if args.upload else str(UUID(args.verify))
        print("LangSmith", root, flush=True)
        verify_upload(client, root, report_status=lambda message: print(message, flush=True))
        print("Verified: 1 root, 4 child runs, 6 scores.")
    else:
        print(json.dumps(exercise(args.live, args.port), ensure_ascii=False, indent=2))
