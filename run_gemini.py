"""One-click, bounded, resumable Gemini evaluation. No token in CLI or saved settings."""

import os
from collections import Counter
import sys
import time
import warnings
import getpass
import json
import hashlib
import logging
from pathlib import Path
from datetime import datetime, timezone
from importlib.metadata import version

for var in (
    "LANGSMITH_TRACING",
    "LANGCHAIN_TRACING",
    "LANGCHAIN_TRACING_V2",
    "LANGSMITH_TRACING_V2",
):
    os.environ[var] = "false"
from langchain_core.callbacks import BaseCallbackHandler
from langchain_google_genai import ChatGoogleGenerativeAI
from nextmove.runtime import ROOT, execute
from nextmove.recovery import categorize, detail
from nextmove.store import Store
from nextmove.grading import grade

MODEL = "gemini-3.6-flash"
LIMIT = 5
INTERVAL = 13.0
REPORT = "NEXTMOVE_RESULT.json"
TIPS = {
    "AUTH": "키가 잘못됐거나 프로젝트에 API 권한이 없습니다. Google AI Studio에서 키와 프로젝트를 확인하세요.",
    "QUOTA": "요청 한도에 도달했습니다. AI Studio에서 한도를 확인하고 나중에 같은 파일을 다시 실행하세요.",
    "MODEL": "이 프로젝트에서 모델을 찾지 못했습니다. AI Studio에서 모델 사용 가능 여부를 확인하세요.",
    "NETWORK": "연결이 지연되거나 차단됐습니다. 인터넷 연결을 확인한 후 다시 실행하세요.",
    "VALIDATION": "모델 출력이 필수 검증을 통과하지 못했습니다. 도구 기록을 확인하세요.",
    "BUDGET": "한 시나리오의 호출 상한에 도달했습니다. 재실행 전에 결과 파일을 검토하세요.",
    "REQUEST": "요청 형식이 거절됐습니다. 결과 파일의 오류 코드를 확인하세요.",
    "BILLING": "결제 상태를 확인하세요. 자동으로 결제를 변경하지 않습니다.",
    "SERVER": "제공자 서버가 일시적으로 응답하지 않습니다. 나중에 다시 시도하세요.",
    "CANCEL": "실행을 중단했습니다. 완료한 결과는 유지됩니다.",
    "UNKNOWN": "실행을 마치지 못했습니다. 결과 파일의 오류 종류를 확인하세요.",
}


class Meter(BaseCallbackHandler):
    raise_error = True
    run_inline = True

    def __init__(self, interval=INTERVAL, limit=LIMIT):
        self.limit = limit
        self.interval = interval
        self.last = None
        self.reset()

    def reset(self):
        self.calls = 0
        self.usage = []
        self.finishes = []

    def on_chat_model_start(self, serialized, messages, **kw):
        if self.calls >= self.limit:
            raise RuntimeError("LIMIT_REACHED")
        if self.last is not None:
            time.sleep(max(0, self.interval - (time.monotonic() - self.last)))
        self.last = time.monotonic()
        self.calls += 1
        print(f"  모델 요청 {self.calls}/{self.limit}", flush=True)

    def on_llm_end(self, response, **kw):
        for group in response.generations:
            for item in group:
                self.finishes.append(
                    str(item.message.response_metadata.get("finish_reason", "UNKNOWN"))[
                        :50
                    ]
                )
                u = getattr(item.message, "usage_metadata", None)
                if u:
                    self.usage.append(
                        {
                            k: u.get(k)
                            for k in ("input_tokens", "output_tokens", "total_tokens")
                        }
                    )


def build_model(key):
    return ChatGoogleGenerativeAI(
        model=MODEL,
        api_key=key,
        vertexai=False,
        retries=1,
        request_timeout=100,
        thinking_level="minimal",
        max_tokens=6144,
    )


def dataset(model_name=MODEL, digest=None):
    folder = ROOT / "fixtures"
    sha = hashlib.sha256(model_name.encode())
    if digest:
        sha.update(digest.encode())
        sha.update((ROOT / "run_local.py").read_bytes())
    for p in (
        sorted(folder.rglob("*"))
        + sorted((ROOT / "nextmove").glob("*.py"))
        + [Path(__file__)]
    ):
        if p.is_file():
            sha.update(p.name.encode())
            sha.update(p.read_bytes())

    def read(name):
        return json.loads((folder / name).read_text(encoding="utf8"))

    return read("events.json"), read("profile.json"), sha.hexdigest()


