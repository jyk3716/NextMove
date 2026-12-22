"""Evidence checks for the current web and discovery paths. Keep frozen evaluators intact."""

import re

from service import citations, conditions, criteria, deadlines, evidence_search, intake, readiness, timing
from service.evaluation import signature

REGION = re.compile(r"전국\s*(?:대학(?:교)?|전문대)(?:\s*[·ㆍ,/]\s*(?:전문대|대학교?))+")
DEGREE = re.compile(r"\d\s*[~∼-]\s*\d년제.*(?:학사|석사)")
REPEAT = re.compile(r"\d+\s*회\s*까지(?:만)?\s*참여|참여.{0,14}\d+\s*회\s*이상\s*중도\s*이탈")
EXCLUSION = re.compile(r"취업\s*중|사업자\s*등록|미취업")
LOCAL = re.compile(r"[가-힣]{2,6}(?:도민|시민|구민)")
CHOICE = re.compile(r"중\s*(?:한|1)\s*개\s*이상|다음\s*중\s*하나")
LABEL = re.compile(deadlines.BULLET + r"(?:\[\s*)?(?:(?:\d+차|온라인|사전|서류|참가)\s*)?"
                   r"(?:(?:지원서\s*)?접수|신청|지원|모집)(?:\s*(?:기간|기한|마감(?:일시|일|시각)?))?"
                   r"(?:\s*\])?(?=[ \t:：~∼～]|$)\s*[:：]?\s*(.*)$")
EVENT = re.compile(deadlines.BULLET + r"(?:활동|교육|참여|근무|행사|대회|본선|해커톤)\s*(?:일시|기간|일정|종료일|날짜)\s*[:：]?\s*(.*)$")
ELIGIBILITY = re.compile(r"(?:참가|신청|모집|지원|참여|교육|선발)\s*(?:자격|조건|대상|요건)|자격\s*요건")
CLOSED = re.compile(r"조기\s*(?:종료|마감)(?:\s*완료|되었|됐|합니다|[.)\]]|$)|(?:모집|접수)\s*(?:종료|취소|마감\s*완료)")
RESTRICTION = re.compile(
    r"단[,， ]|예외|제한이?\s*(?:있|유)|(?:참가|신청)\s*제한|제외|불가|한정|이상|이하|"
    r"필수|거주|증명서|의무|이수|학기|학년|주\s*\d+시간|경력|팀\s*(?:구성|대표)|중도이탈"
)


def checked_candidates(source, reply, *, model="qwen3:4b"):
    prior = citations.inspect(source, reply, model=model)
    sections = list(conditions.clauses(source))
    rows, rejected, seen = [], [], set()
    for candidate in prior["audit"]:
        topic, span = candidate["topic"], candidate["span"]
        status = candidate["status"]
        quote = candidate["quote"] or ""
        if (status == "invalid" and topic == "residence" and LOCAL.fullmatch(quote)
                and source.count(quote) == 1 and CHOICE.search(source)
                and any(quote == part.strip() and not opt for part, opt in sections)):
            span, status = quote, "accepted"
        if not span:
            rejected.append(status)
            continue
        contexts = [s for s, opt in sections if not opt and span in s]
        context = contexts[0] if len(contexts) == 1 else span
        if topic == "school_scope" and (REGION.search(context) or DEGREE.search(context)):
            if not re.search(r"본교|참여교|협약교|[가-힣]{2,}대학교|소재\s*대학", context):
                status = "unrestricted"
        if status == "unrelated" and len(contexts) == 1:
            if topic == "repeat" and REPEAT.search(span):
                status = "accepted"
            if topic == "career" and EXCLUSION.search(span) and "제외" in context:
                status = "accepted"
        if status not in ("accepted", "duplicate"):
            rejected.append(status)
            continue
        # Preserve the conditional clause and mutually exclusive alternatives together.
        if CHOICE.search(source) and len(source) <= 360 and topic in ("residence", "school_scope"):
            context = source
        if len(context) > 360:
            context = span
        if (topic, context) not in seen:
            seen.add((topic, context))
            rows.append({"topic": topic, "quote": context, "span": span})
    return {"candidates": rows, "rejected": rejected}


