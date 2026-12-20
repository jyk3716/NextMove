"""Registration labels and board time evidence. Keep event and poster dates separate."""
from datetime import datetime, timedelta
import re
from service import deadlines


JOINT = re.compile(deadlines.BULLET + r"(?:\[\s*)?(?:참가\s*)?(?:신청|접수|등록)\s*"
                   r"(?:및|과|와|[·ㆍ&/+,])\s*팀\s*(?:빌딩|구성)\s*(?:기간|기한|마감(?:일시|일)?)"
                   r"(?:\s*\])?\s*[:：]?\s*(.*)$")
ORGANIZER = re.compile(deadlines.BULLET + r"(?:참가자\s*모집(?:\s*기간)?|접수\s*방법)"
                       r"(?:\s*[:：]\s*|\s+|$)(.*)$")


def edition_heading(body):
    """A year-prefixed title following a sign-up link is not another period."""
    return re.match(r"^20\d\d\s*년?\s+[A-Za-z가-힣]", body)


def organizer_range(body, title):
    """Only supplement a year shared by both titles and corroborated by both weekdays."""
    raw = re.sub(r"\s*/\s*(?:공모전\s*)?홈페이지\s*접수\s*$", "", full_years(body))
    parts = deadlines.RANGE.split(raw)
    if len(parts) != 2:
        raise ValueError
    first, last = map(deadlines.POINT.fullmatch, parts)
    if not first or not last:
        raise ValueError
    if not first["year"]:
        years = set(re.findall(r"(?<!\d)20\d\d(?!\d)", title))
        if len(years) != 1 or last["year"] or not (first["weekday"] and last["weekday"]):
            raise ValueError
        raw = years.pop() + "년 " + raw
    return raw


def printed_period(raw, title):
    """Display only. Require the title edition AND matching weekdays for abbreviated dates."""
    raw = re.sub(r"(?<=까지)\s+(?:온라인\s*)?(?:참가\s*)?신청서\s*제출[.]?$", "", raw)
    years = set(re.findall(r"(?<!\d)20\d\d(?!\d)", title))
    if len(years) != 1 or not re.search(r"까지|[~∼～]", raw):
        return raw
    parts = deadlines.RANGE.split(raw)
    points = [deadlines.POINT.fullmatch(part) for part in parts if part]
    if not points or not all(m and not m["year"] and m["weekday"] for m in points):
        return raw
    year = years.pop()
    for part in parts:
        if part:
            deadlines.point(part, int(year), start=True)
    return year + "년 " + raw.lstrip("~∼～ ")


def full_years(body):
    """Only expand explicit Korean years, never a bare month/day pair."""
    return re.sub(r"(?<!\d)['’]?(\d{2})(?=\s*년\s*\d{1,2}\s*월\s*\d{1,2}\s*일)", r"20\1", body)


MIDNIGHT = re.compile(r"(?:밤\s*12|(?<!\d)24)\s*(?:시(?!간)(?:\s*00?\s*분)?|:\s*00)")
END_OF_DAY = re.compile(r"(?P<date>" + deadlines.DATE + r")\s*" + MIDNIGHT.pattern + r"\s*" + deadlines.ZONE
                        + r"\s*(?:까지|마감)?\s*\.?", re.I)


def registration_time(raw):
    """Validate the printed date and weekday before rolling its end into the next day."""
    parts = deadlines.RANGE.split(raw)
    end = END_OF_DAY.fullmatch(parts[-1].strip())
    if not end:
        return deadlines.parse_line(raw)
    if len(parts) > 2 or deadlines.FOREIGN.search(raw):
        raise ValueError
    start = deadlines.point(parts[0], start=True) if len(parts) == 2 and parts[0] else None
    day = deadlines.point(end["date"], start.year if start else None, start=True)
    if start and day.date() < start.date():
        raise ValueError
    return day + timedelta(days=1)


