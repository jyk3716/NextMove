from google.genai import types as g
from tests.samples import EVENTS, sample


def response(parts, reason="STOP"):
    return g.GenerateContentResponse(
        candidates=[
            g.Candidate(
                content=g.Content(role="model", parts=parts), finish_reason=reason
            )
        ],
        usage_metadata=g.GenerateContentResponseUsageMetadata(
            prompt_token_count=12, candidates_token_count=8, total_token_count=20
        ),
    )


def args(index):
    a = sample(EVENTS[index])
    label = [
        "RECOMMEND",
        "SILENT",
        "SILENT",
        "RECOMMEND",
        "DEFER",
        "UPDATE",
        "RETRACT",
        "SILENT",
        None,
        None,
        "RECOMMEND",
        None,
    ][index]
    return dict(
        program_type=a["program_type"],
        requirements=[r["kind"] for r in a["rules"]],
        topics=a["topics"],
        deadline=a["deadline"],
        checklist=a["checklist"],
        proposed_action=label,
        rationale="모의 테스트용 근거",
    )


def reply(name, data):
    return response([g.Part.from_function_call(name=name, args=data)])


def responses(indices):
    for i in indices:
        if EVENTS[i]["type"] == "approval":
            continue
        yield reply("read_context", {})
        yield reply("submit_assessment", args(i))
