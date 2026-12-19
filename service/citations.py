"""Current evidence gate. Only contiguous, verbatim source text leaves the service."""

import re

from service import condition_evidence as previous
from service import conditions, evidence_search

DOUBLE_QUOTES = str.maketrans({"“": '"', "”": '"'})
OPEN_SCHOOL = re.compile(
    r"전국\s*(?:의\s*)?(?:모든\s*)?대학(?:교)?(?:\(원\)|원)?\s*(?:생|에?\s*재학|에?\s*휴학)"
    r"|(?:소속\s*)?(?:대학교?|학교)\s*(?:에\s*관계없이|무관|제한\s*없)"
)
RESTRICTED = re.compile(
    r"본교|협약교|운영교|참여교|회원교|지정교|(?:협약|참여|지정|소속)\s*대학"
    r"|[가-힣]{1,14}대학교\s*(?:소속|학부|재학|휴학)"
)


def fold(text):
    return "".join(text.translate(DOUBLE_QUOTES).split())


INSTRUCTIONS = {
    fold(sentence) for sentence in re.split(r"\n|(?<=[.!?])\s+", evidence_search.PROMPT)
}


def locate(source, quote):
    """Require a single match across all lines, including overlapping occurrences."""
    needle = fold(quote)
    if not needle or len(quote.splitlines()) != 1:
        return None, "not_in_source"
    match = None
    for line in source.splitlines():
        compact = fold(line)
        start = compact.find(needle)
        if start < 0:
            continue
        if match is not None or compact.find(needle, start + 1) >= 0:
            return None, "ambiguous"
        indices = [i for i, ch in enumerate(line) if not ch.isspace()]
        left = indices[start]
        right = indices[start + len(needle) - 1] + 1
        match = line[left:right]
    if match is None:
        return None, "not_in_source"
    method = (
        "whitespace" if "".join(match.split()) == "".join(quote.split()) else "quotes"
    )
    return match, method


def numbers_intact(source, span, quote):
    # Never join separate numbers or let "3개월" match the tail of "13개월".
    if re.findall(r"\d+", quote) != re.findall(r"\d+", span):
        return False
    for line in source.splitlines():
        for hit in re.finditer(re.escape(span), line):
            before, after = line[: hit.start()], line[hit.end() :]
            if span[0].isdigit() and re.search(r"\d[.,]?$", before):
                continue
            if span[-1].isdigit() and re.match(r"[.,]?\d", after):
                continue
            return True
    return False


def open_school(sections, span):
    # Use source context even if the model omitted the nationwide qualifier.
    for text, optional in sections:
        if optional or not (span in text or text in span):
            continue
        if OPEN_SCHOOL.search(text) and not RESTRICTED.search(
            OPEN_SCHOOL.sub("", span)
        ):
            return True
    return False


def assess(source, sections, candidate):
    topic, quote, status = (candidate[k] for k in ("topic", "quote", "status"))
    if status == "invalid":
        return None, "none", status
    if quote.splitlines() != [quote] or len(quote) > 180:
        return None, "none", "invalid"
    if fold(quote) in INSTRUCTIONS:
        return None, "none", "instruction"
    span, method = (quote, "exact") if quote in source else locate(source, quote)
    if span is None:
        return None, "none", method
    if not numbers_intact(source, span, quote):
        return None, "none", "number_mismatch"
    # Repeat the original checks on the actual source slice, including length,
    # mandatory section, topical match and course context, before deduplication.
    status = previous.verify(source, sections, topic, span)
    if status == "accepted" and topic == "school_scope" and open_school(sections, span):
        status = "open_school"
    return span, method, status


def inspect(source, reply, *, model=previous.DEFAULT):
    original = previous.inspect(source, reply, model=model)
    sections = list(conditions.clauses(source))
    audit = []
    for row in original["audit"]:
        span, method, status = assess(source, sections, row)
        audit.append({**row, "span": span, "method": method, "status": status})
    hits = {}
    # A reconstructed candidate cannot displace a verified exact quotation.
    for row in sorted(audit, key=lambda row: row["method"] != "exact"):
        if row["status"] != "accepted":
            continue
        if row["topic"] in hits:
            row["status"] = "duplicate"
        else:
            hits[row["topic"]] = row["span"]
    return {
        "hits": hits,
        "audit": audit,
        "rejected": [a["status"] for a in audit if a["status"] != "accepted"],
    }


def search(source):
    from nextmove.local_model import request

    return inspect(source, request("/api/chat", evidence_search.payload(source)))
