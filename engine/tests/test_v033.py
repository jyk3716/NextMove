import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from evaluations.inspect_v032 import inspect
from nextmove.evidence import parse_notice, checks
from nextmove.local_model import LocalChat, MODEL
from nextmove.policy import InvalidAssessment, assess, fingerprint
from nextmove.runtime import context, materialize, read_fixture
from run_gemini import run, Meter, REPORT
from tests.mock_transport import args
from tests.samples import EVENTS, PROFILE


def raw(i):
    return read_fixture("notices", EVENTS[i]["file"])


def proposal(action="RECOMMEND"):
    return dict(rationale="고정 오답 주입용", proposed_action=action, checklist=[])


def mock_response(data):
    return {"done": True, "model": MODEL, "message": {"content": json.dumps(data)}}


class Evidence(unittest.TestCase):
    def test_compound_kdt_conditions_and_card_unknown(self):
        facts = parse_notice(raw(3))
        self.assertEqual(
            checks(facts, PROFILE),
            {"regular_completed": "충족", "advanced_unused": "충족"},
        )
        self.assertEqual(
            checks(facts, dict(PROFILE, advanced_kdt_used=True))["advanced_unused"],
            "불충족",
        )
        self.assertEqual(
            checks(parse_notice(raw(4)), PROFILE),
            {"card_holder": "미확인", "prior_training_unknown": "미확인"},
        )
        self.assertEqual(
            checks(parse_notice(raw(2)), PROFILE), {"regular_unused": "불충족"}
        )

    def test_old_hallucinated_restriction_is_not_authoritative(self):
        for idx in (0, 3, 5, 10):
            data = args(idx)
            data["requirements"].append("graduated")
            data["topics"] = ["other"]
            with self.assertRaisesRegex(InvalidAssessment, "UNSUPPORTED_REQUIREMENTS"):
                materialize(raw(idx), "", data)
            a = materialize(raw(idx), "", data, local=True)
            self.assertNotIn("graduated", [r["kind"] for r in a["rules"]])
            self.assertEqual(a["topics"], ["ai_agent"])

    def test_unknown_clause_does_not_grant_eligibility(self):
        text = raw(0).replace(
            "현재 대학 재학생.", "현재 대학 재학생이며 전공 별도 제한."
        )
        a = materialize(text, "", proposal(), local=True)
        self.assertEqual(
            assess(PROFILE, EVENTS[0], text, "", None, a)["decision"], "DEFER"
        )
        for extra in (
            "\n지원 자격: 현재 대학 재학생.",
            "\n형태: 일반 해커톤",
            "\n외부 추가 제한",
        ):
            with self.assertRaises(InvalidAssessment):
                parse_notice(text + extra)

    def test_proposal_same_different_eligibility_deadline_and_history(self):
        original, prior, p = context(EVENTS[5], PROFILE, None)
        for source, expected in [
            (original, "UPDATE"),
            (raw(0), "SILENT"),
            (raw(6), "RETRACT"),
        ]:
            a = materialize(source, "", proposal(), local=True)
            result = assess(p, EVENTS[5], source, "", prior, a)
            self.assertEqual(result["decision"], expected)
        for used, expected in [(False, "RECOMMEND"), (True, "SILENT"), (None, "DEFER")]:
            a = materialize(raw(3), "", proposal(), local=True)
            self.assertEqual(
                assess(
                    dict(PROFILE, advanced_kdt_used=used),
                    EVENTS[3],
                    raw(3),
                    "",
                    None,
                    a,
                )["decision"],
                expected,
            )

    def test_subject_change_and_fabricated_task(self):
        data = proposal()
        data["checklist"] = ["외부 결제"]
        text = raw(0).replace("AI Agent를 직접 개발", "자연어 처리 모델을 직접 개발")
        a = materialize(text, "", data, local=True)
        self.assertEqual(a["topics"], ["nlp"])
        self.assertEqual(
            a["checklist"], ["참가 신청서 준비", "프로젝트 아이디어 1쪽 준비"]
        )
        self.assertEqual(a["checklist_source"], "notice")

    def test_legacy_diagnosis_replays_wrong_retraction(self):
        e = EVENTS[5]
        text, prev, p = context(e, PROFILE, None)
        data = materialize(text, "", proposal(), local=True)
        data["rules"].append(dict(kind="graduated", quote=text.splitlines()[2]))
        # Synthetic v0.3.2-shaped record, never sent to a provider.
        row = dict(
            event_id=e["id"],
            event_time=e["at"],
            profile_used=p,
            fingerprint=fingerprint(text),
            previous=prev,
            first_proposal="RECOMMEND",
            decision="RETRACT",
            reason="LOST_ELIGIBILITY",
            assessment=data,
            constraint_conflicts=[["INELIGIBLE", "graduated"]],
            execution_mode="deep_agents_live",
        )
        fake = dict(
            mode="ollama_live",
            version="0.3.2",
            model=MODEL,
            events=[row],
            failed_attempts=[],
        )
        report = inspect(fake)
        first = report["observations"][0]
        self.assertEqual(first["extra_rules"], ["graduated"])
        self.assertEqual(first["actual"], "RETRACT")
        self.assertEqual(first["policy_replay"], "UPDATE")
        self.assertEqual(row["decision"], "RETRACT")
        with self.assertRaises(ValueError):
            inspect(dict(fake, mode="offline_local_test"))

    def test_constant_recommend_is_counted_not_hidden(self):
        with (
            tempfile.TemporaryDirectory() as folder,
            patch(
                "nextmove.local_model.request", return_value=mock_response(proposal())
            ) as api,
        ):
            code = run(Path(folder), LocalChat(digest="test"), Meter(0), test=True)
            r = json.loads((Path(folder) / REPORT).read_text(encoding="utf8"))
            self.assertEqual(code, 1)
            self.assertEqual(r["mode"], "offline_local_test")
            self.assertEqual(r["proposal_distribution"], {"RECOMMEND": 9})
            self.assertEqual((r["model_matches"], r["model_evaluated"]), (3, 9))
            self.assertEqual((r["policy_fixes"], r["policy_regressions"]), (6, 0))
            self.assertEqual(r["flow_passes"], 12)
            self.assertEqual(r["judgment_flow_passes"], 9)
            for c in api.call_args_list:
                question = c.args[1]["messages"][1]["content"]
                self.assertNotIn("expected", question)
                self.assertNotIn("evt-", question)
                self.assertNotIn("RECOMMEND", question)
                self.assertNotIn("decision", question)
                self.assertEqual(
                    set(c.args[1]["format"]["properties"]), set(proposal())
                )
            self.assertIn(
                "불충족", api.call_args_list[-1].args[1]["messages"][1]["content"]
            )

    def test_no_prior_when_first_did_not_recommend(self):
        unknown = raw(0).replace(
            "현재 대학 재학생.", "현재 대학 재학생이며 별도 심사 요건."
        )

        def read(group, name):
            if name == "hackathon-v1.md":
                return unknown
            return read_fixture(group, name)

        with (
            tempfile.TemporaryDirectory() as folder,
            patch("nextmove.runtime.read_fixture", side_effect=read),
            patch(
                "nextmove.local_model.request", return_value=mock_response(proposal())
            ) as api,
        ):
            run(Path(folder), LocalChat(digest="test"), Meter(0), test=True)
            r = json.loads((Path(folder) / REPORT).read_text(encoding="utf8"))
            self.assertEqual(api.call_count, 8)
            self.assertIn("BLOCKED_NO_PRIOR_RECOMMENDATION", r["grading"][1]["issues"])
            self.assertIsNone(r["grading"][1]["proposal_ok"])
