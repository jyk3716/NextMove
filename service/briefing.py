"""Read-only discovery details. Display evidence never upgrades eligibility or creates a calendar."""
from datetime import datetime, timedelta
import re

from service import board, deadlines, domains, eligibility, linked
from service.evaluation import signature


PREFIX = re.compile(r"^(?:(?:[가-하]|\d{1,2})[.)]\s*|[❍Ο●○◯◆◇•■□▶▷✔✓※*#·ㆍ①-⑳➊-➓-]\s*)+")
PERIOD = re.compile(r"^(?:참가\s*)?(?:지원서\s*)?(?:신청|접수|모집|지원)\s*(?:기간|기한|마감(?:일시|일|시각)?)?\s*(?:[:：]\s*|(?=[~∼～\d])|$)(.*)$")
TARGET = re.compile(r"^(?:(?:참가|지원|모집|신청|교육|참여|선발)\s*(?:대상|자격|요건|조건)|자격\s*요건|대\s*상)(?:\s*[:：]\s*|\s+|$)(.*)")
STOP = re.compile(r"^(?:평가|시상|문의|주최|장소|지원 방법|참가 신청|모집 분야|일시|모집 기간|신청 기간|제출물|심사 기준|접수 기간|본선|선택|유의사항|선발 방법|일정|다음글|이전글|프로그램 세부|총상금|첨부해)")
PLACEHOLDER = "공식 공고에서 제출물 확인"


def lines_of(card):
    body = card["fields"]["source"].partition("[포스터 OCR")[0]
    lines = []
    for text in body.splitlines():
        if re.match(r"^\s*(이전글|다음글)", text):
            break
        text = PREFIX.sub("", text.strip()).strip()
        text = re.sub(r"^\[((?:참가|지원|접수|모집|신청|제출|필수|자격|대상|준비)[ 가-힣]{0,12})\]", r"\1 ", text).strip()
        if text:
            lines.append(text)
    return lines


def parse_period(body, section=""):
    """A missing clock stays missing. Never infer a year from the workstation."""
    if deadlines.FOREIGN.search(body) or len(body) > 200:
        raise ValueError
    body = body.removeprefix("공고일").strip()
    parts = deadlines.RANGE.split(body)
    if len(parts) > 2:
        raise ValueError
    start = None
    if len(parts) == 2 and parts[0] and not section:
        start = deadlines.point(parts[0], start=True)
    end = parts[-1]
    if start and re.fullmatch(r"\d{1,2}(?:일|\.)\s*(?:\([월화수목금토일]\))?(?:까지)?", end):
        end = f"{start.month}월 " + end
    m = deadlines.POINT.fullmatch(end)
    if not m:
        raise ValueError
    if section:
        year, month = map(int, section.split("-"))
        if month != int(m["month"]) or m["year"] and year != int(m["year"]):
            raise ValueError
    else:
        year = start.year if start else None
    value = deadlines.point(end, year, start=True)
    if start and value < start:
        raise ValueError
    return value.isoformat(timespec="minutes") if m["hour"] else value.date().isoformat()


def deadline(card, lines):
    f = card["fields"]
    if f["deadline"] or card.get("until"):
        return f["deadline"] or card["until"], card.get("proof", ""), "원문"
    # Some directories provide the year as a month heading, outside the entry.
    listing = card.get("listing") or (f["source"] if not card["official"] else "")
    explicit = {}
    if card["official"]:
        blocked = deadlines.BLOCK.search("\n".join(lines)) or re.search(
            r"(?:UTC|GMT|P[SD]T|E[SD]T|JST)\s*기준|모든\s*시간.{0,10}(?:UTC|GMT|P[SD]T|E[SD]T|JST)",
            f["source"], re.I)
        for i, line in enumerate(lines):
            m = PERIOD.match(line)
            if not m and re.search(r"서류\s*제출\s*안내", card["title"]):
                m = re.fullmatch(r"\[?제출\s*(?:기한|기간|마감)\]?\s*[:：]?\s*(.*)", line)
            if not m:
                continue
            j = i if m[1] else i+1
            body = m[1] or (lines[j] if j < len(lines) else "")
            if j+1 < len(lines) and (lines[j+1].startswith(("~", "∼", "～", "→"))
                                     or body.endswith(("~", "∼", "～", "→"))):
                j += 1
                body += " " + lines[j]
            quote = " ".join(lines[i:j+1])
            if not re.match(r"(?:\d|[~∼～]|공고일)", body):
                continue
            if blocked or deadlines.FOREIGN.search(body):
                return "", quote, "변경·시간대 확인"
            try:
                before, arrow, revised = body.partition("→")
                end = parse_period(before.strip())
                if arrow:
                    end = parse_period(end[:10] + " ~ " + revised.strip())
                explicit[end] = quote
            except ValueError:
                return "", quote, "원문 확인"
    if len(explicit) == 1:
        value, quote = next(iter(explicit.items()))
        return value, quote, "서류 제출" if "제출" in quote else "원문"
    if explicit:
        return "", " / ".join(explicit.values())[:240], "복수 기간 확인"
    entries = [s for s in listing.splitlines() if s.startswith("접수:")]
    if len(entries) > 1:
        return "", " / ".join(entries)[:240], "복수 기간 확인"
    line = entries[0] if entries else ""
    if line:
        try:
            value = parse_period(line.partition(":")[2].strip(), card.get("listingMonth", ""))
            return value, line, "목록 기준"
        except ValueError:
            return "", line, "목록 · 원문 확인"
    return "", "", "마감 미확인"


