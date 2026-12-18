"""Resolve explicitly labelled Korean application deadlines. No implicit current year/time."""

from datetime import datetime
import re

BULLET = (
    r"^[ \t\u00a0]*(?:[✔✓🔹🗓️•●◆◇○▶▷■□※*#·ㆍㅁ-]+|(?:[가-하]|\d{1,2})[.)])?[ \t\u00a0]*"
)
LABEL = re.compile(
    BULLET
    + r"(?:\[\s*)?(?P<label>(?:\d{1,2}차\s*)?(?:(?:(?:참가|온라인|서류|사전)\s*)?(?:신청|접수|모집|지원|제출)\s*(?:기간|기한|마감(?:일시|일|시각)?)|마감(?:일시|일|시각)?|지원서\s*접수(?:\s*기간)?|참가\s*신청))(?:\s*\])?(?=[ \t\u00a0:：~∼～]|$)\s*[:：]?\s*"
)
FOREIGN = re.compile(
    r"\b(?:UTC|GMT|P[DS]T|E[DS]T|C[DS]T|JST|CET|KST\s*[+-])\b|[+-]\d\d:?\d\d|\d:?[0-9]{2}Z\b|현지\s*시간|미국\s*시간",
    re.I,
)
DATE = (
    r"(?:(?P<year>20[0-9]{2}|2100)\s*[.년/\-]\s*)?"
    r"(?P<month>[0-9]{1,2})\s*[.월/\-]\s*(?P<day>[0-9]{1,2})(?:일|\.)?"
    r"(?:\s*\(\s*(?P<weekday>[월화수목금토일])(?:요일)?\s*\))?"
)
TIME = (
    r"(?P<period>오전|오후)?\s*(?P<hour>[0-9]{1,2})\s*"
    r"(?::\s*(?P<minute>[0-9]{2})|시(?:\s*(?P<ko>[0-9]{1,2})\s*분)?)"
)
ZONE = r"(?:\(?\s*(?:KST|한국\s*(?:표준)?\s*시간|한국시각)\s*\)?)?"
POINT = re.compile(
    r"\s*"
    + ZONE
    + r"\s*"
    + DATE
    + r"(?:(?:[T ]|(?<=[)일.]))"
    + TIME
    + r")?\s*"
    + ZONE
    + r"\s*(?:까지|마감)?\s*[.]?\s*",
    re.I,
)
RANGE = re.compile(r"\s*(?:[~∼～–—]|부터|\s-\s)\s*")
CAUTION = re.compile(r"선착순|조기\s*(?:종료|마감)|상시\s*(?:접수|모집)|예산\s*소진")
BLOCK = re.compile(
    r"연장\s*(?:예정|검토|공지)|일정\s*미정|마감\s*(?:취소|잠정|변경|연장)|마감일\s*(?:변경|연장)"
)
MESSAGES = {
    "missing": "신청 마감이 명시된 줄을 찾지 못했어요.",
    "ambiguous": "여러 마감이나 변경 안내가 있어요.",
    "timezone": "한국 시간인지 확인이 필요해요.",
    "incomplete": "마감 연도·날짜·시각을 모두 확인해 주세요.",
    "invalid": "잘못된 날짜, 요일 또는 시각이 있어요.",
    "unclear": "마감 형식을 확정할 수 없어요.",
}


def point(text, year=None, start=False):
    match = POINT.fullmatch(text)
    if not match:
        raise ValueError("unclear")
    g = match.groupdict()
    y = g["year"] or year
    if not y or (not start and not g["hour"]):
        raise ValueError("incomplete")
    h = int(g["hour"] or 0)
    if g["period"]:
        if not 1 <= h <= 12:
            raise ValueError("invalid")
        h = h % 12 + (12 if g["period"] == "오후" else 0)
    try:
        value = datetime(
            int(y), int(g["month"]), int(g["day"]), h, int(g["minute"] or g["ko"] or 0)
        )
    except ValueError as e:
        raise ValueError("invalid") from e
    if g["weekday"] and "월화수목금토일"[value.weekday()] != g["weekday"]:
        raise ValueError("invalid")
    return value