def summary(rows, attempts, sig, test, *, local_digest=None):
    grading = grade(rows, live=not test)
    byid = {x["event_id"]: x for x in attempts}
    failed = []
    for g in grading:
        eid = "evt-" + g["scenario"][-2:]
        if g["flow_ok"] is None and eid in byid:
            g["issues"].append(byid[eid]["code"])
            failed.append(eid)
    if any(
        r["event_id"] == "evt-01" and r["decision"] != "RECOMMEND" for r in rows
    ) and not any(r["event_id"] == "evt-02" for r in rows):
        grading[1]["issues"].append("BLOCKED_NO_PRIOR_RECOMMENDATION")
    judged = [g for g in grading if g["proposal_ok"] is not None]
    counts = dict(Counter(g["proposal"] for g in judged))
    sources = Counter(
        r["assessment"].get("checklist_source", "unknown")
        for r in rows
        if r.get("artifact")
    )
    history = rows + attempts
    return dict(
        version="0.3.4",
        mode=run_mode(test, local_digest),
        model="qwen3:4b" if local_digest else MODEL,
        model_digest=local_digest,
        data_hash=sig,
        updated_utc=datetime.now(timezone.utc).isoformat(),
        packages={
            x: version(x)
            for x in ("deepagents", "langchain-google-genai", "google-genai")
        },
        total=len(grading),
        completed=len(rows),
        model_total=9,
        proposal_distribution=counts,
        delivered_checklist_sources=dict(sources),
        action_matches=sum(g["expected"] == g["decision"] for g in judged),
        judgment_flow_passes=sum(g["flow_ok"] is True for g in judged),
        policy_fixes=sum(
            not g["proposal_ok"] and g["expected"] == g["decision"] for g in judged
        ),
        policy_regressions=sum(
            g["proposal_ok"] and g["expected"] != g["decision"] for g in judged
        ),
        control_total=3,
        model_evaluated=sum(x["proposal_ok"] is not None for x in grading),
        model_matches=sum(x["proposal_ok"] is True for x in grading),
        control_passes=sum(
            x["flow_ok"] is True and x["kind"] == "control" for x in grading
        ),
        flow_passes=sum(x["flow_ok"] is True for x in grading),
        total_model_calls=sum(r["model_calls"] for r in history),
        usage_missing=sum(max(0, r["model_calls"] - len(r["usage"])) for r in history),
        retried_requests=sum(
            isinstance(x, dict) and x.get("retrying", False)
            for r in history
            for x in r.get("diagnostics", [])
        ),
        recorded_tokens={
            k: sum((u.get(k) or 0) for r in history for u in r["usage"])
            for k in ("input_tokens", "output_tokens", "total_tokens")
        },
        failed_ids=failed,
        failed_attempts=attempts,
        grading=grading,
        events=rows,
    )


def show(d):
    print(d["mode"], d["model"])
    print("\n시나리오   정답          모델 제안      최종 행동       검증")
    for g in d["grading"]:
        print(
            f"{g['scenario']:10} {g['expected']:13} {g['proposal'] or '—':13} {g['decision'] or '—':13}",
            {True: "PASS", False: "FAIL", None: "PENDING"}[g["flow_ok"]],
            *g["issues"],
        )
    measure = (
        f"{d['model_matches']}/{d['model_evaluated']}"
        if d["model_evaluated"]
        else "평가 불가"
    )
    print(
        f"모델 제안 일치 {measure} (계획 9건) | 로컬 승인 검증 {d['control_passes']}/3 | 전체 처리 통과 {d['flow_passes']}/12"
    )
    n = d["model_evaluated"]
    if n and "proposal_distribution" in d:
        print("최초 행동 분포", d["proposal_distribution"])
        if n >= 3 and len(d["proposal_distribution"]) == 1:
            print(
                "주의 | 평가된 첫 제안이 모두 같습니다. 최종 정책 통과와 구별해 주세요."
            )
        print(
            f"최종 행동 일치 {d['action_matches']}/{n} | 정책 사유·산출물 검사 {d['judgment_flow_passes']}/{n} | 정책으로 교정 {d['policy_fixes']}건 · 정답을 오답으로 바꾼 사례 {d['policy_regressions']}건"
        )
    if d.get("delivered_checklist_sources"):
        c = d["delivered_checklist_sources"]
        print(
            f"준비 목록 {sum(c.values())}건 | 모델 초안 채택 {c.get('model_draft', 0)}건 · 원문 기반 대체 {c.get('notice', 0)}건"
        )
    print("사용량 기록이 없는 모델 요청", d["usage_missing"], "회")
    print(
        f"기록된 토큰 합계 {d['recorded_tokens']['total_tokens']:,} | 모델 요청 {d['total_model_calls']}회"
    )


