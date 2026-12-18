"""Evaluation helpers. Only fixed synthetic examples are written by the CLI tools."""

import hashlib
import json
import secrets

from service.board import ROOT, clock


def signature(obj):
    return hashlib.sha256(
        json.dumps(obj, ensure_ascii=False, separators=(",", ":")).encode()
    ).hexdigest()


def output_path(prefix):
    folder = ROOT / "runs_local"
    folder.mkdir(exist_ok=True)
    return folder / f"{prefix}_{clock():%Y%m%d_%H%M%S}_{secrets.token_hex(4)}.json"


def save(path, data):
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(path)


def latest():
    """Only permit the four generated report types. Never accept client paths."""
    import re

    folder = ROOT / "runs_local"
    if not folder.is_dir() or folder.is_symlink():
        return []
    files = {}
    for path in folder.glob("*.json"):
        m = re.fullmatch(
            r"(SERVICE|CLOCK_MIN|CLOCK_SEC|PLAN)_\d{8}_\d{6}_[a-f0-9]{8}\.json",
            path.name,
        )
        if (
            m
            and not path.is_symlink()
            and path.is_file()
            and path.stat().st_size <= 500000
        ) and (
            m[1] not in files
            or path.stat().st_mtime_ns > files[m[1]].stat().st_mtime_ns
        ):
            files[m[1]] = path
    reports = []
    for path in files.values():
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            if isinstance(data, dict) and data.get("version") in ("0.4.2", "0.4.4", "0.4.5", "0.4.6"):
                reports.append({"name": path.name, "data": data})
        except (OSError, ValueError):
            continue
    return sorted(
        reports, key=lambda r: str(r["data"].get("started", "")), reverse=True
    )
