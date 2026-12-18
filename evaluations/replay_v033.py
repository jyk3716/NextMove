"""Replay the complete, single-pass v0.3.3 Qwen3 measurement locally. No inference."""

from contextlib import redirect_stdout
from io import StringIO
from unittest.mock import patch
from tempfile import TemporaryDirectory
from pathlib import Path
import sys
import json

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from nextmove.local_model import LocalChat, MODEL
from nextmove.grading import grade
from run_gemini import run, Meter, REPORT


def replay(source):
    version = source.get("version")
    if (
        source.get("model") != MODEL
        or version not in ("0.3.3", "0.3.4")
        or source.get("mode") != "ollama_live"
        or source["failed_attempts"]
    ):
        raise ValueError("단일 시도 v0.3.3 또는 v0.3.4 Qwen3 실측 파일이 필요합니다.")
    before = grade(source["events"], live=True)
    if len(source["events"]) != 12:
        raise ValueError("미완료 기록입니다.")
    models = [x for x in source["events"] if x["execution_mode"] == "deep_agents_live"]
    if len(models) != 9 or any(
        x["model_calls"] != 1 or len(x["submissions"]) != 1 for x in models
    ):
        raise ValueError("사례별 한 번의 모델 제안만 재생할 수 있습니다.")
    it = iter(models)

    def recorded(path, payload):
        record = next(it)
        data = json.loads(payload["messages"][1]["content"])
        if (
            path != "/api/chat"
            or data["현재 시각"] != record["event_time"]
            or data["지원 요건 대조"] != record["condition_checks"]
        ):
            raise ValueError("기록과 현재 시나리오의 순서 또는 조건이 다릅니다.")
        s = record["submissions"][0]
        content = {
            "rationale": s["rationale"],
            "proposed_action": s["action"],
            "checklist": s["checklist"],
        }
        return {
            "model": MODEL,
            "done": True,
            "message": {"content": json.dumps(content, ensure_ascii=False)},
        }

    with (
        TemporaryDirectory() as f,
        patch("nextmove.local_model.request", side_effect=recorded) as api,
        redirect_stdout(StringIO()),
    ):
        run(Path(f), LocalChat(digest=source["model_digest"]), Meter(0), test=True)
        result = json.loads((Path(f) / REPORT).read_text(encoding="utf8"))
    if api.call_count != 9 or result["completed"] != 12:
        raise ValueError("재생이 완료되지 않았습니다.")
    rows = {x["event_id"]: x for x in result["events"]}
    for old in source["events"]:
        x = rows[old["event_id"]]
        keys = ["decision", "reason", "notifications", "artifacts", "external_writes"]
        if x["execution_mode"] != "local_control":
            keys += ["fingerprint", "first_proposal", "profile_used", "artifact"]
            if version == "0.3.4":
                keys += ["user_summary", "delivered_checklist_source"]
            if (
                not x.get("user_summary")
                or x["assessment"]["rationale"] != old["assessment"]["rationale"]
            ):
                raise ValueError("설명 또는 원본 보존 검사 실패")
        else:
            keys += ["actions", "mock_writes"]
        if any(x[k] != old[k] for k in keys):
            raise ValueError("재생 차이 " + x["event_id"])
    return dict(
        mode="offline_replay_" + version.replace(".", ""),
        new_inferences=0,
        source_matches=sum(g["proposal_ok"] is True for g in before),
        flow_passes=result["flow_passes"],
        checklist_sources=result["delivered_checklist_sources"],
        previews={
            k: r["user_summary"] for k, r in sorted(rows.items()) if "user_summary" in r
        },
    )


if __name__ == "__main__":
    file = (
        Path(sys.argv[1])
        if len(sys.argv) > 1
        else Path(__file__).resolve().parents[2]
        / "NextMove-033"
        / "runs_local"
        / REPORT
    )
    print(
        json.dumps(
            replay(json.loads(file.read_text(encoding="utf-8-sig"))),
            ensure_ascii=False,
            indent=2,
        )
    )
