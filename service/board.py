"""NextMove local service. SQLite transactions protect versioned decisions and approvals."""

from service import clarify, eligibility
from service.extraction import conflicts
import copy
import json
import os
import sqlite3
import sys
import uuid
import re
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import urlsplit
from contextlib import closing

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "engine"))
for key in (
    "LANGSMITH_TRACING",
    "LANGSMITH_TRACING_V2",
    "LANGCHAIN_TRACING",
    "LANGCHAIN_TRACING_V2",
):
    os.environ[key] = "false"
from nextmove.policy import assess, KST, TOPICS, RULES, fingerprint
from nextmove.feedback import verified_message
from nextmove.evidence import checks

COURSES = {
    "non_kdt": "일반 공고",
    "advanced_kdt": "KDT 심화",
    "regular_kdt": "일반 KDT",
    "card_other": "내일배움카드 교육",
}
LABELS = {
    "undergraduate": "재학생",
    "graduated": "기졸업자",
    "regular_completed": "일반 KDT 수료",
    "regular_unused": "일반 KDT 미수강",
    "advanced_unused": "심화 KDT 미수강",
    "card_holder": "내일배움카드 보유",
    "prior_training_unknown": "기수강자 참여 가능 여부 미확인",
    "other_unknown": "추가 자격 확인 필요",
    "no_training_restriction": "별도 수강 제한 없음",
}
ACTIONS = {
    "RECOMMEND": "추천",
    "DEFER": "확인 필요",
    "SILENT": "알림 제외",
    "RETRACT": "추천 철회",
    "UPDATE": "변경 안내",
}
ACTIVE = ("RECOMMEND", "UPDATE")
BOOLS = ("advanced_kdt_used", "card_holder")
EDUCATION = {"student", "leave", "graduate", "other", "unknown"}
TRAINING = {"completed", "started", "unused", "unknown"}
FORMAT = "%Y-%m-%d %H:%M KST"


class Bad(ValueError):
    pass


class Conflict(Bad):
    pass


def ensure(ok, message):
    if not ok:
        raise Bad(message)


def clock():
    return datetime.now(KST).replace(microsecond=0)


def token():
    return uuid.uuid4().hex


def txt(v, n=120, required=False, multi=False):
    ensure(isinstance(v, str), "문자 입력을 확인하세요.")
    v = v.strip()
    ensure(
        len(v) <= n
        and (v or not required)
        and not re.search(r"[\x00-\x08\x0b\x0c\x0e-\x1f]", v)
        and (multi or not re.search(r"[\r\n\u2028\u2029\x85]", v)),
        "입력 길이와 줄바꿈을 확인하세요.",
    )
    return v


def selection(values, allowed):
    ensure(
        isinstance(values, list)
        and values
        and all(isinstance(v, str) and v in allowed for v in values),
        "관심 분야와 지원 조건을 하나 이상 선택하세요.",
    )
    return sorted(set(values))


def profile(data):
    p = {"name": txt(data["name"], 24, True), "goals": selection(data["goals"], TOPICS)}
    ensure(
        data["education"] in EDUCATION and data["training"] in TRAINING,
        "학적과 수강 이력을 확인하세요.",
    )
    p.update(eligibility.normalize(data, eligibility.PROFILE, txt, ensure))
    p.update(education=data["education"], training=data["training"])
    if p["education"] == "graduate":
        p["expected_graduation"] = ""
    for k in BOOLS:
        v = data[k]
        ensure(type(v) is bool or v is None, "프로필 값을 확인하세요.")
        p[k] = v
    pref = data["preferences"]["advanced_kdt"]
    ensure(pref in ("exclude", "include_if_eligible"), "심화 선호를 선택하세요.")
    p["preferences"] = {"advanced_kdt": pref}
    return p