def parse_line(text):
    text = " ".join(text.split())
    if FOREIGN.search(text):
        raise ValueError("timezone")
    # Only consume a recognized suffix, leaving all unknown trailing text invalid.
    text = re.sub(r"까지\s*제출분에\s*한함$", "까지", text)
    text = re.sub(r"(?<=\)),\s*(?=\d{1,2}:)", " ", text)
    text = re.sub(r"(\d{1,2}:\d\d)시(?=\s*(?:까지)?$)", r"\1", text)
    text = re.sub(r"^공고일\s*(?=[~∼～])", "", text)
    duplicate = re.search(r"\(\s*(\d{1,2})\s*(?:시|:(\d{2}))\s*\)\s*(?:까지)?$", text)
    if duplicate:
        text = text[: duplicate.start()].rstrip()
        if not re.search(r"(?:오전|오후)\s*\d{1,2}\s*시(?:\s*\d{1,2}\s*분)?$", text):
            raise ValueError("unclear")
    parts = RANGE.split(text)
    if len(parts) > 2:
        raise ValueError("ambiguous")
    start = point(parts[0], start=True) if len(parts) == 2 and parts[0] else None
    end = point(parts[-1], start.year if start else None)
    if duplicate and (end.hour, end.minute) != (
        int(duplicate[1]),
        int(duplicate[2] or 0),
    ):
        raise ValueError("ambiguous")
    if start and end < start:
        raise ValueError("invalid")
    return end


def spans(source):
    lines = list(re.finditer(r"[^\r\n]+", source))
    for i, line in enumerate(lines):
        if len(line.group()) > 1200:
            if LABEL.match(line.group()[:300]):
                yield "", ""
            continue
        match = LABEL.match(line.group().rstrip())
        if not match:
            continue
        text = line.group()[match.end() :].strip()
        last = line
        if text in ("", "~", "∼", "～") and i + 1 < len(lines):
            last = lines[i + 1]
            text = re.sub(BULLET, "", last.group().strip()).strip()
        # A following range endpoint belongs to the same evidence span.
        nxt = i + (2 if last is not line else 1)
        if nxt < len(lines) and re.match(r"^\s*(?:[-–—~∼～])\s*\d", lines[nxt].group()):
            last = lines[nxt]
            text += " " + last.group().strip()
        yield source[line.start() + match.start("label") : last.end()].strip(), text


def resolve(source, proposed=None, *, model=False):
    """Return evidence, form value, provenance and raw quote status separately."""
    out = {
        "value": "",
        "quote": "",
        "method": "manual",
        "reason": "missing",
        "model_status": "not_used",
        "warning": "",
    }
    raw = proposed.strip() if isinstance(proposed, str) else ""
    if model:
        out["model_status"] = (
            "invalid_type"
            if not isinstance(proposed, str)
            else "empty"
            if not raw
            else "too_long"
            if len(proposed) > 160
            else "not_in_source"
            if raw not in source
            else "not_verified"
        )

    def stop(code):
        out.update(reason=code, message=MESSAGES[code] + " 마감은 직접 입력하세요.")
        return out

    if re.search(
        r"(?:모든|기준|표기|현지)\s*(?:시간|시각|시간대)[^\n]{0,20}(?:UTC|GMT|PST|EST|JST)|(?:UTC|GMT|PST|EST|JST)\s*기준",
        source,
        re.I,
    ):
        return stop("timezone")
    if BLOCK.search(source):
        return stop("ambiguous")
    found = {}
    for quote, body in spans(source):
        try:
            end = parse_line(body)
        except ValueError as exc:
            return stop(str(exc))
        found.setdefault(end, quote)
    if not found:
        return stop("missing")
    if len(found) != 1:
        return stop("ambiguous")
    end, quote = next(iter(found.items()))
    out.update(
        value=end.strftime("%Y-%m-%dT%H:%M"),
        quote=quote,
        method="source",
        reason="unique",
    )
    if out["model_status"] == "not_verified":
        if raw in quote:
            try:
                parsed = parse_line(raw)
            except ValueError:
                parsed = None
            if raw == quote or parsed == end:
                out.update(model_status="accepted", method="model")
        if out["model_status"] != "accepted":
            out["model_status"] = "partial_or_unrelated"
    if CAUTION.search(source):
        out["warning"] = "조기 마감 가능성을 원문에서 확인하세요."
    out["message"] = (
        "AI 인용과 원문 마감이 일치해요."
        if out["method"] == "model"
        else "원문에서 마감을 보완했어요."
        if model
        else "원문에서 마감을 찾았어요."
    )
    return out
