"""Select a current opportunity, plan locally, interrupt for approval, then commit once."""
from datetime import datetime, timedelta
from threading import Lock
from time import monotonic
from typing import TypedDict
import re
import secrets

from service import agent, board, plan_agent, readiness

CONTACT = re.compile(r"@|(?:01[016789]|02|0[3-6]\d)[ -]?\d{3,4}[ -]?\d{4}|\d{6}-?\d{7}|https?://", re.I)


def planning_item(snapshot, uid, now):
    """Resolve the current server-side task list without creating an application or calendar."""
    if not isinstance(uid, str) or not uid.startswith("found-"):
        item = board.find(snapshot, uid)
        if readiness.TRACK in item["docs"]:
            for card in snapshot.get("radar", {}).get("cards", {}).values():
                if card.get("item") == uid and card.get("prepTrack") and not card.get("manual"):
                    return dict(item, docs=readiness.visible_docs(item["docs"], card["prepTrack"]))
        return item
    from service import briefing, domains
    radar = snapshot.get("radar", {})
    card = radar.get("cards", {}).get(uid[6:])
    board.ensure(card and card["site"] in radar["sites"] and radar["feedback"].get(card["key"]) != "hide"
                 and not domains.administrative(card["title"], card["fields"]["source"]), "공고를 다시 선택하세요.")
    b = briefing.describe(card, snapshot["profile"], now)
    board.ensure(b["ready"], "추천 조건이나 마감이 바뀌었어요. 공고를 다시 확인하세요.")
    labels = [t["label"] for t in b["tasks"]]
    return dict(id=uid, stamp=b["token"], preparationOnly=True, title=card["title"],
                source=card["fields"]["source"], docs=labels, done=[labels[i] for i in b["done"]],
                lastDay=b["closingDay"] or b["deadline"][:10])


def eligible(item, now):
    if not item.get("preparationOnly"):
        board.ensure(item["decision"] in board.ACTIVE and item["artifact"] and not item["applied"]
                     and not board.expired(item, now),
                     "현재 추천 중인 공고에서만 준비 계획을 만들 수 있어요.")
    docs = [d for d in item["docs"] if d not in item["done"]]
    board.ensure(docs, "모든 준비를 마쳤어요.")
    return docs


def context(item, docs, text):
    lines = [board.txt(s, 180, True) for s in board.txt(text, 1100, multi=True).splitlines() if s.strip()]
    board.ensure(len(lines) <= 6 and not any(CONTACT.search(s) for s in lines),
                 "연락처와 링크를 지우고 경험을 최대 여섯 줄로 적어 주세요.")
    return {"공고": item["title"], "원문 일부": item["source"][:450],
            "제출물": [{"document": i, "name": d} for i, d in enumerate(docs[:3], 1)],
            "경험": [{"experience": i, "text": s} for i, s in enumerate(lines, 1)]}


def guidance(doc):
    if guide := readiness.guide(doc):
        return guide
    if "증명서" in doc:
        return f"{doc} 발급처와 제출용 유효기간을 확인하세요."
    if "기획" in doc or "계획" in doc:
        return "해결할 문제를 한 줄로 정의하고, 구현할 기능과 효과를 비교할 방법을 적어 보세요."
    if "지원서" in doc or "소개서" in doc:
        return "직접 해결한 문제와 맡은 역할을 한 문단으로 쓰고 지원 동기와 연결해 보세요."
    if "포트폴리오" in doc or "GitHub" in doc:
        return "직접 기여한 부분을 보여 주는 자료를 고르고 열람 권한을 확인하세요."
    return "원문에서 제출 형식과 발급 방법을 확인하세요."


