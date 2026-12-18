"""Offline diagnosis of a v0.3.2 local report. Never invokes or simulates the model."""

import sys
import json
from pathlib import Path
from collections import Counter

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from nextmove.runtime import ROOT, read_fixture, context, materialize
from nextmove.policy import assess, fingerprint
from nextmove.evidence import parse_notice
from nextmove.store import Store


def inspect(old):
    if old.get("version") != "0.3.2" or old.get("mode") != "ollama_live":
        raise ValueError("v0.3.2 ollama_live 결과만 분석합니다.")
    specs = json.loads((ROOT / "fixtures/events.json").read_text(encoding="utf8"))
    profile = json.loads((ROOT / "fixtures/profile.json").read_text(encoding="utf8"))
    gold = json.loads((ROOT / "evaluations/expected.json").read_text(encoding="utf8"))
    rows = {
        r["event_id"]: r
        for r in old["events"]
        if r["execution_mode"] == "deep_agents_live"
    }
    result = []
    store = Store(":memory:")
    try:
        for e in specs:
            eid = e["id"]
            if eid not in rows:
                continue
            row = rows[eid]
            raw, prev, p = context(e, profile, store.latest(e["notice_id"]))
            if (
                row["fingerprint"] != fingerprint(raw)
                or row["profile_used"] != p
                or row["event_time"] != e["at"]
            ):
                raise ValueError("평가용 공고/시각/프로필 불일치")
            a = row["assessment"]
            facts = parse_notice(raw)
            keys = {k["kind"] for k in a["rules"]}
            faq = read_fixture("faqs", e["faq"]) if e.get("faq") else ""
            data = materialize(raw, faq, a, local=True)
            replay = assess(p, e, raw, faq, prev, data)
            store.record(replay)
            result.append(
                dict(
                    scenario=gold[eid]["scenario"],
                    first=row["first_proposal"],
                    actual=row["decision"],
                    reason=row["reason"],
                    expected=gold[eid]["decision"],
                    extra_rules=sorted(keys - set(facts["requirements"])),
                    missing_rules=sorted(set(facts["requirements"]) - keys),
                    model_topics=a["topics"],
                    notice_topics=facts["topics"],
                    conflicts=row["constraint_conflicts"],
                    dependency_missing=eid == "evt-02" and not row["previous"],
                    policy_replay=replay["decision"],
                    policy_replay_reason=replay["reason"],
                )
            )
    finally:
        store.close()
    return dict(
        mode="offline_analysis_of_prior_run",
        model=old["model"],
        distribution=dict(Counter(r["first"] for r in result)),
        observations=result,
        failed=[
            {
                k: f.get(k)
                for k in (
                    "event_id",
                    "code",
                    "diagnostics",
                    "submissions",
                    "finish_reasons",
                )
            }
            for f in old["failed_attempts"]
        ],
    )


if __name__ == "__main__":
    file = (
        Path(sys.argv[1])
        if len(sys.argv) > 1
        else ROOT.parent / "NextMove-032" / "runs_local" / "NEXTMOVE_RESULT.json"
    )
    if not file.exists():
        raise SystemExit("기존 0.3.2 결과 JSON을 CHECK_PREVIOUS.cmd 위로 드래그하세요.")
    details = inspect(json.loads(file.read_text(encoding="utf-8-sig")))
    print(
        "0.3.2 원본 진단 · 새로운 모델 호출 없음 · 수정 정책 재생은 실측 점수에서 제외"
    )
    for r in details["observations"]:
        print(
            r["scenario"],
            r["first"],
            "→",
            r["actual"],
            r["reason"],
            "추가 조건",
            r["extra_rules"],
            "수정 정책 재생",
            r["policy_replay"],
        )
    for f in details["failed"]:
        print(f["event_id"], f["code"], f["diagnostics"])
    out = ROOT / "runs_local" / "previous_analysis.json"
    out.parent.mkdir(exist_ok=True)
    if out.resolve() == file.resolve():
        raise SystemExit("원본 경로와 출력 경로가 같습니다.")
    out.write_text(json.dumps(details, ensure_ascii=False, indent=2), encoding="utf8")
    print("진단 파일", out)
