import json
import unittest
from unittest.mock import patch

from scripts.checks import auto_review as flow
from service import board, scout
from service.evaluation import signature


class ReviewFlow(unittest.TestCase):
    def test_recorded_demo(self):
        data = json.loads((board.ROOT/"evaluation/reference/e43-demo.json").read_bytes())
        self.assertTrue(data["complete"] and data["synthetic"])
        flow.validate(data)
        for arm in ("agent", "control"):
            run = data[arm]
            self.assertEqual([v["alerts"] for v in run["scans"]], [1, 0, 1])
            self.assertEqual([v["approval"] for v in run["history"]], ["approved", "rejected"])
            self.assertTrue(run["stale_approval_refused"])
            self.assertEqual(run["after_profile"], "RETRACT")

    def test_graph_and_rejected_action(self):
        report = dict(requests=[], control=flow.exercise(False, []))

        def reply(endpoint, body):
            self.assertEqual(endpoint, "/api/chat")
            question = json.loads(body["messages"][-1]["content"])
            report["requests"].append(dict(input_sha256=signature(question)))
            # Deliberately wrong on the second event.
            proposal = dict(proposed_action="RECOMMEND", rationale="미확인 0개",
                            checklist=["지원서 작성", "프로젝트 기획서 검토"])
            return dict(done=True, model=flow.MODEL, message=dict(content=json.dumps(proposal)))

        with patch.object(scout.agent, "available", return_value="mock"), patch(
                "nextmove.local_model.request", side_effect=reply):
            report["agent"] = flow.exercise(True, report["requests"])
        flow.validate(report)
        first, last = report["agent"]["history"]
        self.assertEqual(first["assessment"]["source"], "model_draft")
        self.assertTrue(last["assessment"]["blocked"])
        self.assertEqual(last["assessment"]["final"], "UPDATE")
        self.assertEqual(last["approval"], "rejected")

    def test_rejection_or_opt_out_during_inference(self):
        import tempfile
        from pathlib import Path
        for operation in ("reject", "hide", "disable", "stop"):
            with self.subTest(operation=operation), tempfile.TemporaryDirectory() as tmp:
                db = scout.WatchBoard(Path(tmp)/"test.db", lambda *_: (scout.scenario(flow.NOW, "start"), []))

                def act(op, **kw):
                    return db.action("mine", op, kw, db.action("mine", now=flow.NOW)["rev"], flow.NOW)

                def review(item, profile, digest):
                    if operation == "reject":
                        act("reject", id=item["id"], stamp=item["stamp"])
                    elif operation == "hide":
                        act("feedback", key=scout.identity(item["url"]), value="hide")
                    else:
                        act("settings", sites=["af"], enabled=operation != "stop",
                            autoReview=operation != "disable", interval=1)
                    return dict(tasks=["지원서 검토"], action="RECOMMEND")

                act("settings", enabled=True, autoReview=True, sites=["af"], interval=1)
                with patch.object(board, "clock", return_value=flow.NOW), patch.object(
                        scout.agent, "available", return_value="mock"), patch.object(
                        scout.context_review, "review", side_effect=review) as model:
                    result = db.scan(flow.NOW, scheduled=True)
                    model.assert_called_once()
                self.assertIsNone(result["items"][0]["ai"])
                if operation == "reject":
                    self.assertEqual(result["items"][0]["approval"], "rejected")
                if operation == "hide":
                    self.assertIn("hide", result["radar"]["feedback"].values())
