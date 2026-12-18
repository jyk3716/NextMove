"""Summarize exceptions without recording request bodies, exception text or headers."""

import re
from .policy import InvalidAssessment

STATUS_NAMES = {
    "INTERNAL",
    "UNAVAILABLE",
    "DEADLINE_EXCEEDED",
    "RESOURCE_EXHAUSTED",
    "INVALID_ARGUMENT",
    "NOT_FOUND",
    "PERMISSION_DENIED",
    "UNAUTHENTICATED",
    "UNKNOWN",
}
BY_HTTP = {
    400: "REQUEST",
    401: "AUTH",
    402: "BILLING",
    403: "AUTH",
    404: "MODEL",
    408: "NETWORK",
    422: "REQUEST",
    429: "QUOTA",
    500: "SERVER",
    502: "SERVER",
    503: "SERVER",
    504: "SERVER",
}


def detail(exc):
    code = None
    status = None
    err = exc
    for _ in range(5):
        if err is None:
            break
        for attr in ("status_code", "code"):
            value = getattr(err, attr, None)
            if str(value).isdigit() and 400 <= int(value) <= 599:
                code = int(value)
                break
        tag = str(getattr(err, "status", "")).upper()
        if tag in STATUS_NAMES:
            status = tag
        if code:
            break
        err = err.__cause__ or err.__context__
    return dict(http_status=code, provider_status=status, kind=type(exc).__name__)


def categorize(exc):
    if isinstance(exc, KeyboardInterrupt):
        return "CANCEL"
    if isinstance(exc, InvalidAssessment):
        return "VALIDATION"
    d = detail(exc)
    if d["http_status"] is not None:
        return BY_HTTP.get(d["http_status"], "UNKNOWN")
    if isinstance(exc, (ConnectionError, TimeoutError)):
        return "NETWORK"
    s = re.sub(r"\d{4,}", "", str(exc).lower() + " " + type(exc).__name__.lower())
    for code, keys in (
        ("BUDGET", ("limit_reached", "recursionlimit", "recursion limit")),
        (
            "QUOTA",
            ("429", "resource_exhausted", "quota", "rate limit", "ratelimiterror"),
        ),
        (
            "AUTH",
            (
                "401",
                "403",
                "api_key_invalid",
                "api key not valid",
                "permission_denied",
                "unauthenticated",
                "authenticationerror",
                "permissiondeniederror",
            ),
        ),
        ("MODEL", ("404", "not_found", "not found")),
        ("BILLING", ("402", "payment required")),
        ("REQUEST", ("400", "invalid_argument")),
        ("NETWORK", ("timeout", "connect", "network", "proxy", "ssl", "dns")),
        ("SERVER", ("500", "502", "503", "504", "unavailable", "googleapierror")),
    ):
        if any(k in s for k in keys):
            return code
    return "UNKNOWN"
