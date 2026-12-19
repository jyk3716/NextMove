"""Web review. Deep Agents must retrieve the scoped snapshot before proposing."""

import json
from typing import Literal
from uuid import uuid4

from service import agent, review_guard
from service.board import clock, ensure
from service.evaluation import signature
from nextmove.feedback import checklist_for


def review(item, profile, digest, *, instant=None):
    from deepagents import create_deep_agent
    from langchain.agents.middleware import wrap_model_call
    from langchain_core.messages import AIMessage, HumanMessage, ToolMessage
    from langchain_core.tools import tool
    from nextmove.local_model import LocalChat

    now = instant or clock()
    read_id = uuid4().hex
    evidence = {}
    proposal = {}
    trace = []
    inferred = False

    @tool
    def read_context() -> str:
        """Read this event's notice, confirmed fields and prior state only."""
        ensure(not evidence, "이미 조회한 공고입니다.")
        evidence.update(agent.review_input(item, profile, now))
        source = item["source"]
        evidence["원문 발췌"] = source[:600]
        evidence["원문 일부 생략"] = len(source) > 600
        return json.dumps(evidence, ensure_ascii=False)

    @tool(return_direct=True)
    def submit_assessment(
        rationale: str,
        proposed_action: Literal["SILENT", "RECOMMEND", "DEFER", "RETRACT", "UPDATE"],
        checklist: list[str],
    ) -> str:
        """Propose one action and preparation draft without scheduling anything."""
        ensure(inferred and not proposal, "조회 후 한 번만 제안할 수 있어요.")
        tasks, source = checklist_for(", ".join(item["docs"]), checklist)
        if len(tasks) != len(item["docs"]) or not all(
            t == doc or t.startswith(doc + " ") for doc, t in zip(item["docs"], tasks)
        ):
            tasks, source = [d + " 준비" for d in item["docs"]], "notice"
        proposal.update(
            action=proposed_action, rationale=rationale[:500], model="qwen3:4b",
            digest=digest, at=clock().isoformat(), tasks=tasks, source=source,
        )
        return "recorded"

    @wrap_model_call
    def sequence(request, handler):
        nonlocal inferred
        # Mandatory graph step. No LLM request and no model-selected file or ID.
        if not evidence:
            return AIMessage(content="", tool_calls=[
                {"name": "read_context", "args": {}, "id": read_id}
            ])
        result = request.messages[-1]
        ensure(
            not inferred and isinstance(result, ToolMessage)
            and result.tool_call_id == read_id and result.name == "read_context"
            and result.status == "success" and json.loads(result.content) == evidence,
            "조회 결과를 검증할 수 없어요.",
        )
        inferred = True
        # LocalChat reads the last human message. Forward only the verified tool output.
        return handler(request.override(
            messages=[HumanMessage(content=result.content)],
            tools=[submit_assessment], tool_choice="any",
        ))

    graph = create_deep_agent(
        model=LocalChat(digest=digest), system_prompt=agent.LOCAL_PROMPT,
        tools=[read_context, submit_assessment], middleware=[sequence],
    )
    state = graph.invoke(
        {"messages": [{"role": "user", "content": "현재 공고의 지원 준비를 검토하세요."}]},
        config={"recursion_limit": 10},
    )
    for message in state["messages"]:
        if isinstance(message, ToolMessage) and message.status == "success":
            trace.append({"tool": message.name, "id": message.tool_call_id})
    ensure(
        proposal and [t["tool"] for t in trace] == ["read_context", "submit_assessment"]
        and trace[0]["id"] == read_id,
        "검토 도구 실행이 완료되지 않았어요.",
    )
    result = review_guard.for_service(item, profile, proposal)
    result["trace"] = {
        "event": item["event"]["id"], "steps": trace, "context_sha256": signature(evidence),
        "previous": evidence["이력"], "source_chars": len(evidence["원문 발췌"]),
    }
    return result
