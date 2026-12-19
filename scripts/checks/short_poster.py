"""E40. Independent short transcription of one previously selected long poster."""
import argparse
from datetime import datetime, timezone
from pathlib import Path
from time import monotonic

from scripts.checks import poster_vision as experiment
from scripts.checks.poster_score import hits
from scripts.checks.vision_score import read
from service import poster_vision as vision, short_poster

KEY = "58b3c74f2f0c63d5"
ROOT = experiment.OUT.parent/"e40"


def evaluate(archive, model, port, live=False):
    raw = dict(experiment.samples(archive))[KEY]
    request = short_poster.payload(raw, model)
    meta = read(experiment.OUT/model.replace(":", "-")/"metadata.json")
    row = dict(experiment="E40", key=KEY, model=model, tag=meta["tag"], version=meta["version"],
               image=experiment.digest(raw), request=experiment.signature(request),
               script=experiment.digest(Path(__file__).read_bytes()),
               engine=experiment.digest(Path(short_poster.__file__).read_bytes()+Path(vision.__file__).read_bytes()))
    folder = ROOT/model.replace(":", "-")
    dest = folder/"result.json"
    if not dest.exists() and live:
        if (experiment.installed(model, port) != meta["tag"]
                or vision.request("version",port=port)["version"] != meta["version"]):
            raise ValueError("model changed")
        folder.mkdir(parents=True, exist_ok=True)
        attempt = dict(row, started=datetime.now(timezone.utc).isoformat())
        experiment.write(folder/"attempt.json", attempt)
        print(attempt["started"], model, flush=True)
        start = monotonic()
        result = dict(attempt)
        try:
            result["response"] = vision.request("chat", request, port=port, timeout=420)
            vision.content(result["response"], model)
            result["ok"] = True
        except Exception as exc:
            result.update(ok=False, error=str(exc)[:300])
        result["seconds"] = round(monotonic()-start, 3)
        experiment.write(dest, result)
    marker, result = read(folder/"attempt.json"), read(dest)
    if any(marker.get(k) != v for k,v in row.items()) or any(result.get(k) != v for k,v in marker.items()):
        raise ValueError("attempt mismatch")
    summary = dict(row, seconds=result["seconds"], ok=result["ok"])
    if result["ok"]:
        text = vision.content(result["response"], model)
        summary.update(hits=hits(read(experiment.REF)["ocr"][KEY],text), output=experiment.digest(text.encode()))
    return summary


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("archive", type=Path)
    parser.add_argument("model", choices=vision.MODELS)
    parser.add_argument("--port", type=int, default=11434)
    parser.add_argument("--live", action="store_true")
    args = parser.parse_args()
    print(evaluate(args.archive, args.model, args.port, args.live))
