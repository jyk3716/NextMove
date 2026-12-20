"""Read-only discovery details. Display evidence never upgrades eligibility or creates a calendar."""
from datetime import datetime, timedelta
import re

from service import board, criteria, deadlines, domains, eligibility, linked, notice, readiness, time_agent, timing
from service.evaluation import signature


PERIOD = re.compile(r"^(?:참가\s*)?(?:지원서\s*)?(?:신청|접수|모집|지원)\s*(?:기간|기한|마감(?:일시|일|시각)?)?\s*(?:[:：]\s*|(?=[~∼～\d])|$)(.*)$")
PLACEHOLDER = "공식 공고에서 제출물 확인"


def parse_period(body, section=""):
    """A missing clock stays missing. Never infer a year from the workstation."""
    if deadlines.FOREIGN.search(body) or len(body) > 200:
        raise ValueError
    body = timing.full_years(body.removeprefix("공고일").strip())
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


def closing_date(value, proof):
    """Normalize an end-of-day label without changing the true cutoff instant."""
    last = datetime.fromisoformat(value).date()
    if value.endswith("T00:00") and timing.MIDNIGHT.search(proof):
        last -= timedelta(days=1)
    return last


def deadline(card, lines, window=None):
    f = card["fields"]
    if f["deadline"] or card.get("until"):
        return f["deadline"] or card["until"], card.get("proof", ""), "원문"
    # Some directories provide the year as a month heading, outside the entry.
    listing = card.get("listing") or (f["source"] if not card["official"] else "")
    explicit = {}
    if card["official"]:
        # Older cards may still contain only the raw midnight quote, including repeated milestones.
        if timing.MIDNIGHT.search(f["source"]):
            value, quote = notice.application_deadline(
                f["source"], organizer_title=card["title"] if card.get("organizerRead") else "")
            if value and timing.MIDNIGHT.search(quote):
                return value, quote, "원문"
        blocked = deadlines.BLOCK.search("\n".join(lines)) or re.search(
            r"(?:UTC|GMT|P[SD]T|E[SD]T|JST)\s*기준|모든\s*시간.{0,10}(?:UTC|GMT|P[SD]T|E[SD]T|JST)",
            f["source"], re.I)
        for i, line in enumerate(lines):
            extra = card.get("organizerRead") and timing.ORGANIZER.match(line)
            m = extra or timing.JOINT.match(line) or PERIOD.match(line)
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
            if card.get("organizerRead") and not m[1] and timing.edition_heading(body):
                continue
            if not re.match(r"(?:\d|[~∼～]|공고일)", timing.full_years(body)):
                continue
            if blocked or deadlines.FOREIGN.search(body):
                return "", quote, "변경·시간대 확인"
            try:
                before, arrow, revised = body.partition("→")
                raw = timing.organizer_range(before.strip(), card["title"]) if extra else before.strip()
                raw = timing.printed_period(raw, card["title"])
                if window and not re.search(r"20\d\d[./년-]", raw) and (
                        raw.startswith(("~", "∼", "～")) or re.search("마감|기한|까지", quote)):
                    raw = timing.with_event_year(raw, window)
                end = parse_period(raw)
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
    if card["official"] and not blocked:
        extra = timing.early_registration(lines, window, parse_period)
        if extra:
            return extra
    entries = [s for s in listing.splitlines() if s.startswith("접수:")]
    if len(entries) > 1:
        return "", " / ".join(entries)[:240], "복수 기간 확인"
    line = entries[0] if entries else ""
    if line:
        try:
            body = line.partition(":")[2].strip()
            restored = "" if card.get("listingMonth") else timing.legacy_month(card, body)
            value = parse_period(body, restored or card.get("listingMonth", ""))
            return value, line, "목록 · 수집월 대조" if restored else "목록 기준"
        except ValueError:
            return "", line, "목록 · 원문 확인"
    if card["official"] and card.get("applicationProof"):
        quote = card["applicationProof"]
        m = timing.JOINT.match(quote) or PERIOD.match(quote.lstrip("•※ -"))
        if m and not blocked and not deadlines.BLOCK.search(quote):
            try:
                return parse_period(m[1]), quote, "신청 페이지"
            except ValueError:
                pass
        return "", quote, "신청 페이지 확인"
    return "", "", "마감 미확인"