def policy_profile(p, rules):
    # The original engine uses a binary field per pair of mutually exclusive rules.
    # Project each question separately so a leave of absence never means graduation.
    school, course = p["education"], p["training"]
    student = (
        None
        if school == "unknown"
        else (school != "graduate" if "graduated" in rules else school == "student")
    )
    completed = (
        None
        if course == "unknown"
        else (
            course != "unused" if "regular_unused" in rules else course == "completed"
        )
    )
    return dict(p, undergraduate=student, regular_kdt_completed=completed)


def validate(d):
    a = {
        k: txt(d.get(k, ""), n, k in ("title", "org"), k == "source")
        for k, n in [("title", 100), ("org", 72), ("url", 1500), ("source", 20000)]
    }
    a.update(eligibility.normalize(d, eligibility.OFFER, txt, ensure))
    if a["url"]:
        u = urlsplit(a["url"])
        ensure(
            u.scheme in ("https", "http")
            and u.hostname
            and not u.username
            and not u.password
            and not re.search(r"[\s\\]", a["url"]),
            "원문 주소는 http 또는 https로 입력하세요.",
        )
    a["kind"] = selection([d["kind"]], COURSES)[0]
    a["topics"] = selection(d["topics"], TOPICS)
    rules = d["rules"]
    if a["study_options"]:
        ensure(
            isinstance(rules, list)
            and not any(k in rules for k in ("undergraduate", "graduated")),
            "학적은 허용 학적에서 한 번만 선택하세요.",
        )
        if not rules and a["kind"] == "non_kdt":
            rules = ["no_training_restriction"]
    a["rules"] = selection(rules, RULES)
    ensure(
        not conflicts(a["rules"]),
        "서로 모순되는 자격 조건을 해제하세요.",
    )
    ensure(
        isinstance(d["docs"], list) and 1 <= len(d["docs"]) <= 12,
        "제출물 또는 준비할 일을 1~12개 입력하세요.",
    )
    a["docs"] = list(dict.fromkeys(txt(v, 90, True) for v in d["docs"]))
    try:
        end = datetime.strptime(d["deadline"], "%Y-%m-%dT%H:%M")
        ensure(2000 <= end.year <= 2100, "마감 연도를 확인하세요.")
    except (TypeError, ValueError) as exc:
        raise Bad("한국 시간 기준 마감일과 시각을 입력하세요.") from exc
    a["deadline"] = end.strftime("%Y-%m-%dT%H:%M")
    return a


def build(a):
    end = datetime.strptime(a["deadline"], "%Y-%m-%dT%H:%M").strftime(FORMAT)
    quotes = [
        "형태: " + COURSES[a["kind"]],
        "지원 자격: "
        + ", ".join([LABELS[k] for k in a["rules"]] + eligibility.describe(a)),
        "마감: " + end,
        "활동 내용: " + ", ".join(a["topics"]),
        "제출물: " + ", ".join(a["docs"]),
    ]
    for key, state in clarify.statuses(a).items():
        label = "추가 자격" if key == "other_unknown" else "기수강자 재참여"
        quotes[1] = quotes[1].replace(LABELS[key], label + " " + state)
    raw = "\n".join(["# " + a["title"], "기관: " + a["org"], *quotes])
    facts = dict(
        program_type=a["kind"],
        requirements=a["rules"],
        topics=a["topics"],
        deadline=end,
        deliverables=", ".join(a["docs"]),
    )
    assessment = dict(
        program_type=a["kind"],
        topics=a["topics"],
        deadline=end,
        type_quote=quotes[0],
        rules=[dict(kind=k, quote=quotes[1]) for k in a["rules"]],
        deadline_quote=quotes[2],
        topic_quote=quotes[3],
        deliverables_quote=quotes[4],
        checklist=[x + " 준비" for x in a["docs"]],
    )
    return raw, facts, assessment


def log(s, a, what, now):
    s["logs"].insert(
        0,
        dict(
            time=now.isoformat(),
            title=a.get("title", "개인 설정"),
            item=a.get("id"),
            text=what,
        ),
    )
    s["logs"] = s["logs"][:400]


