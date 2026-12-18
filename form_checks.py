"""Scoring only. Never import test expectations into the extraction path."""


def checks(draft, first, *, final=False):
    fields = {
        "title": draft["title"] == first["title"],
        "org": draft["org"] == first["org"],
        "deadline": first["end"][:-4] in draft["deadline_quote"],
        "eligibility": "재학생" in draft["eligibility_quote"]
        and draft["rules"] == ["undergraduate"],
        "docs": sorted(draft["docs"]) == sorted(first["docs"][:2]),
        "topic": "ai_agent" in draft["topics"],
    }
    if final:
        fields["deadline"] &= draft["deadline_info"]["value"] == first["deadline"]
    return fields


def report(source, draft, first):
    """Compare the grounded model alone against the final service. Keep the old six criteria."""
    final = {key: value for key, value in draft.items() if key != "diagnostics"}
    return {
        "source": source,
        "model_raw": draft["diagnostics"]["raw"],
        "validated": draft["diagnostics"]["validated"],
        "model_checks": checks(draft["diagnostics"]["validated"], first),
        "draft": final,
        "checks": checks(final, first, final=True),
    }
