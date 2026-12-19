"""E23. Run exactly one preinstalled local model per invocation."""

import re
from hashlib import sha256
from pathlib import Path
from time import perf_counter_ns

from scripts import evaluate_050 as baseline
from scripts.inference_timing import elapsed_ms, timed_request
from service import condition_evidence, evidence_search
from service.evaluation import save, signature


def installed(send, model):
    if model not in condition_evidence.MODELS:
        raise ValueError("비교 대상이 아닌 모델")
    matches = [m for m in send("/api/tags")["models"] if m.get("name") == model]
    if (
        len(matches) != 1
        or matches[0].get("remote_model")
        or matches[0].get("remote_host")
    ):
        raise RuntimeError(f"설치된 로컬 모델을 확인하세요 · {model}")
    digest = matches[0].get("digest")
    if not isinstance(digest, str) or not re.fullmatch("[a-f0-9]{64}", digest):
        raise ValueError("모델 해시 확인 실패")
    return digest


def trial(model, report, path, measure):
    from nextmove.local_model import request

    digest = installed(request, model)
    report.update(
        digest=digest, trial_sha256=sha256(Path(__file__).read_bytes()).hexdigest()
    )
    if (
        model == condition_evidence.DEFAULT
        and digest != baseline.fixtures()[0]["digest"]
    ):
        raise RuntimeError("Qwen3 기준 모델 해시 불일치")
    if [r["id"] for r in report["rows"]] != baseline.IDS or report["calls"]:
        raise ValueError("평가 대상 또는 호출 수 불일치")
    for i, row in enumerate(report["rows"], 1):
        if i > 1 and installed(request, model) != digest:
            raise RuntimeError("실행 중 모델 해시 변경")
        body = evidence_search.payload(row["source"])
        if (
            signature(body) != report["baseline_requests"][row["id"]]
            or report["calls"] >= baseline.LIMIT
        ):
            raise ValueError("요청 변경 또는 한도 초과")
        body["model"] = model
        row["request_hash"] = signature(body)
        print(f"{i}/{baseline.LIMIT} {model} {row['id']} · 근거 탐색", flush=True)
        report["calls"] += 1
        timing = row["timing"] = {}
        save(path, report)
        started = perf_counter_ns()
        try:
            reply = timed_request(request, "/api/chat", body, timing)
            measure(row, reply, model)
        finally:
            timing["stage_ms"] = elapsed_ms(started)
        save(path, report)
    if installed(request, model) != digest:
        raise RuntimeError("종료 시 모델 해시 변경")