def supported(doc, action, index, experiences):
    """Reject ungrounded personal details. Token overlap is not semantic verification."""
    if not action.startswith(doc) or re.search(r"\b(?:experience|document|action|steps)\b|경험\s*번호", action, re.I):
        return False
    evidence = experiences[index-1]["text"] if index else ""
    body = action[len(doc):].casefold()
    if set(re.findall(r"\d+(?:[.]\d+)?%?", body)) - set(re.findall(r"\d+(?:[.]\d+)?%?", evidence)):
        return False
    if readiness.guide(doc):
        if not index or not re.search(r"문의|요청|담당|섭외|모집|구현|검증|실행|테스트|점검|비교|설계|정리", body):
            return False
    if "증명서" in doc:
        return not index and bool(re.search(r"발급|유효기간|유효 기간", action))
    if not index:
        return bool(re.search(r"확인|찾아|떠올|어떤|질문|[?]", action))
    # Strip particles and ignore generic writing instructions.
    for word in re.findall(r"[가-힣a-z0-9+#]+", evidence.casefold()):
        stem = re.sub(r"(?:했습니다|했다|에서|으로|이나|을|를|로|에|의|와|과|이|가|은|는)$", "", word)
        if len(stem) >= 2 and stem not in {"경험", "본인", "역할", "담당", "구현", "수행", "개발", "프로젝트"} and stem in body:
            return True
    return False


def writing_action(doc, action, experience):
    """Turn a verbatim experience into a writing prompt without adding achievements."""
    body = re.sub(r"^[\s:：]+", "", action[len(doc):]).strip()
    quote = experience.rstrip(".。")
    if body.rstrip(".。") == quote:
        return f"{doc}에 ‘{quote}’ 경험을 쓰세요. 해결하려던 문제와 직접 맡은 역할을 구분해 보세요."
    if body.startswith(quote + "를 응용해"):
        rest = body[len(quote + "를 응용해"):].lstrip(" ,")
        return f"{doc}에 ‘{quote}’ 경험을 활용하세요. {rest}"
    return action


def arrange(item, docs, brief, steps, busy, today):
    """One task per day from today, never promise the deadline day or a busy date."""
    board.ensure([s["document"] for s in steps] == list(range(1, len(brief["제출물"]) + 1)),
                 "제출물 번호가 맞지 않아 기존 목록을 유지했어요.")
    limit = deadline_day(item)
    day = today
    result = []
    actions = [re.sub(r"\s+", "", board.txt(t["action"], 160, True)) for t in steps]
    for i, doc in enumerate(docs):
        while day < limit and day.isoformat() in busy:
            day += timedelta(days=1)
        step = steps[i] if i < len(steps) else None
        index = step["experience"] if step else 0
        board.ensure(type(index) is int and 0 <= index <= len(brief["경험"]),
                     "입력하지 않은 경험이 포함되어 초안을 버렸어요.")
        action = step["action"].strip() if step else guidance(doc)
        board.ensure(not CONTACT.search(action), "연락처 또는 링크가 포함된 제안을 버렸어요.")
        use = bool(step) and supported(doc, action, index, brief["경험"]) and actions.count(actions[i]) == 1 and not any(
            d not in doc and re.sub(r"\s+", "", d) in actions[i] for d in docs)
        label = writing_action(doc, action, brief["경험"][index-1]["text"]) if use and index else action
        result.append(dict(doc=doc, day=day.isoformat() if day < limit else "",
                           experience=index if use else 0, action=(label if len(label) <= 160 else action)
                           if use else guidance(doc), ai=use))
        if day < limit:
            day += timedelta(days=1)
    return result


def deadline_day(item):
    if item.get("preparationOnly"):
        return datetime.fromisoformat(item["lastDay"]).date()
    return datetime.strptime(item["end"], board.FORMAT).date()


class Flow(TypedDict, total=False):
    uid: str
    stamp: str
    rev: int
    day: str
    docs: list
    tasks: list
    trace: list
    approved: bool
    saved: bool