def repeats_midnight(raw, cutoff):
    """A short timeline entry may corroborate a full deadline, never supply its year."""
    day = cutoff - timedelta(days=1)
    end = END_OF_DAY.fullmatch(raw)
    if end:
        raw = end["date"]
    if not re.fullmatch(deadlines.DATE, raw):
        return False
    try:
        return deadlines.point(raw, day.year, start=True) == day
    except ValueError:
        return False


def legacy_month(card, body):
    """Older directory entries were collected in or before their end month.

    For a listing-only card accept the collection month only when both original
    weekdays and the full date range agree. A detail refresh can change checked.
    """
    if (card.get("site") != "dev" or card.get("official") or card.get("manual")
            or card.get("links") or not card.get("checked") or card.get("ambiguousMonth")):
        return ""
    parts = deadlines.RANGE.split(body)
    if len(parts) != 2:
        return ""
    start, end = map(deadlines.POINT.fullmatch, parts)
    if not all(m and m["weekday"] and not m["year"] for m in (start, end)):
        return ""
    try:
        checked = datetime.fromisoformat(card["checked"])
        if checked.month != int(end["month"]):
            return ""
        first = deadlines.point(parts[0], checked.year - (int(start["month"]) > checked.month), start=True)
        last = deadlines.point(parts[1], checked.year, start=True)
        if first <= last:
            return checked.strftime("%Y-%m")
    except ValueError:
        pass
    return ""


EVENT = re.compile(r"^(?:시행|행사|대회|교육|활동)?\s*(?:일시|일자|날짜|개최일)\s*[:：]?\s*(.*)")
CHANGE = re.compile(r"연기|연장|변경|추후|재공지|미정|예정일|잠정|별도\s*공지|추가\s*모집|상시|수시\s*접수|매주|격주|매월|매년|회차별")
ROLLING = re.compile(r"^(?:(?:모집|접수|신청|지원)\s*(?:기간|기한)?\s*[:：]\s*)?상시\s*(?:모집|접수|신청|지원)?\s*[.!]?$")
EARLY = re.compile(r"(?:^|^.{1,70}\s)(?:사전\s*(?:등록|신청|접수)|참가\s*등록|지원서\s*접수)"
                   r"\s*(?:기간|기한|마감일?|일시)?\s*[:：]?\s*\(?\s*((?:[~∼～]|20\d\d|\d{1,2}[./월]).*)$")
DATE_HINT = re.compile(r"(?:20\d{2}[./년-]\s*|['’]?\d{2}[./-])?\d{1,2}[./월-]\s*\d{1,2}|"
                       r"\d{2}\.\d{4}\s*[-~]\s*\d{2}\.\d{2}")


def event_dates(lines):
    """Return the unique dated event interval only, respecting explicit weekday and year."""
    body = "\n".join(lines)
    if CHANGE.search(body) or re.search(r"\b(?:UTC|GMT|P[DS]T|E[DS]T|JST|CET)\b|현지\s*시간", body, re.I):
        return None
    windows = set()
    for i, line in enumerate(lines):
        m = EVENT.match(line)
        if not m:
            continue
        span = m[1] or (lines[i+1] if i+1 < len(lines) else "")
        if not span[:1].isdigit():
            continue
        parts = deadlines.RANGE.split(span)
        try:
            first = deadlines.point(parts[0], start=True)
            last = first
            if len(parts) > 2:
                return None
            if len(parts) == 2:
                if not parts[1]:
                    # A single event time such as "17:00 ~" has no known closing time.
                    if not re.search(r"\d:\d\d", parts[0]) or (i+1 < len(lines) and re.match(r"\d+[./월년]", lines[i+1])):
                        return None
                elif re.fullmatch(r"\d{1,2}:\d{2}", parts[1]):
                    last = deadlines.point(first.date().isoformat() + " " + parts[1])
                else:
                    last = deadlines.point(parts[1], first.year, start=True)
            if first > last:
                return None
            windows.add((first.date(), last.date()))
        except ValueError:
            return None
    return windows.pop() if len(windows) == 1 else None