def requirements(card, lines):
    if card.get("verified"):
        return card["eligibility"][:3]
    quotes = []
    for i, line in enumerate(lines):
        match = TARGET.match(line)
        if not match:
            continue
        body = match[1]
        if body and not body.startswith(("상", "수상", "시상", "(", "·")):
            quotes.append(body)
        if not body:
            for row in lines[i+1:i+3]:
                if STOP.match(row) or len(row) < 4:
                    break
                quotes.append(row)
    return list(dict.fromkeys(q[:180] for q in quotes if len(q) >= 4))[:3]


def materials(card, lines):
    """Keep source order and stop at section boundaries, not at a colon or emoji."""
    found = []
    if card.get("verified"):
        return [v for v in card["fields"]["docs"] if v != PLACEHOLDER]
    section = False
    for line in lines:
        heading = re.fullmatch(r"(?:[📦📝📋]\s*)?(사전심사\s*|예선\s*|필수\s*)?(?:제출\s*(?:서류|자료|물|파일)|준비물)\s*(?:[:：]\s*(.*))?", line)
        if heading:
            section = not heading[2]
            if heading[2]:
                prefix = heading[1] or ""
                for doc in re.split(r"(?:[,，]| 및 )(?![^()]*\))", heading[2].split(" — ")[0]):
                    if doc.strip():
                        found.append((prefix + doc.strip())[:100])
            continue
        if not section:
            continue
        if STOP.match(line) or re.match(r"^[📆📅🏆⚠💡📢🔷]|^(?:제출\s*(?:방법|기한|기간)|접수\s*방법|참고|문의|신청방법|심사|선택)", line):
            section = False
            continue
        if line in ("필수", "공통"):
            continue
        doc = line.split(" — ")[0].strip(" ,")
        if 1 < len(doc) <= 100 and not re.search(r"@|https?://|전화|문의|연락처|파일명|\.{3}", doc):
            found.append(doc)
        if len(found) >= 12:
            break
    return list(dict.fromkeys(found))[:12]


def activity(card, lines):
    if card.get("activity"):
        return card["activity"][0][:135]
    for i, line in enumerate(lines):
        match = re.match(r"^(?:시행|행사|활동|교육)?\s*일시\s*[:：]?\s*(.*)", line)
        if match:
            text = match[1] or (lines[i+1] if i+1 < len(lines) else "")
            if re.search(r"\d+[./월년]", text):
                return text[:135]
    return next((s[3:].strip()[:135] for s in card.get("listing", "").splitlines()
                 if s.startswith("일시:")), "")


def conditional_match(profile, fields, statuses):
    """Board visibility only. A matched interest never resolves a missing qualification."""
    return bool(set(profile["goals"]).intersection(fields["topics"])
                and not (fields["kind"] == "advanced_kdt" and profile["preferences"]["advanced_kdt"] == "exclude")
                and "미확인" in statuses and "불충족" not in statuses)


def can_suggest(card, now):
    return ((card.get("official") or card.get("manual")) and not card.get("inviteOnly") and not card.get("conflict")
            and not card.get("review") and not card.get("paused") and card.get("answer") != "no"
            and card.get("startsAt", card.get("opens", "")) <= now.isoformat()[:16])