def evaluate(s, a, now, old=None):
    p = policy_profile(s["profile"], a["rules"])
    raw, facts, assessment = build(a)
    prior = None
    if old:
        prior = dict(
            fingerprint=old["fp"],
            profile_version=old["profileVersion"],
            decision=old["decision"],
            reason=old["reason"],
            deadline=old["end"],
            preference=old["preference"],
        )
    event = dict(
        id=token(), notice_id=a["id"], applied=a["applied"], at=now.isoformat()
    )
    extra = eligibility.compare(p, a)
    extra.update(clarify.statuses(a))
    r = assess(p, event, raw, "", prior, assessment, additional_checks=extra)
    if old and old["approval"] == "approved":
        log(
            s,
            a,
            "공고 또는 상태 변경으로 기존 앱 일정을 취소했어요. 내보낸 일정은 직접 수정하세요.",
            now,
        )
    if old and old["approval"] == "pending":
        log(s, a, "이전 승인 요청 무효화", now)
    c = checks(facts, p)
    c.update(extra)
    for state, kind in r["constraint_conflicts"]:
        if state == "UNKNOWN" and kind not in c:
            c[kind] = "미확인"
    r["condition_checks"] = c
    message = verified_message(r)
    if r["reason"] in ("ELIGIBILITY_CONFLICT", "LOST_ELIGIBILITY"):
        for key, label in (
            ("other_unknown", "추가 지원 조건"),
            ("prior_training_unknown", "기수강자 재참여 조건"),
        ):
            if c.get(key) == "불충족":
                message += " " + label + "을 충족하지 않아요."
    if p["training"] == "started":
        message = message.replace(
            "이미 수료한 이력이 있어요.", "수료하지 않았어도 수강 이력이 있어요."
        )
    if p["education"] in ("other", "leave"):
        message = message.replace(
            "현재 재학생이에요.", "기졸업자 조건을 충족하지 않아요."
        )
    if r["reason"] == "PREFERENCE_CHANGED" and a["kind"] != "advanced_kdt":
        message = "변경한 선호와 지원 요건이 일치해요."
    active = r["decision"] in ACTIVE
    a.update(
        fp=r["fingerprint"],
        profileVersion=p["version"],
        preference=p["preferences"]["advanced_kdt"],
        event=event,
        previous=prior,
        stamp=token(),
        end=facts["deadline"],
        decision=r["decision"],
        reason=r["reason"],
        message=message,
        checks=c,
        artifact=r["artifact"],
        ai=None,
        approval="pending" if active else "none",
        updated=now.isoformat(),
    )
    a["done"] = [v for v in a.get("done", []) if v in a["docs"]]
    log(s, a, ACTIONS[a["decision"]] + " · " + message, now)