def run_mode(test, local_digest):
    if local_digest:
        return "offline_local_test" if test else "ollama_live"
    return "offline_adapter_test" if test else "gemini_live"


def run(folder, model, meter, *, test=False, probe=False):
    if probe:
        meter.limit = 1
    from nextmove.local_model import LocalChat, MODEL as local_name

    digest = model.digest if isinstance(model, LocalChat) else None
    name = local_name if digest else MODEL
    if digest and not test and folder == ROOT / "runs":
        raise ValueError("local results require a separate directory")
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / REPORT
    events, profile, sig = dataset(name, digest)
    rows, attempts = [], []
    if path.exists():
        d = json.loads(path.read_text(encoding="utf8"))
        if d["data_hash"] != sig or d["mode"] != run_mode(test, digest):
            raise ValueError("입력 버전 불일치")
        rows, attempts = d["events"], d["failed_attempts"]
        grade(rows, live=not test)

    def save():
        d = summary(rows, attempts, sig, test, local_digest=digest)
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps(d, ensure_ascii=False, indent=2), encoding="utf8")
        tmp.replace(path)
        return d

    store = Store(":memory:")
    try:
        for row in rows:
            store.record(row)
        if rows:
            print(f"저장한 {len(rows)}건을 복구했습니다.")
        # Run approval fixtures locally first. Prioritize the former blocker. Only NM-02 needs NM-01.
        order = [9, 10, 12, 4, 5, 6, 7, 8, 11, 1, 2, 3]
        if probe:
            order = order[:5]
        transient_streak = 0
        save()
        for i in order:
            e = events[i - 1]
            if store.get(e["id"]):
                continue
            if i == 2 and not store.latest(e["notice_id"]):
                print("NM-02 대기 | NM-01의 유효한 추천 이력이 필요합니다.")
                continue
            trace, log = [], []
            audit = {}
            for failed in attempts:
                if failed["event_id"] == e["id"] and failed.get("first_proposal"):
                    audit["first_proposal"] = failed["first_proposal"]
                    break
            meter.reset()
            started = time.monotonic()
            stop = False
            print(
                f"\nNM-{i:02d} |",
                "모의 승인 재생" if e["type"] == "approval" else name + " 검토",
                flush=True,
            )
            try:
                r = execute(
                    e,
                    profile,
                    store,
                    model=model,
                    scripted=test,
                    callbacks=[meter],
                    trace=trace,
                    diagnostics=log,
                    audit=audit,
                    single_attempt=probe,
                )
                r.update(
                    model_calls=meter.calls,
                    usage=meter.usage,
                    finish_reasons=meter.finishes,
                    elapsed_seconds=round(time.monotonic() - started, 2),
                )
                rows.append(r)
                if r.get("user_summary"):
                    print("  판정 근거", r["user_summary"], flush=True)
                transient_streak = 0
                print(
                    "  제안",
                    r.get("first_proposal", "해당 없음"),
                    "/ 최종",
                    r["decision"],
                    "/ 사유",
                    r["reason"],
                    flush=True,
                )
            except (Exception, KeyboardInterrupt) as exc:
                code = categorize(exc)
                if code == "VALIDATION" and str(exc).startswith("SOURCE_"):
                    log.append(str(exc))
                tip = TIPS[code]
                if digest and code not in ("VALIDATION", "CANCEL", "BUDGET"):
                    tip = "로컬 Ollama와 모델 설치 상태, PC 여유 메모리를 확인하세요."
                attempts.append(
                    dict(
                        code=code,
                        **audit,
                        **detail(exc),
                        tip=tip,
                        event_id=e["id"],
                        tool_calls=trace,
                        model_calls=meter.calls,
                        usage=meter.usage,
                        finish_reasons=meter.finishes,
                        diagnostics=log,
                        audit=audit,
                        single_attempt=probe,
                        elapsed_seconds=round(time.monotonic() - started, 2),
                    )
                )
                print(code, tip)
                if code == "VALIDATION":
                    print(
                        "  상세",
                        [item for item in log if isinstance(item, str)],
                        "최초 제안",
                        audit.get("first_proposal", "없음"),
                    )
                transient_streak = (
                    transient_streak + 1 if code in ("SERVER", "NETWORK") else 0
                )
                stop = (
                    code not in ("VALIDATION", "BUDGET", "SERVER", "NETWORK")
                    or transient_streak >= 2
                )
                if transient_streak >= 2:
                    print("연속 2개 사례에서 통신 오류가 지속되어 요청을 중단합니다.")
                elif not stop:
                    print("미완료 상태를 저장하고 독립 사례를 계속 확인합니다.")
            save()
            if stop:
                break
        d = save()
        show(d)
        print("결과 파일", path)
        if probe:
            print("NM-04·05 점검 종료. 완료된 사례는 RUN_GEMINI.cmd에서 건너뜁니다.")
            checked = [g for g in d["grading"] if g["scenario"] in ("NM-04", "NM-05")]
            if any(g["flow_ok"] is None for g in checked):
                return 2
            return 0 if all(g["flow_ok"] and g["proposal_ok"] for g in checked) else 1
        if len(rows) < 12:
            print("미완료 항목은 다음 실행에서 다시 시도합니다.")
            return 2
        return 0 if d["flow_passes"] == 12 and d["model_matches"] == 9 else 1
    finally:
        store.close()


