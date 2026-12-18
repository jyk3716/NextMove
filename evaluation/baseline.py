"""Pin the evaluator, the full engine distribution, and an independent dataset."""

import hashlib
import json
import secrets
import sys
import tempfile
import zipfile
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent
REFERENCE = ROOT / "reference"
RESULT = ROOT / "results"
RELEASE_PIN = "55f14e995226af1cc6a9e846980bb3de691f2cae550b839a1f3a5a6457f6fead"


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def read(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def save(path, obj):
    tmp = path.with_suffix(".part")
    tmp.write_bytes((json.dumps(obj, ensure_ascii=False, indent=2) + "\n").encode())
    tmp.replace(path)


def source(r):
    return "\n".join([r["title"], r["description"], r["excerpt"]])


def verified(path, expected):
    if digest(path) != expected:
        raise ValueError(f"기준 파일 변경 감지 · {path.name}")
    return path


release = read(verified(ROOT / "release.json", RELEASE_PIN))
META = {
    key: release[key]
    for key in (
        "version",
        "engine_version",
        "engine_sha256",
        "dataset_id",
        "dataset_version",
        "dataset_sha256",
    )
}
SHA = META["engine_sha256"]
ZIP = ROOT / f"NextMove-v{META['engine_version']}.zip"
DATA = ROOT / "datasets" / ("v" + META["dataset_version"])
LABEL = f"NextMove v{META['version']} · 평가 엔진 v{META['engine_version']} · 데이터셋 v{META['dataset_version']}"


def verify_dataset():
    manifest = read(verified(DATA / "manifest.json", META["dataset_sha256"]))
    if any(manifest[k] != META[k] for k in ("dataset_id", "dataset_version")):
        raise ValueError("데이터셋 식별자 또는 버전 불일치")
    for name, h in manifest["files"].items():
        verified(DATA / name, h)
    verified(REFERENCE / "browser.json", release["browser_sha256"])
    return manifest


def new_result(folder=RESULT):
    folder.mkdir(exist_ok=True, parents=True)
    now = datetime.now(timezone(timedelta(hours=9))).replace(microsecond=0)
    path = folder / f"EVAL_{now:%Y%m%d_%H%M%S}_{secrets.token_hex(4)}.json"
    return path, now.isoformat()


verified(ZIP, SHA)
verify_dataset()
temp = tempfile.TemporaryDirectory(prefix="nm042-")
with zipfile.ZipFile(ZIP) as z:
    z.extractall(temp.name)
APP = Path(temp.name) / "NextMove-042"
sys.path.insert(0, str(APP))
sys.dont_write_bytecode = True
