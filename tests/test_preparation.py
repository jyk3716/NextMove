import json
from datetime import datetime, timedelta
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import AsyncMock, Mock, patch

from scripts.checks import plan_comparison as comparison, preparation as check
from service import agent, board, preparation as plans, scout


class PlanTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.db = scout.WatchBoard(Path(tmp.name)/"test.db")
        self.state, self.item, self.data = check.fixture(self.db)
        self.rev = self.state["rev"]
        self.now = check.NOW
        self.pool = plans.Plans(self.db, lambda: self.now)

    def preview(self, tasks=check.MOCK):
        with patch.object(agent, "available", return_value="mock"), patch.object(
                plans.plan_agent, "propose", return_value=(tasks, [])):
            return self.pool.preview("demo", self.data, self.rev)

    def resolve(self, preview, approve=True):
        return self.pool.resolve("demo", dict(token=preview["token"], approve=approve), self.rev)

    def test_real_graph_fake_transport(self):
        result = check.exercise()
        self.assertTrue(result["complete"] and all(result["scores"].values()))
        self.assertEqual(result["requests"], 0)
        self.assertEqual([r["tool"] for r in result["trace"]], ["read_application", "submit_plan"])
        client = Mock()
        root = check.publish(client)
        self.assertEqual(client.create_run.call_count, 5)
        self.assertEqual(client.create_feedback.call_count, len(result["scores"]))
        self.assertTrue(all(str(c.kwargs["trace_id"]) == root for c in client.create_run.call_args_list))
        self.assertNotIn("윤정", str(client.mock_calls))

    def test_verify_replay_without_writing(self):
        from langsmith.types.run import Run
        from uuid import uuid4
        report = check.recorded()
        client = Mock()
        root = check.publish(client)
        client.reset_mock()
        project = str(uuid4())
        client.read_project.return_value.id = project
        run = Run(id=root, trace_id=root, name="E47-replay", run_type="CHAIN", project_id=project,
                  outputs=dict(checks=report["scores"], personalized=report["tasks"], trace=report["trace"]))
        children = [Run(id=str(uuid4()), trace_id=root, project_id=project,
                        name=n, run_type=t.upper(), parent_run_ids=[root]) for n, t in
                    [("checklist", "chain"), ("read_application", "tool"),
                     ("qwen3:4b", "llm"), ("submit_plan", "tool")]]
        page = SimpleNamespace(items=[run, *children], next_cursor=None)
        client.traces.list_runs = AsyncMock(return_value=page)
        client.list_feedback.return_value = [SimpleNamespace(key=k, score=int(v))
                                            for k, v in report["scores"].items()]
        check.verify_upload(client, root)
        client.traces.list_runs.assert_awaited_once()
        self.assertEqual(client.traces.list_runs.call_args.args, (root,))
        self.assertEqual(client.traces.list_runs.call_args.kwargs["project_id"], project)
        client.list_feedback.return_value = []
        with self.assertRaises(board.Bad):
            check.verify_upload(client, root)
        page.items.pop()
        with self.assertRaises(board.Bad):
            check.verify_upload(client, root)
        page.items.append(children[-1])
        children[-1].parent_run_ids = [root, str(uuid4())]
        with self.assertRaises(board.Bad):
            check.verify_upload(client, root)
        client.create_run.assert_not_called()
        client.create_feedback.assert_not_called()
        client.update_run.assert_not_called()
        client.read_run.assert_not_called()

    def test_verify_smithdb_stored_casing_and_output_detail(self):
        from langsmith.types.run import Run
        from langsmith._models import construct_type
        from uuid import uuid4
        report = check.recorded()
        root, project = str(uuid4()), str(uuid4())
        payload = dict(checks=report["scores"], personalized=report["tasks"], trace=report["trace"])
        # Use SDK response construction: the wire returns the stored lowercase
        # types although the generated Literal type only lists uppercase.
        def row(name, kind, run_id, parents, outputs=None):
            return construct_type(type_=Run, value=dict(
                id=run_id, trace_id=root, project_id=project, name=name,
                run_type=kind, parent_run_ids=parents, outputs=outputs))
        primary = row("E47-replay", "chain", root, [], payload)
        rows = [primary] + [row(n, t, str(uuid4()), [root]) for n, t in
                            [("checklist", "chain"), ("read_application", "tool"),
                             ("qwen3:4b", "llm"), ("submit_plan", "tool")]]
        client = Mock()
        client.read_project.return_value.id = project
        client.traces.list_runs = AsyncMock(return_value=SimpleNamespace(items=rows, next_cursor=None))
        client.list_feedback.return_value = [SimpleNamespace(key=k, score=int(v))
                                            for k, v in report["scores"].items()]
        client.runs.retrieve = AsyncMock(return_value=row("E47-replay", "chain", root, [], payload))
        status = []
        check.verify_upload(client, root, report_status=status.append)
        self.assertIn("Run names and types: matched.", status)
        self.assertIn("Root outputs: checks, personalized plan, tool trace matched.", status)
        client.runs.retrieve.assert_not_awaited()
        primary.outputs = None
        check.verify_upload(client, root)
        client.runs.retrieve.assert_awaited_once()
        primary.outputs = dict(payload, trace=[])
        with self.assertRaisesRegex(board.Bad, "trace"):
            check.verify_upload(client, root)
        primary.outputs = payload
        rows[1].run_type = "tool"
        with self.assertRaises(board.Bad):
            check.verify_upload(client, root)
        client.create_run.assert_not_called()
        client.update_run.assert_not_called()
        client.create_feedback.assert_not_called()

    def test_verify_smithdb_feedback_aggregate(self):
        from langsmith.types.run import Run, FeedbackStats
        from uuid import uuid4
        report = check.recorded()
        root, project = str(uuid4()), str(uuid4())
        run = Run(id=root, trace_id=root, name="E47-replay", run_type="CHAIN", project_id=project,
                  outputs=dict(checks=report["scores"], personalized=report["tasks"], trace=report["trace"]),
                  feedback_stats={k: FeedbackStats(n=1, avg=int(v), errors=0)
                                  for k, v in report["scores"].items()})
        rows = [run] + [Run(id=str(uuid4()), trace_id=root, project_id=project, name=n, run_type=t.upper(),
                            parent_run_ids=[root]) for n, t in
                       [("checklist", "chain"), ("read_application", "tool"),
                        ("qwen3:4b", "llm"), ("submit_plan", "tool")]]
        client = Mock()
        client.read_project.return_value.id = project
        client.traces.list_runs = AsyncMock(return_value=SimpleNamespace(items=rows, next_cursor=None))
        check.verify_upload(client, root)
        client.list_feedback.assert_not_called()
        next(iter(run.feedback_stats.values())).n = 2
        client.list_feedback.return_value = []
        with self.assertRaises(board.Bad):
            check.verify_upload(client, root)
        client.create_run.assert_not_called()
        client.create_feedback.assert_not_called()

    def test_replay_non_batch_wire_order(self):
        """Exercise the installed SDK serialization, not just mocked create_run."""
        from langsmith import Client
        from uuid import uuid4
        with patch.object(Client, "request_with_retries") as wire, \
                patch.object(Client, "read_project", return_value=SimpleNamespace(id=uuid4())), \
                patch.object(Client, "create_feedback") as feedback:
            client = Client(api_url="http://127.0.0.1:1", api_key="test-only", auto_batch_tracing=False)
            root = check.publish(client)
        posts = [json.loads(c.kwargs["request_kwargs"]["data"]) for c in wire.call_args_list
                 if c.args[0] == "POST" and c.args[1].endswith("/runs")]
        self.assertEqual(len(posts), 5)
        order = posts[0]["dotted_order"]
        self.assertTrue(order.endswith(root))
        self.assertEqual(posts[0]["trace_id"], root)
        self.assertEqual(posts[0]["id"], root)
        self.assertTrue(all(r["trace_id"] == r["parent_run_id"] == root for r in posts[1:]))
        self.assertTrue(all(r["dotted_order"].startswith(order + ".") and
                            r["dotted_order"].endswith(r["id"]) for r in posts[1:]))
        self.assertEqual([r["dotted_order"] for r in posts], sorted(r["dotted_order"] for r in posts))
        for r in posts:
            part = r["dotted_order"].split(".")[-1]
            start = datetime.fromisoformat(r["start_time"])
            self.assertEqual(part, start.strftime("%Y%m%dT%H%M%S%fZ") + r["id"])
            if r.get("end_time"):
                self.assertLessEqual(start, datetime.fromisoformat(r["end_time"]))
        patches = [json.loads(c.kwargs["request_kwargs"]["data"]) for c in wire.call_args_list
                   if c.args[0] == "PATCH" and c.args[1].endswith("/runs/" + root)]
        self.assertEqual(len(patches), 1)
        self.assertEqual(patches[0]["dotted_order"], order)
        self.assertEqual(patches[0]["trace_id"], root)
        self.assertEqual(feedback.call_count, 6)

    def test_redirect_unsubstantiated_plan_to_basic_guidance(self):
        exp = [dict(text="검색 원문을 연결했다.")]
        for action in ["지원서에 검색 성공률 90%를 쓰세요.", "지원서에 캐시 경험을 쓰세요.",
                       "지원서 experience 1 검색", "기획서에 검색 사례를 쓰세요."]:
            self.assertFalse(plans.supported("지원서", action, 1, exp))
        self.assertTrue(plans.supported("지원서", "지원서에 검색 사례를 쓰세요.", 1, exp))
        self.assertFalse(plans.supported("재학증명서", "재학증명서 유효기간 30일 확인", 0, []))
        self.assertTrue(plans.supported("재학증명서", "재학증명서 발급처 확인", 0, []))

    def test_replay_synthetic_comparison(self):
        demo = json.loads((board.ROOT/"evaluation/reference/e59-demo.json").read_bytes())
        rows = demo["revised"]["rows"]
        self.assertEqual(len(rows), len(comparison.CASES))
        for row, case in zip(rows, comparison.CASES):
            with tempfile.TemporaryDirectory() as tmp:
                db = scout.WatchBoard(Path(tmp)/"replay.db")
                _, item, inputs = comparison.fixture(db, case)
                docs = item["docs"]
                brief = plans.context(item, docs, inputs["experience"])
                self.assertEqual(brief, row["input"])
                steps = json.loads(row["response"])["steps"]
                tasks = plans.arrange(item, docs, brief, steps, check.SKIP, check.NOW.date())
                self.assertEqual(tasks, row["display"])
                if row["id"] == "P01":
                    changed = plans.arrange(item, docs, brief, steps, check.SKIP[:1], check.NOW.date())
                    self.assertEqual([t["day"] for t in changed], [t["day"] for t in row["changed_days"]])
                    self.assertEqual([t["action"] for t in changed], [t["action"] for t in tasks])
        self.assertEqual(sum(r["scores"]["experience"] for r in rows[:6]), 5)

    def test_no_save_without_confirmation_and_reuse(self):
        preview = self.preview()
        self.assertEqual(self.resolve(preview, False)["rev"], self.rev)
        with self.assertRaises(board.Bad):
            self.resolve(preview)

    def test_approval_stores_only_output_and_revocation_clears(self):
        saved = self.resolve(self.preview())
        item = board.find(saved, self.item["id"])
        self.assertEqual(item["approval"], "pending")
        self.assertEqual(item["plan"][0]["day"], "2026-12-21")
        self.assertNotIn("부스 장식", json.dumps(saved, ensure_ascii=False))
        changed = self.db.action("demo", "scenario", {"step":"earlier"}, saved["rev"], self.now)
        self.assertNotIn("plan", board.find(changed, item["id"]))
        self.assertTrue(board.find(changed, item["id"])["planReset"])
        self.assertTrue(any("이전 준비 계획을 취소" in json.dumps(v, ensure_ascii=False) for v in changed["logs"]))
        self.data, self.rev = dict(self.data, stamp=board.find(changed, item["id"])["stamp"]), changed["rev"]
        again = self.resolve(self.preview())
        self.assertNotIn("planReset", board.find(again, item["id"]))

    def test_repeat_keeps_the_latest_notice(self):
        s = self.db.action("demo", "scenario", {"step":"earlier"}, self.rev, self.now)
        deadline = board.find(s, self.item["id"])["deadline"]
        s = self.db.action("demo", "scenario", {"step":"repeat"}, s["rev"], self.now)
        self.assertEqual(board.find(s, self.item["id"])["deadline"], deadline)
        self.assertEqual((s["radar"]["alerts"], s["radar"]["scene"]), (0, "earlier"))
        s = self.db.action("demo", "scenario", {"step":"lost"}, s["rev"], self.now)
        s = self.db.action("demo", "scenario", {"step":"repeat"}, s["rev"], self.now)
        self.assertEqual((s["radar"]["alerts"], s["radar"]["scene"]), (0, "lost"))

    def test_late_approval_after_rejection(self):
        preview = self.preview()
        self.db.action("demo", "reject", self.data, self.rev, self.now)
        with self.assertRaises(board.Conflict):
            self.resolve(preview)

    def test_midnight(self):
        preview = self.preview()
        self.now += timedelta(days=1)
        with self.assertRaises(board.Conflict):
            self.resolve(preview)

    def test_cannot_approve_in_another_space_or_replace_plan(self):
        token = self.preview()["token"]
        req = dict(token=token, approve=True, tasks=[{"action": "changed"}])
        with self.assertRaises(board.Bad):
            self.pool.resolve("mine", req, self.rev)
        saved = self.pool.resolve("demo", req, self.rev)
        self.assertEqual(board.find(saved, self.item["id"])["plan"][0]["action"], check.MOCK[0]["action"])
        cleared = self.db.action("demo", "clear_plan", {"id":self.item["id"]}, saved["rev"], self.now)
        self.assertNotIn("plan", board.find(cleared, self.item["id"]))

    def test_schedule_rejection_keeps_approved_work(self):
        saved = self.resolve(self.preview())
        db = self.db
        rejected = db.action("demo", "reject", self.data, saved["rev"], self.now)
        again = db.action("demo", "reopen", self.data, rejected["rev"], self.now)
        for state in (rejected, again):
            self.assertEqual(board.find(state, self.item["id"])["plan"], board.find(saved, self.item["id"])["plan"])

    def test_finished_items(self):
        doc = self.item["docs"][0]
        state = self.db.action("demo", "check", dict(id=self.item["id"], doc=doc), self.rev, self.now)
        self.rev = state["rev"]
        tasks = self.preview([dict(check.MOCK[1], document=1)])["tasks"]
        self.assertEqual([r["doc"] for r in tasks], [self.item["docs"][1]])
        self.assertEqual(tasks[0]["day"], "2026-12-21")

    def test_preconfigured_busy_days_and_settings_invalidation(self):
        db = self.db
        state = db.action("mine", now=self.now)
        settings = dict(enabled=False, sites=["af"], interval=6, busyDays=["2026-12-21"])
        state = db.action("mine", "settings", settings, state["rev"], self.now)
        db.collector = lambda *_: (scout.scenario(self.now, "start"), [])
        state = db.scan(now=self.now)
        a = next(i for i in state["items"] if i["decision"]=="RECOMMEND")
        data = dict(self.data, id=a["id"], stamp=a["stamp"])
        with patch.object(agent,"available",return_value="mock"), patch.object(
                plans.plan_agent,"propose",return_value=(check.MOCK, [])):
            draft = self.pool.preview("mine", data, state["rev"])
        self.assertEqual(draft["tasks"][0]["day"], "2026-12-23")
        saved = self.pool.resolve("mine", dict(token=draft["token"], approve=True), state["rev"])
        settings["busyDays"].append("2026-12-23")
        updated = db.action("mine","settings",settings,saved["rev"],self.now)
        self.assertNotIn("plan", board.find(updated, a["id"]))

    def test_skips_closed_or_inactive(self):
        self.now += timedelta(days=8)
        with self.assertRaises(board.Bad):
            self.preview()

    def test_no_hallucinated_reference(self):
        self.data["experience"] = ""
        with self.assertRaises(board.Bad):
            self.preview()
        self.data["experience"] = "j@example.com"
        with self.assertRaises(board.Bad):
            self.preview()
        self.data["experience"] = check.EXPERIENCE
        with self.assertRaises(board.Bad):
            self.preview(check.MOCK[::-1])

    def test_zero_evidence_and_busy_days(self):
        self.data.update(experience="", days=[(self.now.date()+timedelta(days=i)).isoformat() for i in range(7)])
        tasks = self.preview([dict(t, experience=0, action=t["action"].split("에")[0]+"에 쓸 소재를 확인하세요.")
                              for t in check.MOCK])["tasks"]
        self.assertEqual([(r["day"], r["experience"]) for r in tasks], [("", 0), ("", 0)])

    def test_duplicate_and_cross_document_guard(self):
        tasks = self.preview([dict(t, action="프로젝트 기획서를 작성하세요.") for t in check.MOCK])["tasks"]
        self.assertFalse(any(t["ai"] for t in tasks))
        self.assertNotEqual(tasks[0]["action"], tasks[1]["action"])
        tasks = self.preview([dict(check.MOCK[0], action="프로젝트 기획서를 작성하세요."), check.MOCK[1]])["tasks"]
        self.assertEqual([t["ai"] for t in tasks], [False, True])
