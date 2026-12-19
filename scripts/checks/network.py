"""Windows network comparison. No personal database, model call, or settings change."""
from argparse import ArgumentParser, Namespace
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from hashlib import sha256
import json
import os
from pathlib import Path
import socket
import ssl
from threading import Lock
from time import monotonic
from urllib.parse import urlsplit
from uuid import uuid4
from zipfile import ZipFile, ZIP_DEFLATED

from scripts.checks.web_discovery import run
from service import board, public_media, sources


def resolve(url):
    host = urlsplit(url).hostname
    try:
        socket.getaddrinfo(host, 443, type=socket.SOCK_STREAM)
        return dict(host=host, kind="ok")
    except OSError as exc:
        return sources.problem(exc, "dns", url)


def check(now, collector, confirm=(), *, sites=None):
    return run(Namespace(at=now.isoformat(), directory=None, plan=False, pages=None, previous=None,
                         graduation=f"{now.year+1}-08", adult="yes", confirm=confirm), collector=collector, sites=sites)


def snapshot(path, now):
    """Local public response cache only. Store hashed names, no headers or active files."""
    lock = Lock()
    with ZipFile(path, "x", ZIP_DEFLATED) as archive:
        archive.writestr("time", now.isoformat())
        archive.writestr("listing-order", "balanced-v1")
        archive.writestr("sites", json.dumps(list(sources.SITES)))

        def save(url, body):
            name = sha256(url.encode()).hexdigest()
            with lock:
                if name not in archive.namelist():
                    archive.writestr(name, body)
            return body

        def capture(url):
            try:
                return save(url, sources.download(url))
            except (ValueError, OSError) as exc:
                # Preserve diagnostics only. No Location, Retry-After header, exception text or URL.
                issue = sources.problem(exc, "capture", url)
                save("failure:" + url, json.dumps({k: v for k, v in issue.items() if k not in ("host", "stage")}))
                raise

        def supplement(kind, url):
            if kind == "poster":
                raw = save("image:" + url, public_media.image_bytes(url))
                return save("poster:" + url, public_media.ocr(raw))
            return save(kind + ":" + url, public_media.extra(kind, url))

        return check(now, lambda *a: sources.collect(*a, fetch=capture, extra=supplement))


def replay(path, confirm=()):
    with ZipFile(path) as archive:
        now = datetime.fromisoformat(archive.read("time").decode())
        sites = (json.loads(archive.read("sites")) if "sites" in archive.namelist() else list(sources.LEGACY_SITES))
        if not sites or len(set(sites)) != len(sites) or not set(sites) <= sources.SITES.keys():
            raise ValueError("unknown source set")

        # Earlier snapshots contain only the bodies selected in page order.
        balance = "listing-order" in archive.namelist()
        if balance and archive.read("listing-order") != b"balanced-v1":
            raise ValueError("unknown listing order")

        def cached(url):
            name = sha256(url.encode()).hexdigest()
            if name not in archive.namelist():
                failure = sha256(("failure:" + url).encode()).hexdigest()
                if failure in archive.namelist():
                    raise_failure(json.loads(archive.read(failure)))
                raise ValueError("재생 자료 없음")
            return archive.read(name).decode()

        result = check(now, lambda *a: sources.collect(*a, fetch=cached, pause=lambda _: None, balance=balance,
                       extra=lambda kind, url: cached(kind + ":" + url)), confirm, sites=sites)
        result.update(experiment="E37", mode="offline-html", hashes=dict(zip=sha256(path.read_bytes()).hexdigest()))
        return result


def raise_failure(info):
    """Recreate a bounded, typed failure without changing real network backoff."""
    kind, code = info.get("kind"), info.get("code")
    if kind == "policy":
        if code in (301, 302, 303, 307, 308) and info.get("redirect") in ("loop","origin","other_path","parameters"):
            raise sources.PolicyRedirect(code, info["redirect"])
        raise ValueError("수집 제한")
    if kind == "http" and type(code) is int and 100 <= code <= 599:
        if code == 429 and type(info.get("retrySeconds")) is int and 0 < info["retrySeconds"] <= 10**10:
            raise sources.Limited(info["retrySeconds"])
        raise ValueError(f"HTTP {code}")
    if kind == "timeout":
        raise TimeoutError()
    if kind == "dns":
        raise socket.gaierror(code if type(code) is int else None, "cached")
    if kind == "network":
        raise OSError(code if type(code) is int else None, "cached")
    if kind == "tls":
        raise ssl.SSLError("cached")
    raise ValueError("재생 응답 오류")


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--replay", type=Path)
    parser.add_argument("--confirm", action="append", default=[], help="Replay a yes answer for this exact URL")
    args = parser.parse_args()
    if args.replay:
        result = replay(args.replay, args.confirm)
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0 if result["complete"] else 2
    if args.confirm:
        parser.error("--confirm requires --replay")
    now = board.clock()
    started = monotonic()
    path = Path("evaluation/results") / f"web_check_{now:%Y%m%d_%H%M%S}_{uuid4().hex[:8]}.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    print("Report:", path, flush=True)
    with ThreadPoolExecutor(max_workers=4) as pool:
        dns = list(pool.map(resolve, [url for _, url in sources.SITES.values()]))
    for row in dns:
        print(row["host"], row["kind"], row.get("code", ""), flush=True)
    print("Checking public pages in a temporary board. This may take a few minutes.", flush=True)
    cache = path.with_suffix(".zip")
    result = snapshot(cache, now)
    result["hashes"]["zip"] = sha256(cache.read_bytes()).hexdigest()
    result.update(experiment="E37", dns=dns, sandbox_flag=os.getenv("CODEX_SANDBOX_NETWORK_DISABLED") == "1",
                  elapsed_seconds=round(monotonic() - started, 2), profile="sample-adult-student")
    path.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    for row in result["reports"]:
        print(row["site"], row["status"], row.get("issues", [])[:2])
    print("Unique:", result["unique"], "Official:", result["official"], "Recommendations:", len(result["recommended"]))
    print("Recommendation verified:", result["recommendation_verified"], "All sources OK:", result["all_sources_ok"])
    print("Full check:", "PASS" if result["complete"] else "INCOMPLETE", "\nSaved:", path)
    return 0 if result["complete"] else 2


if __name__ == "__main__":
    raise SystemExit(main())
