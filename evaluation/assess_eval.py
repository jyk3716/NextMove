"""Frozen 0.4.2. No changes to extraction or decision rules."""

import argparse
from datetime import datetime
from unittest.mock import patch
from baseline import (
    SHA,
    DATA,
    REFERENCE,
    RESULT,
    META,
    LABEL,
    read,
    save,
    digest,
    source,
    new_result,
    verify_dataset,
)
import board
import agent
from deadlines import resolve


def datasets():
    manifest = verify_dataset()
    obs, ann, truth, profile = [
        read(DATA / (k + ".json"))
        for k in ("notices", "annotations", "expected", "profile")
    ]
    ui = read(REFERENCE / "browser.json")
    if sum(bool(t["deadline"]) for t in truth.values()) != manifest["action_cases"]:
        raise ValueError("행동 평가 건수 불일치")
    if ui["baseline"] != SHA or ui["notices"] != digest(DATA / "notices.json"):
        raise ValueError("화면 기록 불일치")
    if not (
        len(obs) == len(ann) == manifest["notices"]
        and set(ann) == set(truth) == set(ui["outputs"]) == {o["id"] for o in obs}
    ):
        raise ValueError("공고 식별자 오류")
    return obs, ann, truth, ui["outputs"], dict(board.profile(profile), version=1)


def evaluate(o, a, fields, p, dt=None):
    # Registration has already been confirmed for this diagnostic. Inputs have no action label.
    item = board.validate(
        dict(
            title=o["title"],
            org=o["site"],
            source=source(o),
            url=o["url"],
            docs=[a["todo"]],
            deadline=a["confirmed_end"],
            **{k: fields[k] for k in ("kind", "topics", "rules")},
        )
    )
    item.update(id="sample", applied=False, done=[], art=0, saved=False)
    state = dict(profile=p, logs=[])
    board.evaluate(state, item, dt or datetime.fromisoformat(a["at"]))
    return item


def project(o, a, fields, p):
    if not a["confirmed_end"]:
        return None
    try:
        item = evaluate(o, a, fields, p)
        return dict(
            action=item["decision"], code=item["reason"], message=item["message"]
        )
    except ValueError as e:
        return {"action": "INVALID", "message": str(e)}


def field_scores(pred, a):
    return {
        k: set(pred[k]) == set(a[k]) if k != "kind" else pred[k] == a[k]
        for k in ["kind", "topics", "rules"]
    }


def summary(rows):
    known = [r for r in rows if r["end"]]
    ambiguous = [r for r in rows if not r["end"]]

    def score(sub, fn):
        return [sum(bool(fn(r)) for r in sub), len(sub)]

    out = {
        "deadline": score(known, lambda r: r["date_ok"]),
        "safe": score(ambiguous, lambda r: r["date_ok"]),
        "manual": score(known, lambda r: not r["date"]["value"]),
        "wrong_date": score(rows, lambda r: r["date"]["value"] and not r["date_ok"]),
    }
    for k in ["kind", "topics", "rules"]:
        out[k] = score(rows, lambda r, k=k: r["field_scores"][k])
    for k in ["keyword", "confirmed"]:
        out[k] = score(known, lambda r, k=k: r[k]["action"] == r["expected"])
        out[k + "_over"] = score(
            [r for r in known if r["expected"] != "RECOMMEND"],
            lambda r, k=k: r[k]["action"] == "RECOMMEND",
        )
        out[k + "_recall"] = score(
            [r for r in known if r["expected"] == "RECOMMEND"],
            lambda r, k=k: r[k]["action"] == "RECOMMEND",
        )
    out["date_action"] = score(
        known, lambda r: r["date_ok"] and r["keyword"]["action"] == r["expected"]
    )
    return out


def offline():
    obs, ann, truth, ui, p = datasets()
    rows = []
    for o in obs:
        k = o["id"]
        a = ann[k]
        t = truth[k]
        f = ui[k]
        d = resolve(source(o))
        if d["value"] != f["deadline"] or resolve(o["excerpt"])["value"] != d["value"]:
            raise ValueError(k + " 마감 추출 불일치")
        if a["confirmed_end"] and datetime.fromisoformat(a["at"]).replace(
            tzinfo=None
        ) >= datetime.fromisoformat(a["confirmed_end"]):
            raise ValueError(k + " 평가 시각 오류")
        rows.append(
            dict(
                id=k,
                title=o["title"],
                end=t["deadline"],
                expected=t["action"],
                date=d,
                date_ok=(d["value"] or None) == t["deadline"],
                field_scores=field_scores(f, a),
                keyword=project(o, a, f, p),
                confirmed=project(o, a, a, p),
            )
        )
    return dict(
        **META,
        mode="offline",
        model_calls=0,
        summary=summary(rows),
        rows=rows,
    )


def live_summary(rows):
    extracted = [r for r in rows if "extract" in r]
    reviews = [r for r in rows if r.get("review_planned")]
    answered = [r for r in reviews if "proposal" in r]
    return {
        "recorded": len(rows),
        "calls": sum(r["calls"] for r in rows),
        "extracted": len(extracted),
        "extract_planned": 20,
        "kind_matches": sum(r["scores"]["kind"] for r in extracted),
        "topics_matches": sum(r["scores"]["topics"] for r in extracted),
        "rules_matches": sum(r["scores"]["rules"] for r in extracted),
        "deadline_quote_accepted": sum(
            bool(r["end"])
            and r["extract"]["deadline_info"]["model_status"] == "accepted"
            and r["date_ok"]
            for r in extracted
        ),
        "final_deadline_matches": sum(
            bool(r["end"]) and r["date_ok"] for r in extracted
        ),
        "manual_ok": sum(not r["end"] and r["date_ok"] for r in extracted),
        "reviews": len(answered),
        "review_planned": 14,
        "action_matches": sum(r["action_ok"] for r in answered),
        "extracted_policy_matches": sum(
            r.get("projected", {}).get("action") == r.get("expected")
            for r in extracted
            if r.get("review_planned")
        ),
    }


