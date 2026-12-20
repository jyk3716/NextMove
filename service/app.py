"""Single-user loopback web app, standard library server. No external access required."""

import argparse
import json
import secrets
import webbrowser
import threading
from urllib.parse import urlsplit
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from service.scout import WatchBoard
from service.board import ROOT, ensure, Bad, Conflict, find, ics, expired, clock
from service import (
    agent,
    domains,
    clarify,
    notice,
    evidence_search,
    context_review,
    structured_review,
)
from service.notice import resolve
from service.extraction import selection_reason
from service.intake import classify, for_save, questions as current_questions


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def send(self, status, data, typ="application/json; charset=utf-8", download=False):
        if isinstance(data, dict) and "radar" in data and "items" in data:
            from service.briefing import present
            present(data)
        if not isinstance(data, bytes):
            data = json.dumps(data, ensure_ascii=False).encode()
        self.send_response(status)
        self.send_header("Content-Type", typ)
        self.send_header("Content-Length", str(len(data)))
        self.send_header(
            "Cache-Control",
            "no-store"
            if "json" in typ
            or "html" in typ
            or "javascript" in typ
            or "css" in typ
            or download
            else "private, max-age=3600",
        )
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header(
            "Content-Security-Policy",
            "default-src 'self'; connect-src 'self'; img-src 'self' data:; style-src 'self' 'unsafe-inline'; object-src 'none'; base-uri 'none'; frame-ancestors 'none'; form-action 'self'",
        )
        if download:
            self.send_header(
                "Content-Disposition", 'attachment; filename="NextMove.ics"'
            )
        self.end_headers()
        self.wfile.write(data)

    def allowed(self):
        host = f"127.0.0.1:{self.server.server_port}"
        return (
            self.headers.get("Host") == host
            and self.headers.get("Origin", "http://" + host) == "http://" + host
        )

    def do_GET(self):
        if not self.allowed():
            return self.send(403, {})
        path = urlsplit(self.path).path
        if path == "/":
            path = "/index.html"
        if path not in (
            "/index.html",
            "/app.js",
            "/preparation.js",
            "/reports.js",
            "/discover.js",
            "/style.css",
            "/font.woff2",
            "/icons.svg",
            "/hero.svg",
            "/logo.svg",
        ):
            return self.send(404, {})
        f = ROOT / "web" / path[1:]
        data = f.read_bytes()
        if path == "/index.html":
            data = data.replace(b"__SESSION__", self.server.secret.encode())
        self.send(
            200,
            data,
            {
                ".html": "text/html; charset=utf-8",
                ".js": "text/javascript; charset=utf-8",
                ".css": "text/css; charset=utf-8",
                ".woff2": "font/woff2",
                ".svg": "image/svg+xml",
            }[f.suffix],
        )

    def do_POST(self):
        if (
            not self.allowed()
            or self.path != "/api"
            or self.headers.get("X-NextMove") != self.server.secret
            or self.headers.get_content_type() != "application/json"
        ):
            return self.send(
                403, {"error": "서버 연결이 바뀌었어요. 화면을 새로고침하세요."}
            )
        try:
            n = int(self.headers.get("Content-Length", "0"))
            ensure(0 < n < 180000, "입력 내용이 너무 깁니다.")
            req = json.loads(self.rfile.read(n))
            op = req["op"]
            space = req["space"]
            data = req.get("data", {})
            db = self.server.db
            if op == "plan_preview":
                return self.send(200, self.server.plans.preview(space, data, req.get("rev")))
            if op == "plan_resolve":
                return self.send(200, self.server.plans.resolve(space, data, req.get("rev")))
            if op == "url_preview":
                from service.url_input import preview
                return self.send(200, preview(db.action(space), data))
            if op in ("trace", "auto_trace", "plan_trace", "plan_comparison"):
                ensure(space == "demo", "예시 기록만 열 수 있어요.")
                path = ROOT / "evaluation" / "reference" / {
                    "trace": "e27-demo.json", "auto_trace": "e43-demo.json", "plan_trace": "e47-demo.json",
                    "plan_comparison": "e59-demo.json",
                }[op]
                return self.send(200, json.loads(path.read_text(encoding="utf-8")))
            if op == "reports":
                from service.evaluation import latest
                from scripts.checks.clock_test import conditions

                return self.send(
                    200,
                    dict(
                        files=latest(),
                        preview=[row for row, *_ in conditions("minutes")],
                    ),
                )
            if op == "status":
                return self.send(200, dict(online=bool(agent.available())))
            if op == "ics":
                s = db.action(space)
                a = find(s, data["id"])
                ensure(a["stamp"] == data["stamp"], "최신 일정을 다시 선택하세요.")
                return self.send(200, ics(a), "text/calendar; charset=utf-8", True)
            if op in ("extract", "deadline", "selective"):
                from service.board import txt

                source = txt(data["source"], 20000, True, True)
                if op != "extract":
                    fields = classify(source)
                    reason = selection_reason(source, fields)
                    if op == "deadline" or not reason:
                        if op == "selective":
                            fields["notices"].append(
                                "Qwen3 호출 생략 · 원문 2,400자 초과"
                                if len(source) > 2400
                                else "Qwen3 호출 생략"
                            )
                        return self.send(200, dict(resolve(source), fields=fields))
                ensure(
                    len(source) <= 2400,
                    "AI 초안은 2,400자까지 가능해요. 핵심 부분을 붙여 넣거나 키워드로 채우세요.",
                )
                ensure(
                    agent.busy.acquire(False),
                    "다른 분석이 진행 중이에요. 잠시 후 다시 시도하세요.",
                )
                try:
                    ensure(agent.available(), "로컬 Qwen3 연결을 확인해 주세요.")
                    try:
                        with domains.live_topics():
                            draft = agent.extract(source, diagnostics=True)
                        validated = draft.pop("diagnostics")["validated"]
                        draft.update(classify(source, validated))
                        if notice.application_deadline(source)[0]:
                            draft["deadline_info"] = resolve(source)
                            draft["deadline_quote"] = draft["deadline_info"]["quote"]
                    except Bad:
                        raise
                    except Exception as exc:
                        print("Qwen3 draft", type(exc).__name__, flush=True)
                        raise Bad(
                            "초안을 만들지 못했어요. 키워드로 채우거나 직접 입력하세요."
                        ) from exc
                    if op == "selective":
                        draft["notices"].append("선택 호출 · " + reason)
                    return self.send(200, draft)
                finally:
                    agent.busy.release()
            if op in ("questions", "evidence"):
                state = db.action(space)
                item = find(state, data["id"])
                if (
                    state["rev"] != req.get("rev")
                    or item["stamp"] != data["stamp"]
                    or expired(item, clock())
                    or item["applied"]
                ):
                    raise Conflict("조건이 바뀌었어요. 공고를 다시 확인하세요.")
                questions = current_questions(item)
                ensure(questions, "공고별로 확인할 조건이 없어요.")
                if op == "questions":
                    return self.send(200, {"questions": questions})
                source = item["source"]
                ensure(
                    item["decision"] == "DEFER"
                    and bool(set(item["rules"]) & set(clarify.GENERIC))
                    and source
                    and len(source) <= evidence_search.LIMIT,
                    "보류 중인 공고 원문 1~2,400자가 필요해요.",
                )
                ensure(agent.busy.acquire(False), "다른 분석이 진행 중이에요.")
                try:
                    ensure(agent.available(), "로컬 Qwen3 연결을 확인하세요.")
                    try:
                        result = notice.search(source)
                    except (
                        ValueError,
                        TypeError,
                        KeyError,
                        AttributeError,
                        RuntimeError,
                        OSError,
                    ) as exc:
                        raise Bad(
                            "근거를 찾지 못했어요. 원문으로 직접 확인할 수 있어요."
                        ) from exc
                finally:
                    agent.busy.release()
                if db.action(space)["rev"] != state["rev"] or expired(item, clock()):
                    raise Conflict("분석 중 조건이 변경되어 결과를 폐기했어요.")
                return self.send(
                    200,
                    {
                        "candidates": [
                            {"label": clarify.TOPICS[c["topic"]][0], "quote": c["quote"]}
                            for c in result["candidates"]
                        ],
                        "rejected": len(result["rejected"]),
                    },
                )
            if op == "review":
                s = db.action(space)
                a = find(s, data["id"])
                ensure(
                    a["stamp"] == data["stamp"] and not expired(a, clock()),
                    "공고가 변경되었거나 이미 마감됐어요.",
                )
                ensure(
                    agent.busy.acquire(False),
                    "다른 분석이 진행 중이에요. 잠시 후 다시 시도하세요.",
                )
                try:
                    digest = agent.available()
                    ensure(
                        digest,
                        "Ollama에서 qwen3:4b를 실행해 주세요. 정책 판단은 계속 사용할 수 있어요.",
                    )
                    try:
                        if data.get("format") == "structured":
                            proposal = structured_review.review(a, s["profile"], digest)
                            result = structured_review.for_service(
                                a, s["profile"], proposal, digest
                            )
                        else:
                            result = context_review.review(a, s["profile"], digest)
                    except Exception as exc:
                        print("Qwen3", type(exc).__name__, flush=True)
                        raise Bad(
                            "Qwen3 검토에 실패했어요. 앱의 정책 판단은 유지돼요. Ollama 상태를 확인하세요."
                        ) from exc
                    return self.send(
                        200,
                        db.action(
                            space,
                            "ai_result",
                            dict(id=a["id"], stamp=a["stamp"], result=result),
                        ),
                    )
                finally:
                    agent.busy.release()
            ensure(
                op
                in (
                    "state",
                    "settings", "feedback", "read", "scenario", "scan", "confirm_condition", "bookmark",
                    "reset",
                    "save",
                    "clarify",
                    "profile",
                    "check",
                    "clear_plan",
                    "watch_check",
                    "watch_track",
                    "topic_review",
                    "time_review",
                    "set_topic",
                    "star",
                    "delete",
                    "approve",
                    "reopen",
                    "reject",
                    "cancel",
                    "apply",
                ),
                "허용되지 않은 요청입니다.",
            )
            if op == "save":
                data = for_save(data)
            self.send(200, db.action(space, op, data, req.get("rev")))
        except Conflict as e:
            self.send(409, {"error": str(e)})
        except Bad as e:
            self.send(400, {"error": str(e)})
        except (ValueError, TypeError, KeyError, AttributeError):
            self.send(400, {"error": "입력 항목을 확인하세요."})
        except (ConnectionError, TimeoutError):
            pass
        except Exception as exc:
            print(type(exc).__name__, flush=True)
            self.send(500, {"error": "저장 상태를 확인하고 다시 시도하세요."})


def serve(dbpath, port=0):
    server = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    server.db = WatchBoard(dbpath)
    from service.preparation import Plans
    server.plans = Plans(server.db)
    server.secret = secrets.token_hex(24)
    return server


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, default=8784)
    parser.add_argument("--no-browser", action="store_true")
    parser.add_argument("--db", default=ROOT / "data" / "nextmove.db")
    args = parser.parse_args()
    try:
        srv = serve(args.db, args.port)
    except OSError:
        srv = serve(args.db, 0)
    url = f"http://127.0.0.1:{srv.server_port}/"
    print(
        f"NextMove 0.15.0 · E26 평가 엔진 0.5.2 | {url}\n이 창을 열어 두세요. 종료하려면 Ctrl+C를 누르세요.",
        flush=True,
    )
    threading.Thread(target=srv.db.run, daemon=True).start()
    if not args.no_browser:
        threading.Timer(0.5, lambda: webbrowser.open(url)).start()
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        srv.server_close()