def registration_start(card):
    """Only use the start of the very range used for the official closing date."""
    if not card["official"] or any(card.get(k) for k in (
            "poster", "truncated", "verified", "manual", "organizerStale", "zone")):
        return ""
    lines = criteria.lines_of(card["fields"]["source"])
    end, proof, source = deadline(card, lines)
    if not end or not proof or source != "원문" or "→" in proof or deadlines.FOREIGN.search(proof):
        return ""
    text = " ".join(criteria.lines_of(proof))
    label = timing.JOINT.match(text) or notice.LABEL.match(text)
    if not label:
        return ""
    raw = timing.full_years(label[1])
    parts = deadlines.RANGE.split(raw)
    if len(parts) != 2 or not parts[0] or parts[0] == "공고일":
        return ""
    try:
        first = deadlines.point(parts[0], start=True)
        has_clock = deadlines.POINT.fullmatch(parts[0])["hour"]
        start = first.isoformat(timespec="minutes") if has_clock else first.date().isoformat()
        if (start[:10] > end[:10] or (len(end) > 10 and start >= end)
                or (len(end) == 10 and parse_period(raw) != end)
                or (len(end) > 10 and timing.registration_time(raw).isoformat(timespec="minutes") != end)):
            return ""
        return start
    except ValueError:
        return ""


def materials(card, lines):
    """Keep source order and stop at section boundaries, not at a colon or emoji."""
    found = []
    if card.get("verified"):
        return [v for v in card["fields"]["docs"] if v != PLACEHOLDER]
    section = False
    for line in lines:
        if card.get("organizerRead") and re.fullmatch(r"포트폴리오\s*제출", line):
            found.append("포트폴리오")
            continue
        if section and card.get("organizerRead"):
            if re.fullmatch(r"\d+월\s*\d+일(?:\([월화수목금토일]\))?까지\s*[:：]\s*참가\s*신청서", line):
                found.append("참가신청서")
                section = False
                continue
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
        if criteria.BOUNDARY.match(line) or re.match(r"^[📆📅🏆⚠💡📢🔷]|^(?:제출\s*(?:방법|기한|기간)|접수\s*방법|참고|문의|신청방법|심사|선택)", line):
            section = False
            continue
        if line in ("필수", "공통"):
            continue
        doc = line.split(" — ")[0].strip(" ,")
        if 1 < len(doc) <= 100 and not re.search(r"@|https?://|전화|문의|연락처|파일명|\.{3}", doc):
            found.append(doc)
        if len(found) >= 12:
            break
    return list(dict.fromkeys(found or criteria.application_forms(lines)))[:12]


def activity(card, lines):
    if card.get("activity"):
        return card["activity"][0][:135]
    for i, line in enumerate(lines):
        match = timing.EVENT.match(line)
        if match:
            text = match[1] or (lines[i+1] if i+1 < len(lines) else "")
            if re.search(r"\d+[./월년]", text):
                return text[:135]
    listing = card.get("listing") or (card["fields"]["source"] if not card["official"] else "")
    return next((s[3:].strip()[:135] for s in listing.splitlines()
                 if s.startswith("일시:")), "")


def conditional_match(profile, fields, statuses, *, disclosed=False):
    """Board visibility only. A matched interest never resolves a missing qualification."""
    return bool(set(profile["goals"]).intersection(fields["topics"])
                and not (fields["kind"] == "advanced_kdt" and profile["preferences"]["advanced_kdt"] == "exclude")
                and (disclosed or "미확인" in statuses) and "불충족" not in statuses)


def can_suggest(card, now):
    return ((card.get("official") or card.get("manual")) and not card.get("inviteOnly") and not card.get("conflict")
            and not card.get("review") and not card.get("paused") and card.get("answer") != "no"
            and card.get("startsAt", card.get("opens", "")) <= now.isoformat()[:16])


