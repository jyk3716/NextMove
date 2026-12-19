"""Evaluate supplied plain text from public event and rules pages, without network access."""
import argparse
import json
from datetime import datetime
from hashlib import sha256
from pathlib import Path

from scripts.checks.coverage import score
from scripts.checks.network import check
from service import linked, scout


def evaluate(urls, labels, pages):
    now = datetime.fromisoformat("2026-12-19T13:21:14+09:00")
    rows, gold, hashes = [], [], {}
    for url, label in zip(urls, labels, strict=True):
        host = url.split("/")[2]
        key = scout.identity(url)
        gold.append(dict(key=key, label=label, title=host))
        lead = dict(site="dev", title=host, org="검증 표본", source="외부 URL", url=url, official=False)
        found, _ = linked.enrich([lead], [], rendered=pages)
        rows.extend(found)
        for path in linked.routes(url):
            hashes[path] = sha256(pages[path].encode()).hexdigest() if pages.get(path) else None

    run = check(now, lambda *_: (rows, [dict(site="dev", read=len(rows), found=len(rows),
                attempted=len(rows), details=sum(row["official"] for row in rows), status="ok")]))
    return dict(metrics=score(gold, run["cases"]), bodies=run["official"], repeat=run["repeat_alerts"],
                decisions={c["key"]: c["decision"] for c in run["cases"]},
                hashes=hashes)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("pages", type=Path, help="JSON mapping of public URL to visible text")
    pages = json.loads(parser.parse_args().pages.read_text(encoding="utf-8-sig"))
    ref = Path(__file__).resolve().parents[2] / "evaluation/reference"
    initial = json.loads((ref/"e38.json").read_text(encoding="utf8"))
    more = json.loads((ref/"e38-recheck.json").read_text(encoding="utf8"))
    print(json.dumps(dict(regression=evaluate(initial["holdout"], more["initial"], pages),
                          independent=evaluate(more["recheck"], ["yes", "no", "no"], pages)), indent=2))