def starter(space, now):
    demo = space == "demo"
    p = dict(
        name="윤정",
        goals=["ai_agent", "backend", "nlp", "web_development"],
        preferences={"advanced_kdt": "include_if_eligible"},
        version=1,
        education="student",
        training="completed",
        advanced_kdt_used=False,
        card_holder=None,
    )
    s = dict(profile=p, items=[], logs=[], rev=0)
    if not demo:
        return s
    cases = [
        (
            "AI 에이전트 빌더 해커톤",
            "빌더스 랩",
            3,
            "non_kdt",
            ["ai_agent", "nlp"],
            ["undergraduate"],
            ["참가 신청서", "프로젝트 기획서 1쪽", "GitHub 저장소 링크"],
        ),
        (
            "백엔드 엔지니어 부트캠프",
            "코드그로브",
            5,
            "card_other",
            ["backend"],
            ["card_holder", "prior_training_unknown"],
            ["신청서"],
        ),
        (
            "LLM 서비스 개발 심화 과정",
            "러닝스퀘어",
            7,
            "advanced_kdt",
            ["ai_agent", "nlp"],
            ["regular_completed", "advanced_unused"],
            ["지원서", "개발 포트폴리오"],
        ),
        (
            "웹 서비스 개발 챌린지",
            "오픈 크루",
            9,
            "non_kdt",
            ["web_development"],
            ["undergraduate"],
            ["참가 신청서", "팀 소개서"],
        ),
        (
            "클라우드 백엔드 실전 과정",
            "클라우드 캠퍼스",
            12,
            "regular_kdt",
            ["backend"],
            ["regular_unused"],
            ["신청서", "자기소개서"],
        ),
        (
            "자연어처리 연구 프로젝트",
            "데이터 스튜디오",
            14,
            "non_kdt",
            ["nlp"],
            ["undergraduate"],
            ["지원서", "연구 아이디어"],
        ),
    ]
    for i, (title, org, days, kind, topics, rules, docs) in enumerate(cases):
        a = validate(
            dict(
                title=title,
                org=org,
                deadline=(now + timedelta(days=days)).strftime("%Y-%m-%dT18:00"),
                kind=kind,
                topics=topics,
                rules=rules,
                docs=docs,
                source="시연용 가상 공고입니다. 공고 수정으로 지원 조건과 마감일을 바꿔 볼 수 있어요.",
            )
        )
        a.update(
            id=token(),
            saved=i in (0, 2),
            applied=False,
            done=docs[:1] if i == 0 else [],
            art=i,
        )
        old = None
        if i == 3:
            prev = {
                **a,
                "deadline": (now + timedelta(days=13)).strftime("%Y-%m-%dT18:00"),
            }
            evaluate(s, prev, now)
            old = prev
        evaluate(s, a, now, old)
        s["items"].append(a)
    return s


def expired(a, now):
    return datetime.strptime(a["end"], FORMAT).replace(tzinfo=KST) <= now


def find(s, uid):
    a = next((v for v in s["items"] if v["id"] == uid), None)
    ensure(a is not None, "공고를 찾지 못했어요.")
    return a


