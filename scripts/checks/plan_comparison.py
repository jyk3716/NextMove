"""E59–61. Fixed synthetic plan comparison and public time snippets, no personal DB."""
import argparse
import http.client
import json
import tempfile
from pathlib import Path
from time import monotonic
from types import SimpleNamespace
from unittest.mock import patch

from scripts.checks.preparation import NOW, SKIP
from service import agent, board, preparation, scout, time_agent
from service.evaluation import signature, save

CASES = [
    ("백엔드 API 개발 인턴", "backend", "API의 안정성과 장애 대응 경험을 봅니다.", "지원서",
     "공연 포스터를 그렸다.\n결제 API의 중복 요청을 캐시로 차단했다.", [2, 2]),
    ("프론트엔드 웹 개발 프로젝트", "web_development", "모바일 화면의 로딩 성능 개선이 과제입니다.", "자기소개서",
     "상품 목록의 이미지 지연 로딩을 구현했다.\n학식 메뉴를 조사했다.", [1, 1]),
    ("AI 에이전트 해커톤", "ai_agent", "근거가 있는 문서 검색 에이전트를 만듭니다.", "지원서",
     "동아리 회계를 맡았다.\n검색 결과에 원문 인용을 연결했다.", [2, 2]),
    ("웹 게임 개발 대회", "web_development", "브라우저 퍼즐 게임 제작과 충돌 처리가 주제입니다.", "지원서",
     "자바스크립트로 퍼즐 블록 충돌 판정을 구현했다.\n행사 배너를 제작했다.", [1, 1]),
    ("데이터 분석 웹 대시보드 공모전", "web_development", "지역 교통 데이터를 분석하고 시각화합니다.", "지원서",
     "밴드에서 공연했다.\n버스 승하차 데이터를 정제해 시간대별 그래프를 만들었다.", [2, 2]),
    ("AI 에이전트 심화 교육", "ai_agent", "도구 호출 오류를 처리할 수 있는 지원자를 찾습니다.", "재학증명서",
     "에이전트 도구 호출의 시간 초과를 재시도로 처리했다.\n교내 체육 대회에 참가했다.", [0, 1]),
]
CASES.append((*CASES[0][:4], "서버 장애 시 API 요청을 큐에 보관해 복구했다.\n공연 포스터를 그렸다.", [1, 1]))
PERIODS = [["접수기간: 9.23.(수) 18:00까지"], ["신청 기간: 10월 1일(목) ~ 10월 26일(월) 13시까지 온라인 신청서 제출"]]


def fixture(db, case):
    title, topic, description, first, experience, expected = case
    docs = [first, "프로젝트 기획서"]
    data = dict(title=title, org="가상 기관", source=description + "\n제출서류: " + ", ".join(docs),
                kind="non_kdt", topics=[topic], rules=["undergraduate"], docs=docs, deadline="2026-12-27T18:00")
    initial = db.action("demo", now=NOW)
    state = db.action("demo", "save", data, initial["rev"], NOW)
    item = next(a for a in state["items"] if a["title"] == title)
    return state["rev"], item, dict(id=item["id"], stamp=item["stamp"], experience=experience, days=SKIP)


def exercise(row, case):
    with tempfile.TemporaryDirectory() as tmp:
        db = scout.WatchBoard(Path(tmp)/"sample.db")
        rev, item, inputs = fixture(db, case)
        plans = preparation.Plans(db, lambda: NOW)
        row["baseline"] = item["artifact"]["checklist"]
        preview = plans.preview("demo", inputs, rev)
        tasks = preview["tasks"]
        row.update(tasks=tasks, trace=preview["trace"])
        unchanged = db.action("demo", now=NOW)["rev"] == rev
        approval = row["id"] != "P07"
        saved = plans.resolve("demo", dict(token=preview["token"], approve=approval), rev)
        current = board.find(saved, item["id"])
        row["scores"] = dict(
            documents=[s["doc"] for s in tasks] == item["docs"],
            experience=[s["experience"] for s in tasks] == case[-1],
            distinct=len({s["action"] for s in tasks}) == len(tasks) and
                     all(s["ai"] and s["doc"] in s["action"] for s in tasks),
            days=[s["day"] for s in tasks] == ["2026-12-21", "2026-12-23"],
            approval=unchanged and (current.get("plan") == tasks if approval else not current.get("plan"))
                     and current["approval"] == "pending")
        if row["id"] == "P01":
            docs = item["docs"]
            brief = preparation.context(item, docs, inputs["experience"])
            steps = json.loads(row["response"])["steps"]
            row["changed_days"] = preparation.arrange(item, docs, brief, steps, SKIP[:1], NOW.date())


def run(port, round_name):
    from nextmove import local_model
    digest = json.loads((board.ROOT/"evaluation/engine-052.json").read_bytes())["models"][local_model.MODEL]
    conn = http.client.HTTPConnection
    proxy = SimpleNamespace(client=SimpleNamespace(HTTPConnection=lambda host, number, **kw: conn("127.0.0.1", port, **kw)))
    folder = board.ROOT/"evaluation/results"
    folder.mkdir(exist_ok=True, parents=True)
    path = folder/f"E59-{round_name}.json"
    report = dict(experiment="E59-61", mode="local", model=local_model.MODEL, digest=digest, calls=0,
                  dataset=signature([CASES, PERIODS, SKIP]), started=board.clock().isoformat(), complete=False,
                  engine=signature([(board.ROOT/f"service/{f}.py").read_text(encoding="utf8")
                                    for f in ("plan_agent", "preparation", "time_agent")]), rows=[])
    original = local_model.request

    def request(endpoint, body):
        board.ensure(endpoint == "/api/chat" and not row.get("request"), "사례별 1회 제한")
        row.update(request=signature(body), input=json.loads(body["messages"][1]["content"]))
        report["calls"] += 1
        save(path, report)
        result = original(endpoint, body)
        row["response"] = result["message"]["content"]
        return result

    with patch.object(agent, "http", proxy), patch.object(local_model, "http", proxy):
        board.ensure(agent.available() == digest == local_model.installed_digest(), "고정 로컬 모델 확인 필요")
        path.touch(exist_ok=False)
        print(path, flush=True)
        for i, case in enumerate(CASES + (PERIODS if round_name == "first" else [])):
            plan = i < len(CASES)
            row = dict(id=f"P{i+1:02}" if plan else f"T{i+1-len(CASES):02}")
            report["rows"].append(row)
            started = monotonic()
            try:
                with patch.object(local_model, "request", request):
                    if plan:
                        exercise(row, case)
                    else:
                        row["quote"] = time_agent.propose(case, digest)
                        row["scores"] = dict(quote=row["quote"] == case[0])
            except Exception as exc:
                row["error"] = type(exc).__name__ + ": " + str(exc)[:180]
            row["seconds"] = round(monotonic()-started, 3)
            save(path, report)
            print(row["id"], row["seconds"], row.get("scores", row.get("error")), flush=True)
            if "request" not in row or "response" not in row:
                return False
    report["complete"] = all("scores" in r for r in report["rows"])
    save(path, report)
    return report["complete"]


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--live", action="store_true", required=True)
    parser.add_argument("--port", type=int, choices=[11434, 21443], default=11434)
    parser.add_argument("--round", choices=["first", "revised"], required=True)
    args = parser.parse_args()
    raise SystemExit(0 if run(args.port, args.round) else 2)
