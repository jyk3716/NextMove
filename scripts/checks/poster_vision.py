"""E39 single-attempt comparison on local public poster bytes."""
import argparse
from datetime import datetime, timezone
from hashlib import sha256
import json
from pathlib import Path
from time import monotonic
from zipfile import ZipFile

from scripts.checks.coverage import CACHE
from service import poster_vision as vision, public_media

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "evaluation/results/e39"
REF = ROOT / "evaluation/reference/e38.json"


def digest(data):
    return sha256(data).hexdigest()


def signature(value):
    return digest(json.dumps(value, sort_keys=True).encode())


def samples(path):
    if digest(path.read_bytes()) != CACHE:
        raise ValueError("archive mismatch")
    truth = json.loads(REF.read_text(encoding="utf8"))["ocr"]
    found = {}
    with ZipFile(path) as z:
        for info in z.infolist():
            if info.file_size <= public_media.MAX_BYTES:
                raw = z.read(info)
                key = digest(raw)[:16]
                if key in truth:
                    found[key] = raw
    if len(found) != 6 or sum(map(len, truth.values())) != 24:
        raise ValueError("incomplete E38 set")
    return [(key, found[key]) for key in truth]


def installed(model, port):
    tags = vision.request("tags", port=port, timeout=10)["models"]
    return next((m["digest"] for m in tags if m["name"] == model), None)


def write(path, data):
    with path.open("x", encoding="utf8") as stream:
        json.dump(data, stream, ensure_ascii=False, indent=2)


def run(path, model, port):
    items = samples(path)
    local = model == "ocr"
    version = "Windows" if local else vision.request("version", port=port)["version"]
    tag = "windows" if local else installed(model, port)
    if not local and (not tag or version != "0.40.24" or "vision" not in
                      vision.request("show", {"model":model}, port=port)["capabilities"]):
        raise ValueError("model unavailable")
    folder = OUT / model.replace(":", "-")
    folder.mkdir(parents=True, exist_ok=True)
    code = Path(public_media.__file__ if local else vision.__file__).read_bytes()
    if local:
        code += Path(public_media.__file__).with_name("poster_ocr.ps1").read_bytes()
    fixed = dict(model=model, tag=tag, version=version, experiment="E39", archive=CACHE, engine=digest(code),
                 reference=digest(REF.read_bytes()), runner=digest(Path(__file__).read_bytes()))
    meta = folder/"metadata.json"
    if not meta.exists():
        write(meta, fixed)
    if json.loads(meta.read_text(encoding="utf8")) != fixed:
        raise ValueError("inputs changed")
    for key, raw in items:
        dest = folder/(key+".json")
        if dest.exists():
            continue
        if not local and installed(model, port) != tag:
            raise ValueError("model changed")
        data = None if local else vision.payload(raw, model)
        row = dict(key=key, image=digest(raw), request=signature(data), config=signature(fixed),
                   started=datetime.now(timezone.utc).isoformat())
        write(folder/(key+".attempt"), row)
        print("start", model, key, row["started"], flush=True)
        start = monotonic()
        try:
            if local:
                row["text"] = public_media.ocr(raw)
            else:
                result = vision.request("chat", data, port=port)
                row["response"] = result
                row["text"] = vision.content(result, model)
            row["ok"] = True
        except (OSError, ValueError, KeyError, TypeError, AttributeError, vision.http.client.HTTPException) as exc:
            row.update(ok=False, error=str(exc)[:300])
        row["seconds"] = round(monotonic()-start, 3)
        write(dest, row)
        print("end", key, row["seconds"], row.get("error", "ok"), flush=True)
        if not row["ok"] and ("memory" in row["error"].lower() or "timed out" in row["error"].lower()):
            break


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("archive", type=Path)
    parser.add_argument("model", choices=("ocr", *vision.MODELS))
    parser.add_argument("--port", type=int, default=11434)
    args = parser.parse_args()
    run(args.archive, args.model, args.port)