def search(source):
    from nextmove.local_model import request
    return checked_candidates(source, request("/api/chat", evidence_search.payload(source)))


def application_deadline(text, *, organizer_title=""):
    """Prefer explicitly labelled registration periods over later submission milestones."""
    lines = [x.strip() for x in text.partition("[포스터 OCR")[0].splitlines() if x.strip()]
    candidates = {}
    incomplete = []
    for i, line in enumerate(lines):
        if re.match(r"^(?:이전글|다음글)", line):
            break
        extra = organizer_title and timing.ORGANIZER.match(line)
        m = extra or timing.JOINT.match(line) or LABEL.match(
            criteria.table_label(criteria.PREFIX.sub("", line))) or LABEL.match(line)
        if not m:
            continue
        body = m[1]
        if re.search(r"접수중|접수 중|모집 중", line):
            continue
        j = i
        if not body and i + 1 < len(lines):
            j += 1
            body = lines[j]
        if organizer_title and not m[1] and timing.edition_heading(body):
            continue
        if not re.match(r"^(?:20\d\d|[~∼～]|공고일|\d{1,2}[./월])", timing.full_years(body)):
            continue
        if j + 1 < len(lines) and (re.match(r"^[~∼～]", lines[j+1]) or body.endswith(("~", "∼", "～"))):
            j += 1
            body += " " + lines[j]
        if len(body) > 350:
            return "", ""
        try:
            # A printed, already extended period with one exact date range
            # is evidence; pending extensions and conflicting ranges still hold.
            dated_body = re.sub(r"\s*\(연장(?:\s*확정)?\)\s*$", "", body)
            raw = timing.organizer_range(dated_body, organizer_title) if extra else timing.full_years(dated_body)
            value = timing.registration_time(raw)
        except ValueError:
            incomplete.append(body.strip())
        else:
            candidates.setdefault(value, "\n".join(lines[i:j+1]))
    if len(candidates) != 1 or deadlines.BLOCK.search("\n".join(l for l in lines if not EVENT.match(l))) or re.search(
        r"(?:UTC|GMT|PST|EST|JST)\s*기준|모든\s*시간.{0,10}(?:UTC|GMT|PST|EST|JST)", text, re.I
    ):
        return "", ""
    cutoff, proof = next(iter(candidates.items()))
    if incomplete and not (timing.MIDNIGHT.search(proof) and
                           all(timing.repeats_midnight(raw, cutoff) for raw in incomplete)):
        return "", ""
    return cutoff.strftime("%Y-%m-%dT%H:%M"), proof


def resolve(text):
    """Use the same registration priority for pasted text as for crawled pages."""
    result = deadlines.resolve(text)
    value, quote = application_deadline(text)
    if value:
        result.update(value=value, quote=quote, method="source", reason="unique",
                      message="참가 접수 마감을 확인했어요.",
                      warning="조기 마감 가능성을 확인하세요." if deadlines.CAUTION.search(text) else "")
    elif any(timing.JOINT.match(line) or (LABEL.match(line) and re.search(r"마감|기간|기한|참가\s*접수", line))
             for line in text.splitlines()) and result["value"]:
        result.update(value="", quote="", method="manual", reason="ambiguous",
                      message="접수 마감을 직접 확인하세요.")
    return result


