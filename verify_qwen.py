"""Opt-in, local-only smoke run on fictional notices. Never opens a personal database."""

import json
import time
import sys
from board import ROOT, clock, starter
from agent import available, review, extract
from form_checks import report


def main():
    now = clock()
    digest = available()
    if not digest:
        print("Ollama의 qwen3:4b 연결을 확인하세요. 실측을 시작하지 않았어요.")
        return 1
    state = starter("demo", now)
    expected = ["RECOMMEND", "DEFER", "RECOMMEND", "UPDATE", "SILENT", "RECOMMEND"]
    results = ROOT / "runs_local"
    results.mkdir(exist_ok=True)
    path = results / ("SERVICE_" + now.strftime("%Y%m%d_%H%M%S") + ".json")
    output = {
        "version": "0.4.1",
        "model": "qwen3:4b",
        "digest": digest,
        "started": now.isoformat(),
        "scope": "six fictional examples, plus one independent extraction",
        "reviews": [],
    }

    def write():
        path.write_text(
            json.dumps(output, ensure_ascii=False, indent=2), encoding="utf-8"
        )

    print(
        "NextMove 0.4.1 | 가상 공고 6건 + 독립 양식 추출 1건 | 개인 DB 사용 안 함",
        flush=True,
    )
    for n, (a, want) in enumerate(zip(state["items"], expected), 1):
        print(f"{n}/7  {a['title']}", flush=True)
        item = {
            "title": a["title"],
            "expected": want,
            "policy": a["decision"],
            "reason": a["reason"],
            "policy_match": a["decision"] == want,
            "model": None,
        }
        start = time.monotonic()
        try:
            answer = review(a, state["profile"], digest)
            item.update(model=answer, model_match=answer["action"] == want)
            print(
                f"  제안 {answer['action']} / 정책 {a['decision']} / 기대 {want}",
                flush=True,
            )
        except Exception as exc:
            item["error"] = type(exc).__name__
            print("  미완료", item["error"], flush=True)
        item["seconds"] = round(time.monotonic() - start, 2)
        output["reviews"].append(item)
        write()
    print("7/7  원문에서 지원 조건과 마감 추출", flush=True)
    first = state["items"][0]
    source = f"공고명: {first['title']}\n주최: {first['org']}\n지원 자격: 대학 재학생\n마감: {first['end']}\n제출물: 참가 신청서, 프로젝트 기획서 1쪽"
    try:
        draft = extract(source, diagnostics=True)
        form = output["form"] = report(source, draft, first)
        print(
            "  모델 인용 검증 후",
            sum(form["model_checks"].values()),
            "/ 6 · 서비스 최종",
            sum(form["checks"].values()),
            "/ 6",
        )
        for k, label in zip(
            form["checks"], ["제목", "기관", "마감", "자격", "제출물", "주제"]
        ):
            print(
                "   ",
                label,
                "모델",
                "PASS" if form["model_checks"][k] else "FAIL",
                "→ 최종",
                "PASS" if form["checks"][k] else "FAIL",
            )
        meta = draft["deadline_info"]
        print(
            "  마감 인용",
            meta["model_status"],
            "· 반영 방식",
            meta["method"],
            "· 최종",
            meta["value"] or "수동 확인",
        )
    except Exception as exc:
        output["form"] = {"error": type(exc).__name__}
        print("  양식 추출 미완료", type(exc).__name__)
    rows = output["reviews"]
    output["summary"] = {
        "planned": len(rows),
        "completed": sum(bool(x["model"]) for x in rows),
        "model_matches": sum(bool(x.get("model_match")) for x in rows),
        "policy_matches": sum(x["policy_match"] for x in rows),
    }
    stats = output["summary"]
    if "checks" in output["form"]:
        stats["model_form_matches"] = sum(output["form"]["model_checks"].values())
        stats["final_form_matches"] = sum(output["form"]["checks"].values())
        stats["form_fields"] = len(output["form"]["checks"])
    print(
        f"모델 완료 {stats['completed']}/6 · 모델 제안 일치 {stats['model_matches']}/6 · 독립 정책 일치 {stats['policy_matches']}/6"
    )
    write()
    print("결과 파일", path)
    return int(stats["completed"] != 6 or "error" in output["form"])


if __name__ == "__main__":
    sys.exit(main())
