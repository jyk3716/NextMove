"""Compare two prompt variants in an isolated process using installed NextMove 0.4.1."""

import hashlib
import json
import sys
import subprocess
from datetime import datetime
from pathlib import Path
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
BASE = HERE.parent
APP = BASE / "NextMove-041"
CASES = {"백엔드 엔지니어 부트캠프": "DEFER", "자연어처리 연구 프로젝트": "RECOMMEND"}
DATES = ["2026-12-18T23:53:47+09:00", "2026-12-19T00:04:33+09:00"]
EXTRA = "\n설명에 변경 사항을 쓸 때 이력의 마감 변경과 프로필 변경을 각각 확인한다. 거짓인 변경은 언급하지 않는다. 미확인 항목은 공고에서 확인할 조건과 개인 이력을 구별한다."


def signature(x):
    return hashlib.sha256(
        json.dumps(x, ensure_ascii=False, sort_keys=True).encode()
    ).hexdigest()


def summarize(path):
    data = json.loads(path.read_text(encoding="utf-8-sig"))
    if data["version"] != "0.4.1":
        raise ValueError("0.4.1 SERVICE 파일을 선택하세요.")
    print(path.name, "| 기존 파일 조회 · 새 모델 호출 없음")
    old = BASE / "NextMove-040" / "runs_local" / "SERVICE_20261218_235347.json"
    if old.is_file():
        prior = json.loads(old.read_text(encoding="utf-8-sig"))
        if data.get("digest") and prior.get("digest"):
            print(
                "두 실행의 모델 해시",
                "일치" if data["digest"] == prior["digest"] else "다름",
            )
    for row in data["reviews"]:
        if row.get("model_match"):
            continue
        a = row.get("model") or {}
        print(
            "\n",
            row["title"],
            a.get("action", "미완료"),
            "→",
            row["policy"],
            "/ 기대",
            row["expected"],
        )
        print("모델 설명", a.get("rationale", "미확인"))
        print("검증된 근거", a.get("verified_message", row["reason"]))
    form = data["form"]
    print(
        "\n마감 원문",
        repr(
            next(
                (
                    x
                    for x in form.get("source", "").splitlines()
                    if x.startswith("마감")
                ),
                None,
            )
        ),
    )
    print("모델 인용", repr(form.get("model_raw", {}).get("deadline_quote")))
    meta = form.get("draft", {}).get("deadline_info", {})
    print(
        "대조 상태",
        meta.get("model_status"),
        "· 반영 방식",
        meta.get("method"),
        "· 최종",
        meta.get("value"),
    )


