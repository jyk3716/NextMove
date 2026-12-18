import json
from nextmove.runtime import ROOT, read_fixture

PROFILE = json.loads((ROOT / "fixtures/profile.json").read_text())
EVENTS = json.loads((ROOT / "fixtures/events.json").read_text())


def sample(event):
    raw = read_fixture("notices", event["file"])
    heading, kind, qualification, deadline, topic, deliverables = raw.splitlines()
    program, rules, tags, checklist = {
        "hackathon": (
            "non_kdt",
            ["graduated" if "기졸업자" in qualification else "undergraduate"],
            ["ai_agent"],
            ["참가 신청서 작성", "프로젝트 아이디어 1쪽 작성"],
        ),
        "regular": (
            "regular_kdt",
            ["regular_unused"],
            ["backend"],
            ["신청서 작성", "자기소개서 작성"],
        ),
        "advanced": (
            "advanced_kdt",
            ["regular_completed", "advanced_unused"],
            ["ai_agent"],
            ["신청서 작성", "기존 개발 포트폴리오 정리"],
        ),
        "card": (
            "card_other",
            ["card_holder", "prior_training_unknown"],
            ["backend", "web_development"],
            ["운영기관에 참여 자격 문의", "신청서 준비"],
        ),
    }[event["file"].split("-")[0]]
    return {
        "program_type": program,
        "type_quote": kind,
        "deadline": deadline.removeprefix("마감: "),
        "deadline_quote": deadline,
        "rules": [{"kind": k, "quote": qualification} for k in rules],
        "topics": tags,
        "topic_quote": topic,
        "deliverables_quote": deliverables,
        "checklist": checklist,
    }