def event_label(window, activity, month):
    """Compact display only. Never use this string for expiry or calendar writes."""
    if window:
        first, last = window
        start, end = (first.month, first.day), (last.month, last.day)
    else:
        parts = deadlines.RANGE.split(EVENT.sub(r"\1", activity))
        if not activity or len(parts) > 2:
            return ""
        if len(parts) == 2 and re.fullmatch(r"(?:[01]?\d|2[0-3]):[0-5]\d", parts[1]):
            parts.pop()
        dates = []
        try:
            for part in parts:
                match = deadlines.POINT.fullmatch(part)
                if not match:
                    return ""
                if match["year"] or month:
                    day = deadlines.point(part, int(month[:4]) if month else None, start=True)
                    dates.append((day.month, day.day))
                else:
                    # Legacy rows may only have month/day. Validate against a leap calendar.
                    day = datetime(2000, int(match["month"]), int(match["day"]))
                    dates.append((day.month, day.day))
        except ValueError:
            return ""
        start, end = dates[0], dates[-1]
    label = f"{start[0]}월 {start[1]}일"
    if start != end:
        label += "~" + (f"{end[0]}월 " if end[0] != start[0] else "") + f"{end[1]}일"
    return label


SCHEDULE = re.compile(
    r"^(?:(?:행사|대회|해커톤|교육|활동|근무|본선|진행)\s*(?:일시|일자|날짜|기간|일정|일)|"
    r"일시|개최일)\s*[:：]?\s*(.*)$")


def schedule_text(lines, activity=""):
    """Date row only. Linked activity may also contain eligibility prose without a date."""
    candidates = []
    for i, line in enumerate(lines):
        match = SCHEDULE.match(line)
        if match:
            value = match[1] or (lines[i+1] if i+1 < len(lines) else "")
            candidates.append(value)
    if activity:
        candidates.append(SCHEDULE.sub(r"\1", activity))
    for text in candidates:
        if (not DATE_HINT.match(text) or len(text) > 135 or
                re.search(r"접수|신청|제출|마감|예시|취소|연기|변경|https?://|@", text)):
            continue
        parts = deadlines.RANGE.split(text)
        points = [deadlines.POINT.fullmatch(p) for p in parts]
        if len(points) > 2 or not all(points) or deadlines.FOREIGN.search(text) or re.search(r"KST|한국\s*시간", text, re.I):
            return text
        first = points[0]
        labels = []
        for point in points:
            # Keep explicit years, and avoid repeating the day in a same-day time range.
            year = point["year"] if not labels or first["year"] != point["year"] else None
            date = (f"{year}년 " if year else "") + f'{int(point["month"])}월 {int(point["day"])}일'
            if point["weekday"]:
                date += f'({point["weekday"]})'
            clock = ""
            if point["hour"]:
                minute = int(point["minute"] or point["ko"] or 0)
                clock = (point["period"] + " " if point["period"] else "") + f'{int(point["hour"]):02d}:{minute:02d}'
            if (labels and clock and first["hour"] and point["year"] in (None, first["year"])
                    and all(int(first[k]) == int(point[k]) for k in ("month", "day"))):
                date = ""
            labels.append((date + " " + clock).strip())
        return " ~ ".join(labels)
    if match := re.match(r"(최종 발표(?: 및 시상식)?)\((20\d\d)\.(\d{1,2})\.(\d{1,2})\)", activity):
        return f"{match[2]}년 {int(match[3])}월 {int(match[4])}일 · {match[1]}"
    if match := re.match(r"(20\d\d년 \d{1,2}월)부터 (\d{1,2}월)까지 진행되는 인턴십", activity):
        return f"{match[1]} ~ {match[2]} · 인턴십"
    return next((re.sub(r"^개막\s*", "개막 ", l) for l in lines
                 if re.fullmatch(r"개막\s*\d{1,2}월\s*\d{1,2}일(?:,?\s*\d{1,2}:\d\d)?", l)), "")