def extract(record):
    text, title = record["source"], record["title"]
    lines = [x.strip() for x in text.splitlines() if x.strip()]
    end, proof = application_deadline(text, organizer_title=title if record.get("organizerRead") else "")
    evidence, docs, activity = [], [], []
    for i, line in enumerate(lines):
        if record.get("organizerRead") and re.fullmatch(r"[-•·\s]*포트폴리오\s*제출", line):
            docs.append("포트폴리오")
        if ELIGIBILITY.search(line):
            evidence.append(line)
            if re.fullmatch(r".{0,10}(?:자격|조건|대상|요건)\s*[:：]?", line):
                evidence.extend(lines[i+1:i+3])
        if event := EVENT.match(line):
            if not event[1] and i + 1 < len(lines) and re.match(r"^20\d\d", lines[i+1]):
                activity.append(line + " " + lines[i+1][:210])
            else:
                activity.append(line[:240])
        m = re.match(r"^[■●▶○◆※•*#\s-]*(?:필수\s*)?(?:제출\s*(?:물|서류)|준비물)\s*[:：]\s*(.+)", line)
        if m:
            docs.extend(x.strip() for x in re.split(r"[,，]| 및 ", m[1]) if 1 <= len(x.strip()) <= 80)
    combined = title + "\n" + text
    fields = intake.classify(combined)
    quotes = []
    pending_restriction = None
    if record["official"]:
        clean = criteria.lines_of(text)
        criteria.supplement(fields, clean)
        if not docs:
            docs.extend(criteria.application_forms(clean))
        quotes = criteria.quotations(clean)
        # Active notices with a precise deadline use the normal item checklist.
        if end and (prep := readiness.actions(clean)):
            pending_restriction = readiness.restriction(clean)
            docs = list(dict.fromkeys(docs or ["공식 공고에서 제출물 확인"]))
            docs = prep[:max(0, 12 - len(docs))] + docs
    closed = bool(CLOSED.search(title) or any(CLOSED.search(l) for l in lines if len(l) < 95 and "수 있" not in l))
    flags = []
    if pending_restriction:
        flags.append(pending_restriction[0] + " 확인 필요")
    if not record["official"]:
        flags.append("목록에서 발견 · 주최 측 자격 확인 필요")
    if not end:
        flags.append("접수 마감 시각 미확인")
    if not evidence:
        flags.append("지원 자격 원문 대조 필요" if quotes else "지원 자격 근거 부족")
    if record.get("truncated") or deadlines.CAUTION.search(combined):
        flags.append("본문 일부 또는 조기 마감 확인 필요")
    rules = set(fields["rules"])
    if record.get("organizerRead") and any("또는" in q and "세 이상" in q for q in quotes):
        flags.append("연령 또는 졸업 시기 조건 확인 필요")
    if RESTRICTION.search("\n".join(evidence + quotes)) or re.search(r"참가제한|신청이 불가|참여 제한|전문대|재참여 제한", text):
        flags.append("예외·제한 조건 확인 필요")

    if fields["topics"] == ["other"] or fields["topic_suggestions"]:
        flags.append("세부 활동 분야 확인 필요")
    deadline_only = (flags == ["접수 마감 시각 미확인"] and "other_unknown" not in rules
                     and len(quotes) == 1 and quotes[0] in ("재학생", "재학생 및 휴학생")
                     and bool(fields.get("study_options") or "undergraduate" in rules))
    if flags or "other_unknown" in rules:
        rules.add("other_unknown")
    if fields["kind"] == "card_other" and "no_training_restriction" not in rules:
        rules.add("prior_training_unknown")
    if "other_unknown" in rules and not flags:
        flags.append("필수 자격 추가 확인 필요")
    if not rules and not fields.get("study_options"):
        rules.add("other_unknown")
        flags.append("자격 해석 필요")
    fields.update(rules=sorted(rules), docs=list(dict.fromkeys(docs))[:12] or ["공식 공고에서 제출물 확인"],
                  source=text, title=title, org=record["org"], url=record["url"], deadline=end)
    facts = {k: v for k, v in fields.items() if k not in ("source", "notices", "topic_suggestions", "title", "org", "url")}
    compact = lambda s: re.sub(r"\s+", "", s)
    terms = list(dict.fromkeys(evidence + [q for q in quotes if not any(q in e for e in evidence)]))
    facts.update(terms=compact("\n".join(terms)), activity=compact("\n".join(activity)), closed=closed,
                 constraints=compact("\n".join(l for l in lines if RESTRICTION.search(l))))
    return dict(fields=fields, proof=proof, eligibility=quotes or list(dict.fromkeys(evidence))[:6],
                deadlineOnly=deadline_only,
                activity=activity[:4], flags=flags, closed=closed, version=signature(facts))