def describe(card, profile, now):
    fields = card["fields"]
    lines = lines_of(card)
    value, proof, source = deadline(card, lines)
    day = linked.registration_date(card, now)
    ended = bool(card.get("closed") or card.get("expired")
                 or re.search(r"^\[(?:접수\s*|모집\s*)?(?:마감|종료|완료)\]", card["title"]) or
                 (value and (value < day if len(value) == 10 else value <= now.isoformat()[:16])))
    quotes = requirements(card, lines)
    docs = materials(card, lines) if card["official"] else []
    todo = []

    def add(kind, label):
        if label and not any(t["label"] == label for t in todo):
            todo.append(dict(kind=kind, label=label))

    joint = card["official"] and any("Luma" in l and re.search("등록까지|두 곳|모두 완료", l) for l in lines)
    if joint:
        add("등록", fields["org"] + " 참가 신청")
        add("등록", "Luma 행사 등록")
    if card["official"] and any("모든 팀 구성원" in l and "참가접수" in l for l in lines):
        add("등록", "팀 구성원 전원 참가 접수")
    if card["official"] and not joint:
        for text in lines:
            route = re.match(r"^(?:참가\s*)?(?:신청|접수)(?:\s*기간 및 방법|\s*방법)?\s*[:：]\s*(.+)", text)
            if not route:
                continue
            hint = route[1]
            if "forms.gle/" in hint or "docs.google.com/forms/" in hint:
                add("등록", "신청 양식 작성")
            elif "홈페이지" in hint and "신청" in hint and len(hint) < 100:
                add("등록", re.sub(r"\(https?://[^)]*\)\s*", "", hint))
            elif "QR" in hint and "신청" in hint:
                add("등록", "포스터 QR코드로 신청서 작성")
    for doc in docs:
        add("제출", doc)
    if not value or len(value) == 10 or source == "목록 기준":
        add("확인", "주최 측 원문에서 접수 마감 시각 확인" if value else "참가 신청 기간과 마감 시각 확인")
    if not card.get("verified") and ("other_unknown" in fields["rules"] or not quotes):
        add("확인", "지원 대상과 예외 조건 대조" if quotes else "참가 자격과 제한 사항 확인")
    if card.get("question") and card.get("answer", "unknown") == "unknown":
        add("확인", card["question"])
    if not docs:
        add("확인", "포스터 원본에서 제출 서류와 신청 방법 확인" if card.get("poster") else "제출물과 신청 방법 확인")
    checks = {}
    if card["official"]:
        rules = [r for r in fields["rules"] if r in board.RULES and r not in ("no_training_restriction", "other_unknown")]
        checks = board.checks({"requirements": rules}, board.policy_profile(profile, rules))
        checks.update(eligibility.compare(profile, fields))
    facts = [{"label": eligibility.LABELS.get(k, board.LABELS.get(k, k)), "status": v}
             for k, v in checks.items()]
    if joint:
        facts.append(dict(label="참가 신청 · 두 곳 모두 등록", status="필수"))
    if "other_unknown" in fields["rules"]:
        facts.append(dict(label="참가 자격과 제한 사항", status="미확인"))
    if card.get("until") and card.get("condition"):
        domestic = card["condition"] == "domestic_student"
        education = profile["education"]
        allowed = ("student", "leave") if domestic else ("student",)
        facts.append(dict(label="재학·휴학" if domestic else "재학생",
                          status="미확인" if education == "unknown" else
                          "충족" if education in allowed else "불충족"))
        if card["condition"] == "international_student":
            facts.append(dict(label="성인 요건", status=eligibility.STATUS[profile.get("adult") or "unknown"]))
        elif card.get("question") and card.get("decision") == "DEFER":
            facts.append(dict(label="참가 조건 답변", status=eligibility.STATUS[card.get("answer") or "unknown"]))
    if not card["official"]:
        facts.append(dict(label="주최 측 원문", status="확인 필요"))
    conditional = (card.get("decision") == "DEFER" and fields["topics"] != ["other"] and not ended and bool(value)
                   and source == "원문" and can_suggest(card, now)
                   and conditional_match(profile, fields, [f["status"] for f in facts]))
    goal = ""
    if value:
        goal = (datetime.fromisoformat(value).date() - timedelta(days=1)).isoformat()
    token = signature([card["version"], value, todo])
    done = card.get("prepDone", {})
    return dict(deadline=value, proof=proof, source=source, ended=ended, quotes=quotes, today=day,
                conditional=conditional,
                activity=activity(card, lines),
                target=goal if goal >= day else "", facts=facts, tasks=todo, token=token,
                done=done.get("indices", []) if done.get("token") == token else [])


def present(state):
    """Decorate only API responses so even old cards get current details without a rescan."""
    now = datetime.fromisoformat(state["now"])
    cards = state.get("radar", {}).get("cards", {}).values()
    by_item = {c["item"]: c for c in cards if c.get("item")}
    for c in cards:
        c["administrative"] = domains.administrative(c["title"], c["fields"]["source"])
        c["brief"] = describe(c, state["profile"], now)
    for item in state["items"]:
        card = by_item.get(item["id"])
        item["conditional"] = (
            item["decision"] == "DEFER" and item["reason"] == "ELIGIBILITY_UNCONFIRMED"
            and not item["applied"] and not board.expired(item, now)
            and (not card or (not card["brief"]["ended"] and can_suggest(card, now)))
            and conditional_match(state["profile"], item, item["checks"].values()))