def workflow(db, space, inputs, now):
    from langgraph.graph import StateGraph, START, END
    from langgraph.checkpoint.memory import InMemorySaver
    from langgraph.types import interrupt

    def current(state):
        snapshot = db.action(space, now=now())
        item = planning_item(snapshot, state["uid"], now())
        if (snapshot["rev"] != state["rev"] or item["stamp"] != state["stamp"]
                or snapshot["now"][:10] != state["day"]):
            raise board.Conflict("공고나 일정이 바뀌었어요. 새로 계획해 주세요.")
        return snapshot, item

    def select(state):
        _, item = current(state)
        return {"uid": item["id"]}

    def qualify(state):
        _, item = current(state)
        return {"docs": eligible(item, now())}

    def draft(state):
        snapshot, item = current(state)
        docs = state["docs"]
        brief = context(item, docs, inputs.pop("experience", ""))
        extra = inputs.pop("days", [])
        board.ensure(isinstance(extra, list) and len(extra) <= 366, "제외할 날짜를 확인하세요.")
        busy = set(snapshot.get("radar", {}).get("busyDays", []))
        busy.update(datetime.strptime(d, "%Y-%m-%d").date().isoformat() for d in extra)
        if any(readiness.guide(d) for d in docs):
            last = deadline_day(item)
            today = datetime.fromisoformat(state["day"]).date()
            brief["준비 가능 일수"] = max(0, (last - today).days - sum(
                state["day"] <= d < last.isoformat() for d in busy))
            brief["준비 과제"] = [dict(name=d, guidance=readiness.guide(d))
                                for d in docs[:3] if readiness.guide(d)]
        board.ensure(agent.busy.acquire(False), "다른 분석이 진행 중이에요.")
        try:
            digest = agent.available()
            board.ensure(digest, "로컬 Qwen3 4B 연결을 확인하세요. 기존 목록은 그대로예요.")
            steps, trace = plan_agent.propose(brief, digest)
        except board.Bad:
            raise
        except Exception as exc:
            raise board.Bad("모델 제안을 확인할 수 없어 기존 목록을 유지했어요.") from exc
        finally:
            agent.busy.release()
        current(state)
        return {"tasks": arrange(item, docs, brief, steps, busy, now().date()), "trace": trace}

    def confirm(state):
        return {"approved": interrupt({"tasks": state["tasks"], "trace": state["trace"]}) is True}

    def save(state):
        current(state)
        db.action(space, "accept_plan", dict(id=state["uid"], stamp=state["stamp"],
                  day=state["day"], tasks=state["tasks"]), state["rev"], now())
        return {"saved": True}

    g = StateGraph(Flow)
    for name, fn in [("select_notice", select), ("check_eligibility", qualify),
                     ("draft_and_schedule", draft), ("confirm", confirm), ("apply_plan", save)]:
        g.add_node(name, fn)
    g.add_edge(START, "select_notice")
    g.add_edge("select_notice", "check_eligibility")
    g.add_edge("check_eligibility", "draft_and_schedule")
    g.add_edge("draft_and_schedule", "confirm")
    g.add_conditional_edges("confirm", lambda s: "apply_plan" if s["approved"] else END)
    g.add_edge("apply_plan", END)
    return g.compile(checkpointer=InMemorySaver())


class Plans:
    """Server-local one-use checkpoints. Never deserialize a client-supplied plan."""
    def __init__(self, db, now=board.clock):
        self.db, self.now = db, now
        self.lock = Lock()
        self.pending = {}

    def preview(self, space, data, rev):
        board.ensure(space in ("demo", "mine"), "공간을 확인하세요.")
        try:
            graph = workflow(self.db, space, {k: data[k] for k in ("experience", "days") if k in data}, self.now)
        except ImportError as exc:
            raise board.Bad("맞춤 계획은 START_NEXTMOVE.cmd에서 이용할 수 있어요.") from exc
        key = secrets.token_urlsafe(24)
        cfg = {"configurable": {"thread_id": key}}
        state = graph.invoke(dict(uid=data["id"], stamp=data["stamp"], rev=rev,
                                  day=self.now().date().isoformat()), cfg)
        with self.lock:
            self.pending = {k: v for k, v in self.pending.items() if v[0] > monotonic()}
            if len(self.pending) >= 8:
                self.pending.pop(next(iter(self.pending)))
            self.pending[key] = (monotonic() + 600, space, rev, graph, cfg)
        return dict(token=key, **state["__interrupt__"][0].value)

    def resolve(self, space, data, rev):
        board.ensure(type(data.get("approve")) is bool, "적용 여부를 확인하세요.")
        with self.lock:
            key = data["token"]
            entry = self.pending.get(key)
            board.ensure(entry and entry[0] > monotonic() and entry[1:3] == (space, rev),
                         "계획이 만료됐어요. 다시 만들어 주세요.")
            _, _, _, graph, cfg = self.pending.pop(key)
        from langgraph.types import Command
        graph.invoke(Command(resume=data["approve"]), cfg)
        return self.db.action(space, now=self.now())