def mutate(s, op, data, now, space):
    p = s["profile"]
    if op == "reset":
        ensure(space == "demo", "예시만 초기화할 수 있어요.")
        oldrev = s["rev"]
        s.update(starter(space, now))
        s["rev"] = oldrev
        return
    if op == "profile":
        updated = profile(data)
        if all(updated[k] == p.get(k, "") for k in updated):
            return
        changed = {k for k in updated if k != "name" and updated[k] != p.get(k, "")}
        affects = bool(changed)
        s["profile"] = {**updated, "version": p["version"] + int(affects)}
        if affects:
            for item in s["items"]:
                if (
                    item["applied"]
                    and item.get("answers")
                    and changed - {"goals", "preferences", "adult", "citizen"}
                ):
                    item.pop("answers", None)
                if not expired(item, now) and not item["applied"]:
                    # Recording a fact about one notice must not cancel an
                    # approved schedule for another one with no such condition.
                    if (
                        changed
                        <= set(eligibility.PROFILE_CHECKS.values())
                        | {"expected_graduation"}
                        and not (
                            item.get("answers") and "expected_graduation" in changed
                        )
                        and eligibility.compare(p, item)
                        == eligibility.compare(updated, item)
                    ):
                        continue
                    previous = copy.deepcopy(item)
                    if changed & {
                        "school",
                        "education",
                        "graduation_month",
                        "expected_graduation",
                        "training",
                        "advanced_kdt_used",
                        "card_holder",
                    }:
                        item.pop("answers", None)
                    if (
                        updated["school"] != p.get("school", "")
                        or updated["education"] != p["education"]
                    ):
                        for key in ("department", "nomination"):
                            if item.get(key):
                                item[key] = "unknown"
                    evaluate(s, item, now, previous)
        log(s, {}, "프로필 변경 및 공고 재검토" if affects else "이름 변경", now)
        return
    if op == "save":
        f = validate(data)
        original = find(s, data["id"]) if data.get("id") else None
        for b in s["items"]:
            if b is original:
                continue
            key = lambda z: re.sub(r"\s+", "", z.lower())
            same = key(b["org"]) == key(f["org"]) and key(b["title"]) == key(f["title"])
            if same or (f["url"] and b["url"] == f["url"]):
                raise Bad("이미 등록한 공고예요. 해당 항목에서 수정해 주세요.")
        if original:
            old = copy.deepcopy(original)
            if all(f[k] == original.get(k, "") for k in f):
                return old["id"]
            # Never carry additional confirmations across edits to the notice.
            original.pop("answers", None)
            original.update(f)
            a = original
            if build(old) == build(a) or fingerprint(build(old)[0]) == fingerprint(
                build(a)[0]
            ):
                a["stamp"] = token()
                a["updated"] = now.isoformat()
                a["ai"] = None
                if a["artifact"]:
                    a["artifact"]["checklist"] = [d + " 준비" for d in a["docs"]]
                    if a["approval"] == "approved":
                        a["approval"] = "pending"
                        log(
                            s,
                            a,
                            "공고 정보가 변경되어 앱 일정을 취소했어요. 재승인이 필요해요.",
                            now,
                        )
                log(s, a, "공고 정보 수정 · 중복 알림 생략", now)
                return a["id"]
        else:
            old = None
            a = dict(
                **f,
                id=token(),
                saved=False,
                applied=False,
                done=[],
                art=len(s["items"]) % 6,
            )
            s["items"].insert(0, a)
        evaluate(s, a, now, old)
        return a["id"]
    a = find(s, data["id"])
    if op == "clarify":
        if a["stamp"] != data["stamp"] or expired(a, now) or a["applied"]:
            raise Conflict("공고가 변경됐거나 지금은 답변을 저장할 수 없어요.")
        ensure(
            a["decision"] == "DEFER"
            or a.get("answers")
            or any(a.get(k) for k in clarify.LOCAL),
            "확인할 조건이 없어요.",
        )
        old = copy.deepcopy(a)
        clarify.update(a, data["answers"])
        if old == a:
            return a["id"]
        if build(old) == build(a):
            a.update(stamp=token(), updated=now.isoformat(), ai=None)
        else:
            evaluate(s, a, now, old)
        log(s, a, "공고별 지원 요건 답변 변경", now)
    elif op == "star":
        a["saved"] = not a["saved"]
    elif op == "check":
        v = data["doc"]
        ensure(v in a["docs"] and a["artifact"], "현재 준비 목록을 확인하세요.")
        if v in a["done"]:
            a["done"].remove(v)
        else:
            a["done"].append(v)
    elif op == "apply":
        old = copy.deepcopy(a)
        a["applied"] = not a["applied"]
        evaluate(s, a, now, old)
    elif op == "delete":
        log(s, a, "공고 및 앱 일정 삭제", now)
        s["items"].remove(a)
    elif op == "reopen":
        ensure(
            data.get("stamp") == a["stamp"]
            and a["approval"] in ("rejected", "cancelled")
            and a["artifact"]
            and not expired(a, now),
            "현재 다시 요청할 수 없어요.",
        )
        a.update(approval="pending", stamp=token())
        log(s, a, "사용자가 새 일정 제안을 요청했어요.", now)
    elif op in ("approve", "reject", "cancel"):
        ensure(
            data.get("stamp") == a["stamp"] and not expired(a, now) and a["artifact"],
            "조건이 바뀌었거나 마감된 요청입니다.",
        )
        target = {"approve": "approved", "reject": "rejected", "cancel": "cancelled"}[
            op
        ]
        if a["approval"] == target:
            return a["id"]
        ensure(
            a["approval"] == ("approved" if op == "cancel" else "pending"),
            "이미 처리한 요청입니다.",
        )
        a["approval"] = target
        log(
            s,
            a,
            {
                "approve": "일정 승인 · 앱 캘린더에 저장",
                "reject": "일정 제안 거절",
                "cancel": "앱 일정 취소",
            }[op],
            now,
        )
    else:
        raise Bad("처리할 수 없는 작업입니다.")
    return a["id"]


