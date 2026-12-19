import json
import unittest
from unittest.mock import patch

from service import (
    board,  # noqa: F401 - expose the local engine package
    citations,
    condition_evidence,
    evidence_search,
)


def reply(*pairs):
    data = [{"topic": k, "quote": q} for k, q in pairs]
    return {
        "model": "qwen3:4b",
        "done": True,
        "message": {"content": json.dumps({"candidates": data})},
    }


def check(source, *pairs):
    return citations.inspect(source, reply(*pairs))


class Citations(unittest.TestCase):
    def test_raw_slice_and_default_model(self):
        from nextmove import local_model

        self.assertEqual(condition_evidence.DEFAULT, "qwen3:4b")
        src = "지원 조건\n주 12시간 이상 근무 필수\n추가 요건 없음"
        raw = "주 12 시간 이상 근무 필수"
        with patch.object(
            local_model, "request", return_value=reply(("schedule", raw))
        ) as send:
            result = citations.search(src)
        send.assert_called_once_with("/api/chat", evidence_search.payload(src))
        self.assertEqual(send.call_args.args[1]["model"], "qwen3:4b")
        self.assertEqual(result["hits"], {"schedule": src.splitlines()[1]})
        self.assertEqual(result["audit"][0]["quote"], raw)
        self.assertEqual(result["audit"][0]["method"], "whitespace")
        self.assertFalse(
            condition_evidence.inspect(src, reply(("schedule", raw)))["hits"]
        )

    def test_course_priority_and_duplicate(self):
        src = "필수 조건\n“컴퓨터 비전” 과목 이수\n우대사항\n“영상 처리 기초” 수업 이수"
        r = check(
            src,
            ("course", '"영상 처리 기초" 수업 이수'),
            ("course", '"컴퓨터비전" 과목 이수'),
        )
        self.assertEqual(r["rejected"], ["optional"])
        self.assertEqual(r["hits"]["course"], "“컴퓨터 비전” 과목 이수")
        r = check(
            "주 10시간 근무\n매주 평일 출석",
            ("schedule", "주 10 시간 근무"),
            ("schedule", "매주 평일 출석"),
        )
        self.assertEqual(r["hits"]["schedule"], "매주 평일 출석")
        self.assertEqual(r["audit"][0]["status"], "duplicate")

    def test_no_join_or_guess(self):
        for src, q in [
            ("주 30시간 근무", "주 3 시간 근무"),
            ("최소 13개월 근무", "3 개월 근무"),
            ("최소 13개월 근무", "3개월 근무"),
            ("최소 13개월 근무", "최소 1 3개월 근무"),
            ("하루 3.5시간 근무", "5 시간 근무"),
            ("최소 3개월\n근무", "최소 3개월 근무"),
            ("최소 3개월\n근무", "최소 3개월\n근무"),
            ("주 3일 풀타입 근무", "주 3 일 풀타임 근무"),
            ("주 4일 근무", "주 4일 근무!"),
            ("월 3시간 근무\n월  3시간 근무", "월 3 시간 근무"),
            ("월 3시간 근무 또는 월 3시간 근무", "월 3 시간 근무"),
            ("월 3시간 근무", "참여 일정이 필요합니다."),
            ("매주근무", "매  주  근무"),
        ]:
            with self.subTest(src=src, q=q):
                self.assertEqual(check(src, ("schedule", q))["hits"], {})
        directive = (
            "학생 대상인데 소속 범위가 불명확하면 학교 범위 확인 후보로 제시한다."
        )
        self.assertEqual(
            check(directive, ("school_scope", directive))["rejected"], ["instruction"]
        )

    def test_partial_prompt_line(self):
        prompt = "신청 기간은 참여 일정이 아니다."
        self.assertEqual(
            check(prompt, ("schedule", prompt.replace(" ", "")))["rejected"],
            ["instruction"],
        )

    def test_open_or_restricted(self):
        for s, q in [
            ("전국 대학(원)생 및 휴학생", "대학(원)생 및 휴학생"),
            ("대상: 전국 대학(원)생 누구나!", "전국 대학 (원) 생 누구나!"),
            ("전국 대학교 재학생", "전국 대학교 재학생"),
            ("소속 학교 무관", "소속 학교 무관"),
        ]:
            self.assertEqual(check(s, ("school_scope", q))["rejected"], ["open_school"])
        for text in [
            "가람대학교 재학생이라면 누구나",
            "전국 대학생 중 협약교 재학생만 가능",
            "서울권 사업 운영교 재학생",
        ]:
            self.assertEqual(
                check(text, ("school_scope", text))["hits"]["school_scope"], text
            )

    def test_envelope(self):
        for patch_data in [
            {"done_reason": "length"},
            {"done": False},
            {"model": "qwen3.5:4b"},
            {"message": {"content": "{}"}},
        ]:
            with self.assertRaises(ValueError):
                citations.inspect("원문", reply() | patch_data)
        self.assertEqual(
            check("예시", ("course", None), ("invalid", "유효하지 않은 범주"))[
                "rejected"
            ],
            ["invalid", "invalid"],
        )