def run():
    sys.path.insert(0, str(APP))
    import agent
    from board import starter
    from nextmove import local_model

    digest = agent.available()
    if not digest:
        raise ValueError("Ollama와 qwen3:4b 연결을 확인하세요.")
    request = local_model.request
    rows = []
    path = HERE / ("COMPARE_" + datetime.now().strftime("%Y%m%d_%H%M%S_%f") + ".json")
    user_hashes = {}
    systems = {}
    report = {
        "mode": "controlled_prompt_comparison",
        "model": "qwen3:4b",
        "digest": digest,
        "scope": "2 selected demo cases, 2 fixed clocks, 2 instructions. Not a historical replay or a general benchmark.",
        "planned": 8,
        "rows": rows,
    }
    print("고정 시각 2개 × 가상 공고 2건 × 지시문 2종 · 최대 8회 · 개인 DB 사용 안 함")
    for day, iso in enumerate(DATES):
        instant = datetime.fromisoformat(iso)
        state = starter("demo", instant)
        for index, (title, expected) in enumerate(CASES.items()):
            item = next(x for x in state["items"] if x["title"] == title)
            if item["previous"] or item["decision"] != expected:
                raise ValueError("예시 조건이 달라 비교할 수 없습니다.")
            for variant in ["040", "041"] if (day + index) % 2 == 0 else ["041", "040"]:
                print(
                    f"{len(rows) + 1}/8  {iso[:10]}  {title}  지시문 {variant}",
                    flush=True,
                )
                if agent.available() != digest:
                    raise ValueError("모델 연결 또는 해시가 변경되어 중단합니다.")
                row = {
                    "clock": iso,
                    "title": title,
                    "deadline": item["end"],
                    "prompt": variant,
                    "expected": expected,
                    "policy": item["decision"],
                    "model_action": None,
                    "calls": 0,
                }

                def wrapped(endpoint, body):
                    if row["calls"] or endpoint != "/api/chat":
                        raise ValueError("추가 호출 차단")
                    msg = body["messages"][0]
                    if msg["content"].count(EXTRA) != 1:
                        raise ValueError("지시문 버전을 확인하세요.")
                    if variant == "040":
                        msg["content"] = msg["content"].replace(EXTRA, "", 1)
                    non_system = {**body, "messages": body["messages"][1:]}
                    common = signature(non_system)
                    if user_hashes.setdefault((title, iso), common) != common:
                        raise ValueError("비교 입력 불일치")
                    sh = signature(msg)
                    if systems.setdefault(variant, sh) != sh:
                        raise ValueError("지시문 불일치")
                    row.update(input_hash=common, system_hash=sh, calls=1)
                    return request(endpoint, body)

                try:
                    with (
                        patch.object(agent, "clock", return_value=instant),
                        patch.object(local_model, "request", wrapped),
                    ):
                        ans = agent.review(item, state["profile"], digest)
                    row.update(
                        model_action=ans["action"],
                        rationale=ans["rationale"],
                        match=ans["action"] == expected,
                    )
                except Exception as exc:
                    if not row["calls"]:
                        raise
                    row["error"] = type(exc).__name__
                rows.append(row)
                print(
                    "  제안",
                    row["model_action"] or "미완료",
                    "/ 기대",
                    expected,
                    flush=True,
                )
                path.write_text(
                    json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8"
                )
    for title in CASES:
        print("\n" + title)
        for iso in DATES:
            pair = {
                r["prompt"]: r["model_action"] or "미완료"
                for r in rows
                if r["clock"] == iso and r["title"] == title
            }
            print(iso[:10], "  040", pair["040"], "  041", pair["041"])
    print("결과", path)
    print("선별 사례 각 조건 1회입니다. 전체 정확도나 원인 확정에 사용하지 마세요.")
    return int(any(not r["model_action"] for r in rows))


def main():
    if sys.argv[1:2] == ["--run"]:
        return run()
    if sys.argv[1:2] == ["--read"]:
        paths = sorted((APP / "runs_local").glob("SERVICE_*.json"))
        if len(sys.argv) < 3 and not paths:
            raise ValueError("NextMove-041/runs_local 안에 SERVICE 파일이 없어요.")
        summarize(Path(sys.argv[2]) if len(sys.argv) > 2 else paths[-1])
        return 0
    if not (APP / "agent.py").exists():
        raise ValueError("NextMove-AB 폴더를 NextMove-041 옆에 두세요.")
    for folder in (
        "NextMove-041",
        "NextMove-040",
        "NextMove-034",
        "NextMove-032",
        "NextMove-033",
    ):
        exe = BASE / folder / ".runtime" / "Scripts" / "python.exe"
        if (
            exe.is_file()
            and subprocess.run(
                [str(exe), "-c", "import deepagents,langchain_core"],
                capture_output=True,
            ).returncode
            == 0
        ):
            print(folder, "Python 환경 사용", flush=True)
            return subprocess.call(
                [str(exe), "-B", "-X", "utf8", str(Path(__file__).resolve()), "--run"]
            )
    raise ValueError(
        "기존 Python 환경을 찾을 수 없어요. NextMove-041에서 START_NEXTMOVE.cmd를 먼저 실행하세요."
    )


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (ValueError, KeyError, TypeError, OSError, ImportError) as err:
        print("확인 필요", err)
        sys.exit(1)
