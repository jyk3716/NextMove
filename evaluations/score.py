"""Recompute grades locally, never transmit the report."""

import json, sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from run_gemini import show, summary

r = json.loads(Path(sys.argv[1]).read_text(encoding="utf8"))
if r["version"] not in ("0.3.0", "0.3.1", "0.3.2", "0.3.3", "0.3.4", "0.3.5"):
    raise SystemExit("v0.3.x report required")
if r["mode"] not in (
    "offline_local_test",
    "offline_adapter_test",
    "gemini_live",
    "ollama_live",
) or bool(r.get("model_digest")) != (
    r["mode"] in ("offline_local_test", "ollama_live")
):
    raise SystemExit("unexpected report mode")
show(
    summary(
        r["events"],
        r["failed_attempts"],
        r["data_hash"],
        r["mode"].startswith("offline_"),
        local_digest=r.get("model_digest"),
    )
)