def describe(card, profile, now):
    fields = card["fields"]
    lines = criteria.lines_of(fields["source"])
    window = timing.event_dates(lines) if card["official"] else None
    value, proof, source = deadline(card, lines, window)
    day = linked.registration_date(card, now)
    event = activity(card, lines)
    source = timing.status(card, lines, value, source, window, day)
    if source == "마감 미확인" and event and not window:
        source = "행사일만 확인"
    event_label = timing.event_label(window, event, card.get("listingMonth")) if source == "행사일만 확인" else ""
    if source == "신청 페이지" and value and (value < day if len(value) == 10 else value <= now.isoformat()[:16]):
        value, source = "", "신청 페이지 확인"
    past_event = (not value and source in ("마감 미확인", "포스터 확인 필요", "신청 페이지 확인")
                  and not proof and timing.event_over(window, lines, day)
                  and not card.get("manual") and not card.get("truncated"))
    ended = bool(card.get("closed") or card.get("expired") or past_event
                 or re.search(r"^\[(?:접수\s*|모집\s*)?(?:마감|종료|완료)\]", card["title"]) or
                 (source != "신청 페이지" and value and (value < day if len(value) == 10 else value <= now.isoformat()[:16])))
    quotes = card["eligibility"][:3] if card.get("verified") else (
        criteria.quotations(lines) if card["official"] else [])
    docs = materials(card, lines) if card["official"] else []
    todo = []

    def add(kind, label):
        if label and not any(t["label"] == label for t in todo):
            todo.append(dict(kind=kind, label=label))

    prep = readiness.actions(lines, card.get("prepTrack", "")) if card["official"] and not card.get("poster") else []
    for label in prep:
        add("준비", label)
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
    if source == "상시 모집":
        add("확인", "현재 접수 가능 여부와 조기 종료 조건 확인")
    elif not value or len(value) == 10 or source == "신청 페이지":
        add("확인", "주최 측 원문에서 접수 마감 시각 확인" if value else "참가 신청 기간과 마감 시각 확인")
    checks = {}
    if card["official"]:
        rules = [r for r in fields["rules"] if r in board.RULES and r not in ("no_training_restriction", "other_unknown")]
        checks = board.checks({"requirements": rules}, board.policy_profile(profile, rules))
        checks.update(eligibility.compare(profile, fields))
    gap = None
    disclosure = ""
    audience = readiness.audience(card, lines, profile, checks) if prep else ""
    if not prep and card.get("decision") == "DEFER":
        audience = readiness.individual_route(card, lines, profile, checks)
    only_date = card.get("deadlineOnly") and card.get("flags") == ["접수 마감 시각 미확인"]
    if not audience and not card.get("verified") and not only_date and ("other_unknown" in fields["rules"] or not quotes):
        disclosure = criteria.disclosure(card, quotes, lines, checks, value, source)
        if disclosure == "제한 없음" and not quotes:
            quotes = [next(l for l in lines if criteria.OPEN.fullmatch(l))]
        if not disclosure:
            gap = (readiness.restriction(lines) if prep else None) or criteria.gap(card, quotes, lines)
            school = criteria.campus_mismatch(card, lines, profile.get("school")) if gap[0] == "지정 학교 소속" else ""
            if school:
                checks[school + " 학생 전용"] = "불충족"
                quotes.extend(line for line in lines if "students only" in line.lower() and line not in quotes)
                gap = None
            else:
                add("확인", gap[1])
    if (card.get("question") and card.get("answer", "unknown") == "unknown"
            and not (card.get("condition") == "adult_student" and profile.get("adult") == "yes")):
        add("확인", card["question"])
    if not docs:
        add("확인", "포스터 원본에서 제출 서류와 신청 방법 확인" if card.get("poster") else "제출물과 신청 방법 확인")
    facts = [{"label": eligibility.LABELS.get(k, board.LABELS.get(k, k)), "status": v}
             for k, v in checks.items()]
    if joint:
        facts.append(dict(label="참가 신청 · 두 곳 모두 등록", status="필수"))
    if gap and card["official"]:
        if gap[0] == "연령 또는 졸업 시기" and checks.get("age_range") == "미확인":
            facts = [f for f in facts if f["label"] != eligibility.LABELS["age_range"]]
        facts.append(dict(label=gap[0], status="미확인"))
    if disclosure:
        facts.append(dict(label="공고 본문의 자격 제한", status=disclosure))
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
        label = "주최 측 원문"
        if card.get("poster"):
            label = "포스터 원본 대조"
        elif card.get("site") == "dev":
            label = "목록만 수집 · 원문 미확보" if linked.routes(card["url"]) else "목록만 수집 · 원문 자동 조회 미지원"
        facts.append(dict(label=label, status="확인 필요"))
    missing = [label for k, label in (("school_only", "소속 대학"), ("study_options", "학적·졸업예정 여부"),
                                      ("graduation_range", "졸업월"), ("adult_only", "성인 여부"),
                                      ("citizen_only", "국적")) if checks.get(k) == "미확인"]
    if missing:
        add("확인", "내 조건 설정에서 " + " · ".join(missing) + " 확인")
    conditional = (card.get("decision") == "DEFER" and fields["topics"] != ["other"] and not ended and bool(value)
                   and source == "원문" and can_suggest(card, now)
                   and conditional_match(profile, fields, [f["status"] for f in facts], disclosed=bool(disclosure)))
    goal = closing_day = ""
    if value:
        last = closing_date(value, proof)
        if last.isoformat() != value[:10]:
            closing_day = last.isoformat()
        goal = (last - timedelta(days=1)).isoformat()
    token = signature([card["version"], value, todo])
    ready = bool(audience and card.get("decision") == "DEFER" and not card.get("item")
                 and not ended and value and source == "원문" and can_suggest(card, now)
                 and set(profile["goals"]).intersection(fields["topics"]) and fields["topics"] != ["other"]
                 and all(f["status"] == "충족" for f in facts))
    done = card.get("prepDone", {})
    hint = timing.poster_hint(card) if not value and not ended else ""
    return dict(deadline=value, proof=proof, source=source, ended=ended, quotes=quotes, today=day,
                disclosure=disclosure, closingDay=closing_day, ready=ready,
                prepReason=audience if ready else "", trackChoice=readiness.TRACK in prep and
                any(re.search(r"아이디어\s*기획", line) for line in lines),
                plan=card.get("prepPlan") if ready and card.get("prepStamp") == token else None,
                conditional=conditional, missing=missing, related=domains.related(fields["topics"], profile["goals"]),
                activity=event, eventLabel=event_label, scheduleText=timing.schedule_text(lines, event),
                pastEvent=bool(past_event), posterHint=hint,
                posterRange=timing.poster_range(card["title"], hint) if hint else "",
                target=goal if goal >= day else "", facts=facts, tasks=todo, token=token,
                done=done.get("indices", []) if done.get("token") == token else [])


