"""Re-run Windows OCR on saved image bytes. Nothing is downloaded."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import zipfile

from service.public_media import MAX_BYTES, ocr


def hits(words, text):
    compact = "".join(text.split())
    return sum("".join(word.split()) in compact for word in words)


def score(path, reader=ocr):
    ref = Path(__file__).resolve().parents[2] / "evaluation/reference/e38.json"
    truth = json.loads(ref.read_text(encoding="utf8"))["ocr"]
    results = {}
    with zipfile.ZipFile(path) as archive:
        for info in archive.infolist():
            if info.file_size > MAX_BYTES:
                continue
            raw = archive.read(info)
            key = sha256(raw).hexdigest()[:16]
            if key in truth and key not in results:
                text = reader(raw)
                first = text.partition("[배율 변경 판독")[0]
                words = truth[key]
                results[key] = dict(total=len(words), primary=hits(words, first), merged=hits(words, text))
    if results.keys() != truth.keys():
        raise ValueError("E38 검증 포스터 누락")
    return results


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("archive", type=Path)
    print(json.dumps(score(parser.parse_args().archive), indent=2))