def main():
    probe = sys.argv[1:] == ["--probe"]
    if sys.argv[1:] and not probe:
        return 2
    print("NextMove v0.3.4 | NM-01~12 | Gemini 3.6 Flash")
    if probe:
        print(
            "점검 전용 | 모의 승인 3건과 NM-04·05만 확인합니다. 가상 공고와 프로필을 Google에 전송합니다."
        )
        print(
            "모델 요청 최대 2회, 자동 재시도 없음. 유료 프로젝트는 비용이 발생할 수 있습니다."
        )
    else:
        print(
            "승인 3건은 로컬 모의 캘린더에서 처리합니다. 9건은 가상 공고와 가명 프로필을 Google로 보냅니다."
        )
        print(
            "유료 프로젝트는 비용이 발생할 수 있습니다. 모델 요청 간격은 13초 이상입니다. 재시도 없이 총 9회 요청합니다."
        )
    folder = ROOT / "runs"
    old = folder / REPORT
    if old.exists():
        prev = json.loads(old.read_text(encoding="utf8"))
        if (
            probe
            and prev.get("data_hash") == dataset()[2]
            and prev["mode"] == "gemini_live"
            and {"evt-04", "evt-05"} <= {e["event_id"] for e in prev["events"]}
        ):
            show(prev)
            print("두 사례 모두 이미 처리되어 추가 요청 없이 종료합니다.")
            return 0
        if prev["completed"] == 12 or prev.get("data_hash") != dataset()[2]:
            if prev.get("version") == "0.3.4":
                show(prev)
            print(
                "기존 파일을 보관하고 새로 평가하려면 NEW를 입력하세요. Enter는 종료합니다."
            )
            if input("> ").strip() != "NEW":
                return 0
            old.rename(folder / ("previous-" + str(time.time_ns()) + ".json"))
    if not sys.stdin.isatty():
        print("대화형 콘솔을 사용하세요.")
        return 2
    with warnings.catch_warnings():
        warnings.simplefilter("error", getpass.GetPassWarning)
        key = getpass.getpass("Gemini API key (hidden) > ").strip()
    if not key:
        return 0
    logging.disable(logging.CRITICAL)
    try:
        model = build_model(key)
    finally:
        del key
    return run(folder, model, Meter(), probe=probe)


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (Exception, KeyboardInterrupt) as exc:
        code = categorize(exc)
        print(code, type(exc).__name__, TIPS[code])
        sys.exit(2)