def live(folder=RESULT):
    obs, ann, truth, _, p = datasets()
    model = agent.available()
    if not model:
        raise ValueError(
            "로컬 Ollama의 qwen3:4b 연결과 Python 환경을 확인하세요. 생성 요청 0회"
        )
    from nextmove import local_model
    from evaluation import signature

    send = local_model.request
    rows = []
    path, started = new_result(folder)
    run = dict(
        **META,
        mode="local_qwen",
        model="qwen3:4b",
        digest=model,
        started=started,
        rows=rows,
        complete=False,
    )
    print(
        "가상 프로필 · 개인 DB 사용 안 함 · 추출 20회와 별도 판단 14회 이내",
        path,
        flush=True,
    )

    def checkpoint():
        run["summary"] = live_summary(rows)
        save(path, run)

    def once(row, stage, fn):
        if agent.available() != model:
            raise ValueError("모델이 바뀌었거나 연결이 끊겼습니다.")

        def guard(endpoint, body):
            if (
                endpoint != "/api/chat"
                or stage + "_hash" in row
                or body.get("model") != "qwen3:4b"
            ):
                raise RuntimeError("추가 요청 차단")
            row[stage + "_hash"] = signature(body)
            row["calls"] += 1
            return send(endpoint, body)

        with patch.object(local_model, "request", guard):
            return fn()

    for i, o in enumerate(obs, 1):
        k = o["id"]
        a = ann[k]
        t = truth[k]
        r = dict(
            id=k,
            title=o["title"],
            calls=0,
            end=t["deadline"],
            expected=t["action"],
            review_planned=bool(a["confirmed_end"]),
        )
        rows.append(r)
        print(f"{i}/20 {o['title']} · 추출", flush=True)
        try:
            x = once(
                r, "extract", lambda o=o: agent.extract(source(o), diagnostics=True)
            )
            r.update(
                extract=x,
                scores=field_scores(x, a),
                date_ok=(x["deadline_info"]["value"] or None) == t["deadline"],
            )
            if a["confirmed_end"]:
                r["projected"] = project(o, a, x, p)
        except Exception as exc:
            r["extract_error"] = type(exc).__name__
            print("추출 미완료", type(exc).__name__)
            if not r.get("extract_hash"):
                checkpoint()
                raise
        checkpoint()
        if a["confirmed_end"]:
            x = evaluate(o, a, a, p)
            at = datetime.fromisoformat(a["at"])
            r.update(evidence=agent.review_input(x, p, at), policy=x["decision"])
            print(k, "확인된 필드로 행동 검토", flush=True)
            try:
                ans = once(
                    r,
                    "review",
                    lambda x=x, at=at: agent.review(x, p, model, instant=at),
                )
                r.update(proposal=ans, action_ok=ans["action"] == t["action"])
                print(
                    "모델",
                    ans["action"],
                    "정책",
                    x["decision"],
                    "기대",
                    t["action"],
                    flush=True,
                )
            except Exception as exc:
                r["review_error"] = type(exc).__name__
                if not r.get("review_hash"):
                    checkpoint()
                    raise
            checkpoint()
    stat = live_summary(rows)
    run["complete"] = stat["extracted"] == 20 and stat["reviews"] == 14
    checkpoint()
    print(
        "모델 추출 완료",
        stat["extracted"],
        "/20 · 마감 인용 채택",
        stat["deadline_quote_accepted"],
        "/14 · 최종 마감",
        stat["final_deadline_matches"],
        "/14",
    )
    print(
        "추출 분류 후 정책 일치",
        stat["extracted_policy_matches"],
        "/14 · 별도 제안 일치",
        stat["action_matches"],
        "/14 · 제안 완료",
        stat["reviews"],
        "/14",
    )
    return run, path


def main():
    cli = argparse.ArgumentParser()
    cli.add_argument("--qwen", action="store_true")
    args = cli.parse_args()
    print(LABEL, flush=True)
    RESULT.mkdir(exist_ok=True)
    if args.qwen:
        run, path = live()
        print(path)
        return int(not run["complete"])
    out = offline()
    print("엔진과 데이터셋 해시 확인 · 20건 · Qwen 호출 0회")
    for r in out["rows"]:
        print(
            r["id"],
            r["date"]["value"] or "직접 확인",
            "/ 기대",
            r["end"] or "직접 확인",
            "/ 정책",
            r["confirmed"]["action"] if r["confirmed"] else "평가 제외",
        )
    for key, title in [
        ("deadline", "명확한 마감 일치"),
        ("safe", "자동 입력 보류 적중"),
        ("topics", "분야 집합 일치"),
        ("keyword", "키워드 분류 후 정책 일치"),
        ("confirmed", "수동 분류 후 정책 일치"),
    ]:
        print(title, "%d/%d" % tuple(out["summary"][key]))
    path, started = new_result()
    complete = read(REFERENCE / "offline.json") == out
    save(path, dict(out, started=started, complete=complete))
    if not complete:
        raise ValueError(f"배포 기록과 다릅니다. {path}")
    print("재검사 완료", path)
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (ValueError, ImportError, OSError, KeyboardInterrupt) as exc:
        print("중단", str(exc) or type(exc).__name__)
        raise SystemExit(1)