def present(state):
    """Decorate only API responses so even old cards get current details without a rescan."""
    now = datetime.fromisoformat(state["now"])
    cards = state.get("radar", {}).get("cards", {}).values()
    by_item = {c["item"]: c for c in cards if c.get("item")}
    for c in cards:
        if (c.get("organizerRead") and c["fields"]["topics"] == ["other"] and not c.get("manual")
                and not c.get("item") and not (c.get("topicReview") or {}).get("manual")):
            # Project corrected activity evidence on old discovery responses only.
            fields = c["fields"]
            refreshed = domains.enrich(dict(fields), c["title"] + "\n" + fields["source"])
            if "software" in refreshed["topics"]:
                c["fields"] = refreshed
        c["administrative"] = domains.administrative(c["title"], c["fields"]["source"])
        c["brief"] = describe(c, state["profile"], now)
        c["brief"]["reviewTime"] = not c["administrative"] and time_agent.possible(c, c["brief"])
    for item in state["items"]:
        item["related"] = domains.related(item["topics"], state["profile"]["goals"])
        card = by_item.get(item["id"])
        if card and not card.get("manual") and readiness.TRACK in item["docs"] and card["brief"]["trackChoice"]:
            item["visibleDocs"] = readiness.visible_docs(item["docs"], card.get("prepTrack"))
        if not card or card.get("manual"):
            item["scheduleText"] = timing.schedule_text(criteria.lines_of(item.get("source") or ""))
        item["conditional"] = (
            item["decision"] == "DEFER" and item["reason"] == "ELIGIBILITY_UNCONFIRMED"
            and not item["applied"] and not board.expired(item, now)
            and (not card or (not card["brief"]["ended"] and can_suggest(card, now)))
            and conditional_match(state["profile"], item, item["checks"].values()))
