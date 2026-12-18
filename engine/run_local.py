"""On-device evaluation, isolated from all Gemini runs."""

import sys
import json
import time
import logging
from run_gemini import ROOT, REPORT, run, show, Meter, dataset
from nextmove.local_model import LocalChat, MODEL, installed_digest


def main():
    print("NextMove v0.3.4 | Ollama 로컬 평가 |", MODEL)
    print(
        "Google API 키나 결제가 필요 없습니다. 이 실행기는 모델을 자동 다운로드하지 않습니다."
    )
    try:
        digest = installed_digest()
    except Exception:
        print(
            "PC에서 Ollama를 실행해 주세요. 설치 주소는 https://ollama.com/download/windows 입니다."
        )
        print("설치 후 PowerShell에서 ollama pull qwen3:4b 실행 → RUN_LOCAL.cmd 재실행")
        return 2
    if not digest:
        print(
            "PowerShell에서 ollama pull qwen3:4b 실행 후 RUN_LOCAL.cmd를 다시 열어 주세요."
        )
        return 2
    model = LocalChat(digest=digest)
    folder = ROOT / "runs_local"
    old = folder / REPORT
    if old.exists():
        prev = json.loads(old.read_text(encoding="utf8"))
        if (
            prev["completed"] == 12
            or any(
                "BLOCKED_NO_PRIOR_RECOMMENDATION" in g["issues"]
                for g in prev.get("grading", [])
            )
            or prev.get("data_hash") != dataset(MODEL, digest)[2]
            or prev["mode"] != "ollama_live"
        ):
            show(prev)
            if input("새로 평가하려면 NEW 입력, 종료하려면 Enter > ").strip() != "NEW":
                return 0
            old.rename(folder / ("previous-" + str(time.time_ns()) + ".json"))
    logging.disable(logging.CRITICAL)
    return run(folder, model, Meter(0))


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (Exception, KeyboardInterrupt) as exc:
        print(
            "로컬 실행이 중단됐습니다.",
            type(exc).__name__,
            "Ollama 실행 상태와 PC 여유 메모리를 확인하세요.",
        )
        sys.exit(2)
