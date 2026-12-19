import json
import unittest

from service import condition_evidence as evidence


def check(source, *pairs, **patch):
    rows = [{"topic": k, "quote": q} for k, q in pairs]
    reply = {
        "model": evidence.DEFAULT,
        "done": True,
        "message": {"content": json.dumps({"candidates": rows})},
    }
    return evidence.inspect(source, {**reply, **patch})


class Evidence(unittest.TestCase):
    def test_title_context_and_boundary(self):
        course = "알고리즘 설계"
        src = f"지원 조건\n“{course}” 강의 이수\n우대사항\n“자료구조 기초” 수업 이수"
        result = check(
            src, ("course", "자료구조 기초"), ("course", course), ("course", course)
        )
        self.assertEqual(result["hits"], {"course": course})
        self.assertEqual(result["rejected"], ["optional", "duplicate"])
        for other in [
            src + "\n" + course,
            f"{course} 안내\n다른 강의 이수",
            f"“{course}” 강의 소개",
        ]:
            self.assertFalse(check(other, ("course", course))["hits"])

    def test_schedule_is_not_a_target(self):
        for q in [
            "참가대상: 한빛대 학생",
            "접수 기간은 5일입니다",
            "참여 신청 안내",
            "신청 마감 시간",
        ]:
            self.assertFalse(check(q, ("schedule", q))["hits"])
        for q in [
            "기간(약 4개월) 동안 Full-Time 근무가 가능한 분",
            "매주 8시간 상주",
            "최소 5주 이상 참여",
            "월 10시간 근무 (추가 근무 우대)",
        ]:
            self.assertEqual(check(q, ("schedule", q))["hits"]["schedule"], q)
        src = "기간(약 4개월) 동안 Full-Time 근무가 가능한 분. 이수자 우대"
        q = src.split(".")[0]
        self.assertEqual(check(src, ("schedule", q))["hits"]["schedule"], q)
        q = "추가 근무 우대"
        self.assertFalse(check("월 10시간 근무 (" + q + ")", ("schedule", q))["hits"])

    def test_verbatim_and_structure(self):
        q = "과목 이수 경험"
        self.assertEqual(
            check(q, ("experience", q), ("course", "과목 이수: 경험"), ("invalid", q))[
                "rejected"
            ],
            ["unrelated", "not_in_source", "invalid"],
        )
        for change in [
            {"done": False},
            {"done_reason": "length"},
            {"model": "qwen3.5:4b"},
            {"message": {"content": "{}"}},
        ]:
            with self.assertRaises(ValueError):
                check(q, ("course", q), **change)