class Board:
    def __init__(self, path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with closing(sqlite3.connect(path)) as db, db:
            db.execute(
                "CREATE TABLE IF NOT EXISTS spaces (id TEXT PRIMARY KEY, data TEXT NOT NULL)"
            )

    def action(self, space, op="state", data=None, rev=None, now=None):
        ensure(space in ("demo", "mine"), "잘못된 공간입니다.")
        now = now or clock()
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute("SELECT data FROM spaces WHERE id=?", (space,)).fetchone()
            s = json.loads(row[0]) if row else starter(space, now)
            changed = False
            for a in s["items"]:
                if expired(a, now) and a["reason"] not in ("CLOSED", "ALREADY_APPLIED"):
                    evaluate(s, a, now, copy.deepcopy(a))
                    changed = True
            uid = None
            if op != "state":
                if op == "ai_result":
                    a = find(s, data["id"])
                    if a["stamp"] != data["stamp"] or expired(a, now):
                        raise Conflict("공고가 변경되어 분석 결과를 폐기했어요.")
                    a["ai"] = data["result"]
                    if a["artifact"]:
                        a["artifact"]["checklist"] = a["ai"]["tasks"]
                    log(
                        s,
                        a,
                        "Qwen3 제안 "
                        + ACTIONS[a["ai"]["action"]]
                        + " → 최종 "
                        + ACTIONS[a["decision"]],
                        now,
                    )
                    uid = a["id"]
                else:
                    if rev != s["rev"] or changed:
                        raise Conflict(
                            "변경 사항이 있어 최신 상태를 불러왔어요. 다시 확인하세요."
                        )
                    uid = mutate(s, op, data, now, space)
                changed = True
            if changed:
                s["rev"] += 1
            if changed or not row:
                db.execute(
                    "INSERT OR REPLACE INTO spaces VALUES (?,?)",
                    (space, json.dumps(s, ensure_ascii=False)),
                )
        return dict(**s, space=space, now=now.isoformat(), focus=uid)


def ics(a):
    ensure(
        a["approval"] == "approved" and a["artifact"] and not expired(a, clock()),
        "승인된 유효 일정만 받을 수 있어요.",
    )
    esc = lambda x: (
        x.replace("\\", "\\\\")
        .replace(";", "\\;")
        .replace(",", "\\,")
        .replace("\n", "\\n")
    )

    def fmt(t):
        return t.astimezone(timezone.utc).strftime("%Y%m%dT%H%M%SZ")

    def fold(line):
        b = 0
        out = ""
        for ch in line:
            n = len(ch.encode())
            if b + n > 75:
                out += "\r\n "
                b = 1
            out += ch
            b += n
        return out

    start = datetime.strptime(a["end"], FORMAT).replace(tzinfo=KST)
    fields = [
        "BEGIN:VCALENDAR",
        "VERSION:2.0",
        "PRODID:-//NextMove//KR",
        "BEGIN:VEVENT",
        "UID:" + a["id"] + "@nextmove.local",
        "DTSTAMP:" + fmt(clock()),
        "DTSTART:" + fmt(start),
        "DTEND:" + fmt(start + timedelta(minutes=15)),
        "SUMMARY:" + esc("[마감] " + a["title"]),
        "DESCRIPTION:" + esc(a["org"] + "\n" + a["url"]),
        "END:VEVENT",
        "END:VCALENDAR",
    ]
    return ("\r\n".join(map(fold, fields)) + "\r\n").encode()
