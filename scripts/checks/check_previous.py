"""Replay saved post-validation fields only. Does not contact Ollama or inspect personal DB."""

from datetime import datetime
import json
import sys
from service.agent import finalize
from service.board import ROOT, starter
from scripts.checks.form_checks import checks


def replay(data):
    if data["version"] != "0.4.0":
        raise ValueError("0.4.0 결과를 선택하세요.")
    form = data["form"]
    first = starter("demo", datetime.fromisoformat(data["started"]))["items"][0]
    draft = form["draft"]
    before = checks(draft, first)
    if before != form["checks"]:
        raise ValueError("기존 채점 결과를 재현할 수 없습니다.")
    result = finalize(form["source"], draft)
    # 0.4.0 did not retain the pre-validation quote.
    result["deadline_info"]["model_status"] = "unavailable_in_040"
    after = checks(result, first, final=True)
    return {
        "mode": "v040_validated_replay",
        "new_model_calls": 0,
        "before": before,
        "after": after,
        "deadline_before": draft["deadline_quote"],
        "deadline_after": result["deadline_info"],
    }


def main():
    from pathlib import Path

    files = sorted((ROOT.parent / "NextMove-040" / "runs_local").glob("SERVICE_*.json"))
    if not files and len(sys.argv) < 2:
        print(
            "NextMove-040/runs_local에서 결과를 찾지 못했어요. 기존 JSON 파일을 scripts/checks/CHECK_040.cmd 위로 끌어 놓으세요."
        )
        return 1
    path = Path(sys.argv[1]) if len(sys.argv) > 1 else files[-1]
    try:
        result = replay(json.loads(path.read_text(encoding="utf-8-sig")))
    except (KeyError, TypeError, ValueError, OSError) as exc:
        print("v0.4.0 SERVICE 결과를 확인하세요.", type(exc).__name__)
        return 1
    print("저장된 초안 재생 · 새 모델 호출 없음 · 실측 점수와 분리", path.name)
    print(
        "기존",
        sum(result["before"].values()),
        "/ 6 → 재생",
        sum(result["after"].values()),
        "/ 6",
    )
    print(
        "마감",
        repr(result["deadline_before"]),
        "→",
        result["deadline_after"]["value"] or "수동 확인",
    )
    print("기존 파일에는 모델이 대조 전에 반환한 마감 원문이 없습니다.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
