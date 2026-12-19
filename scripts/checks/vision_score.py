"""Verify the E39 local ledger and score without calling any models."""
import argparse
import json
from pathlib import Path
from statistics import median

from scripts.checks import poster_vision as experiment
from scripts.checks.poster_score import hits
from service import poster_vision as vision


def read(path):
    return json.loads(path.read_text(encoding="utf8"))


def verify(folder, model, items):
    meta = read(folder/"metadata.json")
    if (meta["experiment"] != "E39" or meta["model"] != model or meta["archive"] != experiment.CACHE
            or meta["reference"] != experiment.digest(experiment.REF.read_bytes())
            or meta["runner"] != experiment.digest(Path(experiment.__file__).read_bytes())):
        raise ValueError("metadata")
    local = model == "ocr"
    code = Path(experiment.public_media.__file__ if local else vision.__file__).read_bytes()
    if local:
        code += Path(experiment.public_media.__file__).with_name("poster_ocr.ps1").read_bytes()
    if meta["engine"] != experiment.digest(code):
        raise ValueError("engine")
    keys = {key for key, _ in items}
    attempts = {f.stem for f in folder.glob("*.attempt")}
    files = {f.stem for f in folder.glob("*.json")} - {"metadata"}
    if not files <= attempts <= keys:
        raise ValueError("unexpected key")
    rows = {}
    for key, raw in items:
        if key not in attempts:
            continue
        marker = read(folder/(key+".attempt"))
        data = None if local else vision.payload(raw, model)
        if (marker["key"] != key or marker["image"] != experiment.digest(raw)
                or marker["config"] != experiment.signature(meta) or marker["request"] != experiment.signature(data)):
            raise ValueError("invalid attempt")
        if key not in files:
            continue
        row = read(folder/(key+".json"))
        if any(row[field] != value for field, value in marker.items()) or row["seconds"] < 0:
            raise ValueError("mismatched attempt")
        if row["ok"]:
            if not local and vision.content(row["response"], model) != row["text"]:
                raise ValueError("mismatched transcription")
            rows[key] = row
    return rows, dict(attempts=len(attempts), complete=len(rows)==len(keys), successful=len(rows),
                      tag=meta["tag"], engine=meta["engine"], runner=meta["runner"], version=meta["version"])


def compare(archive, root=experiment.OUT):
    items = experiment.samples(archive)
    words = read(experiment.REF)["ocr"]
    baseline = {}
    report = {}
    for model in ("ocr", *vision.MODELS):
        folder = root / model.replace(":", "-")
        if not folder.exists():
            continue
        rows, info = verify(folder, model, items)
        report[model] = info
        if model == "ocr":
            if not info["complete"]:
                raise ValueError("incomplete baseline")
            baseline = rows
        scores = {}
        for key, row in rows.items():
            text = row["text"]
            ocr = baseline[key]["text"]
            matches = [hits([w], text) for w in words[key]]
            combined = [max(n, hits([w], ocr)) for n,w in zip(matches, words[key])]
            scores[key] = dict(hits=sum(matches), union=sum(combined), seconds=row["seconds"],
                               request=row["request"], output=experiment.digest(text.encode()))
        info["rows"] = scores
        if info["complete"]:
            seconds = [s["seconds"] for s in scores.values()]
            info.update(hits=sum(s["hits"] for s in scores.values()), union=sum(s["union"] for s in scores.values()),
                        total=round(sum(seconds),3), median=round(median(seconds),3))
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("archive", type=Path)
    print(json.dumps(compare(parser.parse_args().archive), indent=2))