def with_event_year(raw, window):
    """Accept only an unambiguous closing day in the event's own month."""
    if re.search(r"20\d\d[./년-]", raw):
        return raw
    if not window:
        raise ValueError
    raw = re.sub(r"^[~∼～]\s*", "", raw)
    raw = str(window[0].year) + "/" + raw
    candidate = deadlines.point(raw, start=True).date()
    if candidate.month != window[0].month or candidate > window[0]:
        raise ValueError
    return raw


def early_registration(lines, window, parse):
    values = {}
    for line in lines:
        m = EARLY.fullmatch(line)
        if not m:
            continue
        raw = m[1]
        if raw.endswith(")") and line.count("(") > raw.count("("):
            raw = raw[:-1].strip()
        try:
            value = parse(with_event_year(raw, window))
        except ValueError:
            return "", line, "사전 접수 확인"
        values[value] = line
    if not values:
        return None
    proof = " / ".join(values.values())[:240]
    if len(values) == 1:
        return next(iter(values)), proof, "원문"
    days = {x[:10] for x in values}
    if len(days) == 1:
        return days.pop(), proof, "항목별 시각 확인"
    return "", proof, "복수 기간 확인"


def poster_hint(card):
    """Extract short, untrusted snippets only. OCR may join the finals and entry dates."""
    if not card.get("poster"):
        return ""
    rows = card["fields"]["source"].partition("[포스터 OCR")[2].splitlines()
    for i, line in enumerate(rows):
        if re.search(r"신청|모집|접수|마감", line):
            for text in rows[i:i+4]:
                if re.search(r"일시|본선|발표|행사|학점|평점|성적|비용|만원", text):
                    break
                if re.search(r"(?<!\d)(?:0?[1-9]|1[0-2])[./월]\s*(?:0?[1-9]|[12]\d|3[01])(?!\d|중|초|말)", text):
                    return text[:100]
    for line in rows:
        if (re.search(r"\d{1,2}[./월]\s*\d{1,2}.{0,6}[~∼～-]\s*\d{1,2}[./월]\s*\d{1,2}", line)
                and not re.search(r"일시|본선|발표|행사", line)):
            return line[:100]
    return ""


def poster_range(title, hint):
    """Normalize a range only as a preview. Keep the original fragment alongside it."""
    years = set(re.findall(r"(?<!\d)20\d\d(?!\d)", title))
    if len(years) != 1:
        return ""
    year = years.pop()
    m = re.match(r"^(?:(20\d\d|\d\d)[./-])?(\d{1,2})[./월]\s*(\d{1,2})\.?([월화수목금토일])?"
                 r"\s*[-~∼～]\s*(\d{1,2})[./월]\s*(\d{1,2})\.?([월화수목금토일])?(?:\s|$)", hint)
    if not m:
        m = re.match(r"^(\d\d)\.(\d\d)(\d\d)()\s*-\s*(\d\d)\.(\d\d)()(?:\s|$)", hint)
    if not m or (m[1] and not year.endswith(m[1])):
        return ""
    try:
        def read(month, day, weekday):
            suffix = f"({weekday})" if weekday else ""
            return deadlines.point(f"{year}.{month}.{day}{suffix}", start=True).date()
        first = read(m[2], m[3], m[4])
        last = read(m[5], m[6], m[7])
    except ValueError:
        return ""
    return f"{first} ~ {last}" if first <= last else ""


def event_over(window, lines, today):
    if not window or window[1].isoformat() >= today:
        return False
    # A later stage, a new call or a post-event submission requires review.
    for line in lines:
        if re.search(r"(?:접수|신청|지원|제출|모집|기한|마감|본선|결선|행사|발표|일정|기간)", line) and not EVENT.match(line):
            if DATE_HINT.search(line) or re.search(r"마감|기한|종료\s*후", line):
                return False
    return True


def status(card, lines, value, source, window, today):
    if value or source != "마감 미확인":
        return source
    if card["official"] and any(ROLLING.fullmatch(l) for l in lines):
        return "상시 모집"
    if window and window[0].isoformat() >= today:
        return "행사일만 확인"
    if card.get("poster"):
        return "포스터 확인 필요"
    if card.get("applicationUrl"):
        return "신청 페이지 확인"
    return source
